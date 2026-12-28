"""Offline WebUI filter checks. Exercise real HTTPX clients over MockTransport."""
import asyncio
import importlib.util
import json
from pathlib import Path
import ssl
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

import httpx


ROOT = Path(__file__).resolve().parents[1]
TICKET = '_local_ai_queue_ticket'


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FilterChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # These tests use fit() directly, without a WebUI database or profile.
        dependencies = {
            'media_policy': SimpleNamespace(validate_media=lambda body: None),
            'serving_limits': SimpleNamespace(context_for=lambda model: 131072),
            'localgpt.tokenization': SimpleNamespace(normalized_messages=lambda rows: rows),
            'localgpt.context_awareness': SimpleNamespace(remember=Mock()),
        }
        if importlib.util.find_spec('pydantic') is None:
            dependencies['pydantic'] = SimpleNamespace(BaseModel=object, Field=Mock())
        self.enterContext(patch.dict(sys.modules, dependencies))
        self.create = self.enterContext(patch.object(
            httpx, 'create_ssl_context', wraps=httpx.create_ssl_context))
        self.budget = load('context_budget_filter')
        self.queue = load('queue_filter')
        self.create.assert_not_called()
        self.key = Mock()
        self.key.read_text.return_value = 'initial'
        self.budget.KEY_FILE = self.key
        self.queue.STATE = Mock()
        self.queue.STATE.__truediv__ = Mock(return_value=self.key)

        self.requests = []
        self.clients = []
        self.responses = []
        self.sleep = AsyncMock()
        # Replacing the module binding leaves asyncio available to HTTPX and AnyIO.
        self.queue.asyncio = self.budget.asyncio = SimpleNamespace(
            sleep=self.sleep, get_running_loop=asyncio.get_running_loop)

        def respond(request):
            self.requests.append(request)
            return self.responses.pop(0)

        client = httpx.AsyncClient

        def new_client(**kwargs):
            self.assertIs(kwargs['trust_env'], False)
            context = kwargs['verify']
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            instance = client(transport=httpx.MockTransport(respond), **kwargs)
            self.clients.append((instance, context))
            return instance

        self.enterContext(patch.object(httpx, 'AsyncClient', new_client))

    def tearDown(self):
        self.assertFalse(self.responses)
        self.assertEqual(len(set(c for c, _ in self.clients)), len(self.clients))
        self.assertTrue(all(c.is_closed for c, _ in self.clients))

    async def test_idle_uses_fresh_keys_and_tickets_without_sleep(self):
        for i, key in enumerate(('first', 'second'), 1):
            self.key.read_text.return_value = key
            self.responses.extend([
                httpx.Response(200, json={'state': 'reserved', 'id': key}),
                httpx.Response(200, json={}),
                httpx.Response(200, json={'count': 131072 - 512 - i}),
            ])
            body = await self.queue.Filter().request({'messages': [
                {'role': 'user', 'content': f'question {i}'}]})
            fitted = await self.budget.Filter().fit(body, preserve_messages=True,
                                                    reserve_answer=True)
            self.assertEqual(fitted[TICKET], key)
            self.assertEqual(fitted['max_tokens'], i)
            self.assertEqual(self.requests[-3].url.params['priority'], 'ui')
            self.assertEqual(self.requests[-2].url.path, '/internal/queue')
            self.assertEqual(self.requests[-1].url.path, '/internal/tokenizer/tokenize')
            self.assertTrue(all(req.headers['Authorization'] == 'Bearer ' + key
                                for req in self.requests[-3:]))
            payload = json.loads(self.requests[-1].content)
            self.assertEqual(payload[TICKET], key)
            self.assertEqual(payload['messages'], body['messages'])
        self.sleep.assert_not_awaited()
        self.assertEqual(self.create.call_args_list, [call(trust_env=False)] * 2)
        contexts = [ctx for _, ctx in self.clients]
        self.assertEqual(len(contexts), 4)
        self.assertIsNot(contexts[0], contexts[1])
        self.assertIs(contexts[0], contexts[2])
        self.assertIs(contexts[1], contexts[3])

    async def test_waiting_backoff_preserves_retry_after_and_status_events(self):
        self.responses.append(httpx.Response(429, headers={'Retry-After': '4'}))
        for position in (2, 2, 1, 1, 1):
            self.responses.append(httpx.Response(200, json={
                'id': 'wait', 'state': 'waiting', 'position': position}))
        self.responses.append(httpx.Response(200, json={'state': 'reserved'}))
        emit = AsyncMock()
        result = await self.queue.Filter().request({}, emit)
        self.assertEqual(result[TICKET], 'wait')
        self.assertEqual(self.sleep.await_args_list, [
            call(4), call(.1), call(.2), call(.4), call(.5), call(.5)])
        self.assertEqual([a.args[0]['data']['done'] for a in emit.await_args_list],
                         [False, False, False, True])
        self.assertEqual([r.method for r in self.requests], ['POST'] * 2 + ['GET'] * 5)

    async def test_cancelled_wait_releases_ticket_with_new_client(self):
        self.responses.extend([
            httpx.Response(200, json={'state': 'waiting', 'id': 'cancel', 'position': 1}),
            httpx.Response(204),
        ])
        self.sleep.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.queue.Filter().request({})
        self.assertEqual(self.requests[-1].method, 'DELETE')
        self.assertEqual(self.requests[-1].url.path, '/internal/queue/tickets/cancel')
        self.assertEqual(self.requests[-1].extensions['timeout']['read'], 5)
        self.assertEqual(len(self.clients), 2)
        self.assertIs(self.clients[0][1], self.clients[1][1])
        self.create.assert_called_once_with(trust_env=False)

    async def test_stale_ticket_failure_keeps_gateway_detail(self):
        self.responses.extend([
            httpx.Response(200, json={}),
            httpx.Response(410, json={'detail': 'Expired queue reservation'}),
        ])
        with self.assertLogs('localgpt.context_budget', level='ERROR'):
            with self.assertRaisesRegex(RuntimeError, 'HTTP 410.*Expired queue reservation'):
                await self.budget.Filter().fit({TICKET: 'expired', 'messages': []},
                                               preserve_messages=True, reserve_answer=True)
        self.assertEqual(json.loads(self.requests[-1].content)[TICKET], 'expired')
        self.sleep.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
