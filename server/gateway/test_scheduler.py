import asyncio
import unittest
from unittest.mock import patch
from scheduler import Scheduler, QueueFull

class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_exclusive_gpu_pause_drains_and_bounds_waiters(self):
        queue = Scheduler(active=1, waiting=2)
        first = await queue.create()
        await queue.start(first['id'])
        await queue.pause('image generation')
        second = await queue.create()
        await queue.release(first['id'])
        self.assertEqual((await queue.summary())['active'], 0)
        self.assertEqual((await queue.status(second['id']))['state'], 'waiting')
        third = await queue.create()
        with self.assertRaises(QueueFull):
            await queue.create()
        await queue.resume()
        self.assertEqual((await queue.status(second['id']))['state'], 'reserved')
        self.assertEqual((await queue.status(third['id']))['position'], 1)
    async def test_fifo_shared_capacity_and_cancellation(self):
        queue = Scheduler(active=2, waiting=3)
        first, second, third, fourth = [await queue.create() for _ in range(4)]
        self.assertEqual((await queue.status(third['id']))['position'], 1)
        self.assertEqual((await queue.status(fourth['id']))['position'], 2)
        await queue.start(first['id'])
        # Canceling a live inference must not free its slot while it is still running.
        await queue.release(first['id'], cancel_only=True)
        self.assertEqual((await queue.summary())['active'], 2)
        await queue.release(second['id'])
        self.assertEqual((await queue.status(third['id']))['state'], 'reserved')
        self.assertEqual((await queue.status(fourth['id']))['position'], 1)
        await queue.release(first['id'])
        self.assertEqual((await queue.status(fourth['id']))['state'], 'reserved')
        self.assertEqual((await queue.summary())['active'], 2)

    async def test_full_queue_and_abandoned_reservation(self):
        queue = Scheduler(active=1, waiting=1, reservation_seconds=1)
        first = await queue.create()
        second = await queue.create()
        with self.assertRaises(QueueFull):
            await queue.create()
        queue.tickets[first['id']].admitted -= 2
        await queue.expire()
        self.assertEqual((await queue.status(second['id']))['state'], 'reserved')
        with self.assertRaises(KeyError):
            await queue.status(first['id'])

    async def test_waiting_cancellation_does_not_strand_next(self):
        queue = Scheduler(active=1)
        first, second, third = [await queue.create() for _ in range(3)]
        await queue.release(second['id'])
        await queue.release(first['id'])
        self.assertEqual((await queue.status(third['id']))['state'], 'reserved')

class BackgroundPriorityTests(unittest.IsolatedAsyncioTestCase):
    async def test_interactive_overtakes_waiting_background(self):
        q=Scheduler(active=1)
        running=await q.create()
        background=await q.create(background=True)
        interactive=await q.create()
        await q.release(running['id'])
        self.assertEqual((await q.status(interactive['id']))['state'],'reserved')
        self.assertEqual((await q.status(background['id']))['state'],'waiting')
        await q.release(interactive['id'])
        self.assertEqual((await q.status(background['id']))['state'],'reserved')
