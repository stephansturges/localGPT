"""Exercise the gateway in process without running a model or using real keys."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
import runtime_paths


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(runtime_paths, 'STATE', Path(tmp) / 'state'))
        runtime_paths.initialize()
        self.key = runtime_paths.read_key('gateway')
        spec = importlib.util.spec_from_file_location('test_gateway', Path(__file__).with_name('server.py'))
        gateway = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gateway)
        await self.enterAsyncContext(gateway.lifespan(gateway.app))
        await gateway.app.state.client.aclose()
        gateway.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(self.upstream))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=gateway.app), base_url='http://backend.example'))
        self.headers = {'Authorization': 'Bearer ' + self.key}
        self.tickets = '/internal/queue/tickets'
        self.chat = '/v1/chat/completions'

    def upstream(self, request):
        self.assertEqual(request.headers['authorization'], 'Bearer ' + self.key)
        payload = json.loads(request.content)
        self.assertNotIn('_local_ai_queue_ticket', payload)
        if request.url.path == self.chat + '/input_tokens':
            return httpx.Response(200, json={'input_tokens': 9})
        self.assertEqual(request.url.path, self.chat)
        if payload['stream']:
            return httpx.Response(200, stream=httpx.ByteStream(b'data: [DONE]\n\n'))
        return httpx.Response(200, json={'choices': []})

    async def test_access_and_key_reuse(self):
        self.assertEqual((await self.client.get('/v1/models')).status_code, 401)
        self.assertEqual((await self.client.post(self.tickets)).status_code, 401)
        runtime_paths.initialize()
        self.assertEqual(runtime_paths.read_key('gateway'), self.key)
        self.assertNotEqual(runtime_paths.read_key('voice'), self.key)
        self.assertEqual((await self.client.get('/v1/models', headers=self.headers)).status_code, 200)

    async def test_ticket_and_tokenizer(self):
        self.client.headers.update(self.headers)
        for stream in (False, True):
            ticket = (await self.client.post(self.tickets + '?priority=ui')).json()
            body = {'messages': [{'role': 'user', 'content': 'Hello'}],
                    '_local_ai_queue_ticket': ticket['id'], 'stream': stream}
            tokens = await self.client.post('/internal/tokenizer/tokenize', json=body)
            self.assertEqual(tokens.json(), {'count': 9})
            result = await self.client.post(self.chat, json=body)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.text if stream else result.json(),
                             'data: [DONE]\n\n' if stream else {'choices': []})
            self.assertEqual((await self.client.get(self.tickets + '/' + ticket['id'])).status_code, 410)

    async def test_invalid_media_releases_ticket(self):
        self.client.headers.update(self.headers)
        ticket = (await self.client.post(self.tickets)).json()
        image = {'type': 'image_url', 'image_url': {'url': 'https://example.com/image'}}
        body = {'messages': [{'role': 'user', 'content': [image]}], '_local_ai_queue_ticket': ticket['id']}
        self.assertEqual((await self.client.post(self.chat, json=body)).status_code, 400)
        self.assertEqual((await self.client.get(self.tickets + '/' + ticket['id'])).status_code, 410)
