"""UI-first admission; interrupted API requests retain their original FIFO order."""
import asyncio
from collections import deque
from dataclasses import dataclass, field
import secrets
import time

class QueueFull(Exception):
    pass

class RetryTicketError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)

@dataclass
class Ticket:
    id: str
    created: float
    state: str = 'waiting'
    admitted: float = 0
    background: bool = False
    priority: str = 'api'
    owner: str = ''
    fingerprint: str = ''
    retry_until: float = 0
    preempt: asyncio.Event = field(default_factory=asyncio.Event)
    event: asyncio.Event = field(default_factory=asyncio.Event)

class Scheduler:
    def __init__(self, active=4, waiting=64, reservation_seconds=60, waiting_seconds=1800):
        self.limit = active
        self.max_waiting = waiting
        self.reservation_seconds = reservation_seconds
        self.waiting_seconds = waiting_seconds
        self.tickets = {}
        self.waiting = deque()
        self.lock = asyncio.Lock()
        self.paused = False
        self.busy_reason = ''
        self.retry_seconds = 600
        self.ui_reserve = 8

    def _insert(self, ticket):
        def rank(t):
            return (0 if t.priority == 'ui' else 2 if t.background else 1, t.created)
        index = next((i for i, identifier in enumerate(self.waiting)
                      if rank(self.tickets[identifier]) > rank(ticket)), len(self.waiting))
        self.waiting.insert(index, ticket.id)

    def _active(self):
        return sum(t.state in ('reserved', 'running') for t in self.tickets.values())

    def _background_active(self):
        return sum(t.background and t.state in ('reserved', 'running') for t in self.tickets.values())

    def _admit(self):
        if self.paused:
            return
        while self.waiting and self._active() < self.limit:
            if self.tickets[self.waiting[0]].background and self._background_active() >= 1:
                return
            ticket = self.tickets[self.waiting.popleft()]
            ticket.state = 'reserved'
            ticket.admitted = time.monotonic()
            ticket.event.set()

    def _status(self, ticket):
        position = list(self.waiting).index(ticket.id) + 1 if ticket.state == 'waiting' else 0
        result = {'id': ticket.id, 'state': ticket.state, 'position': position,
                'priority': ticket.priority,
                'active': self._active(), 'waiting': len(self.waiting), 'capacity': self.limit}
        if self.paused:
            result['busy_reason'] = self.busy_reason
        return result

    async def create(self, background=False, priority='api', owner='', fingerprint=''):
        async with self.lock:
            held = len(self.waiting) + sum(t.state == 'parked' for t in self.tickets.values())
            capacity = self.max_waiting + (self.ui_reserve if priority == 'ui' else 0)
            if held >= capacity and (self.paused or self._active() >= self.limit or (background and self._background_active() >= 1)):
                raise QueueFull()
            ticket = Ticket(secrets.token_urlsafe(24), time.monotonic(), background=background,
                            priority=priority, owner=owner, fingerprint=fingerprint)
            self.tickets[ticket.id] = ticket
            self._insert(ticket)
            if priority == 'ui':
                for other in self.tickets.values():
                    if other.priority != 'ui' and other.owner and other.state in ('reserved', 'running'):
                        other.preempt.set()
            self._admit()
            return self._status(ticket)

    async def park(self, identifier):
        # Called only after upstream cancellation/close has completed. Never
        # release a running GPU slot merely because preemption was requested.
        async with self.lock:
            ticket = self.tickets[identifier]
            ticket.state = 'parked'
            ticket.retry_until = time.monotonic() + self.retry_seconds
            self._admit()

    async def retry(self, identifier, owner, fingerprint):
        async with self.lock:
            ticket = self.tickets.get(identifier)
            if not ticket or ticket.owner != owner:
                raise RetryTicketError('retry_ticket_unavailable')
            if ticket.state != 'parked':
                raise RetryTicketError('retry_ticket_in_use')
            if ticket.retry_until <= time.monotonic():
                self.tickets.pop(identifier)
                raise RetryTicketError('retry_ticket_unavailable')
            if ticket.fingerprint != fingerprint:
                raise RetryTicketError('retry_ticket_mismatch')
            ticket.state = 'waiting'
            ticket.event.clear()
            ticket.preempt.clear()
            self._insert(ticket)
            self._admit()
            return self._status(ticket)

    async def status(self, identifier):
        async with self.lock:
            ticket = self.tickets.get(identifier)
            if not ticket:
                raise KeyError(identifier)
            return self._status(ticket)

    async def start(self, identifier):
        async with self.lock:
            ticket = self.tickets.get(identifier)
            if not ticket or ticket.state != 'reserved':
                raise KeyError(identifier)
            ticket.state = 'running'
            return self._status(ticket)

    async def release(self, identifier, cancel_only=False):
        async with self.lock:
            ticket = self.tickets.get(identifier)
            if not ticket or (ticket.state == 'parked' and not cancel_only) or (cancel_only and ticket.state == 'running'):
                return
            self.tickets.pop(identifier)
            if ticket.state == 'waiting':
                self.waiting.remove(identifier)
            ticket.event.set()
            self._admit()

    async def summary(self):
        async with self.lock:
            result = {'active': self._active(), 'waiting': len(self.waiting), 'capacity': self.limit}
            result.update(policy='web-ui-first', retry_seconds=self.retry_seconds,
                          parked=sum(t.state == 'parked' for t in self.tickets.values()),
                          ui_waiting=sum(self.tickets[i].priority == 'ui' for i in self.waiting))
            if self.paused:
                result['busy_reason'] = self.busy_reason
            return result

    async def pause(self, reason):
        async with self.lock:
            self.paused = True
            self.busy_reason = reason

    async def resume(self):
        async with self.lock:
            self.paused = False
            self.busy_reason = ''
            self._admit()

    async def expire(self):
        async with self.lock:
            now = time.monotonic()
            stale = [t.id for t in self.tickets.values()
                     if (t.state == 'reserved' and now - t.admitted > self.reservation_seconds)
                     or (t.state == 'waiting' and now - max(t.created, t.retry_until - self.retry_seconds) > self.waiting_seconds)
                     or (t.state == 'parked' and now > t.retry_until)]
            for identifier in stale:
                ticket = self.tickets.pop(identifier)
                if ticket.state == 'waiting':
                    self.waiting.remove(identifier)
                ticket.event.set()
            self._admit()
