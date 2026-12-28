import unittest

import httpx
from starlette.responses import HTMLResponse, JSONResponse

from desktop import DesktopScript


class Desktop(unittest.IsolatedAsyncioTestCase):
    async def test_only_chat_html_changes(self):
        async def app(scope, receive, send):
            response = JSONResponse({}) if scope['path'] == '/c/data' else HTMLResponse('<head></head>')
            await response(scope, receive, send)

        transport = httpx.ASGITransport(app=DesktopScript(app))
        async with httpx.AsyncClient(transport=transport, base_url='http://backend.example') as client:
            for path in ('/', '/c/chat'):
                response = await client.get(path)
                self.assertEqual(response.content.count(DesktopScript.tag), 1)
                self.assertEqual(int(response.headers['content-length']), len(response.content))
            self.assertEqual((await client.get('/phone/')).text, '<head></head>')
            self.assertEqual((await client.get('/c/data')).json(), {})
