"""Load the same-origin desktop extension without modifying upstream files."""


class DesktopScript:
    tag = b'<script defer src="/api/localgpt/features.js"></script>'

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        if (scope['type'] != 'http' or scope['method'] != 'GET'
                or not (path == '/' or path.startswith('/c/'))):
            return await self.app(scope, receive, send)
        # Request plain HTML. Do not apply a file-send shortcut to the SPA shell.
        extensions = dict(scope.get('extensions', {}))
        extensions.pop('http.response.pathsend', None)
        scope = dict(scope, extensions=extensions, headers=[
            (k, v) for k, v in scope['headers']
            if k.lower() not in (b'accept-encoding', b'if-none-match', b'if-modified-since')])
        pending = None
        body = bytearray()

        async def edit(message):
            nonlocal pending
            if message['type'] == 'http.response.start' and message['status'] == 200:
                headers = dict(message['headers'])
                if (headers.get(b'content-type', b'').split(b';')[0] == b'text/html'
                        and b'content-encoding' not in headers):
                    pending = message
                    return
            if pending is None:
                return await send(message)
            body.extend(message['body'])
            if message.get('more_body'):
                return
            data = bytes(body)
            if self.tag not in data:
                data = data.replace(b'</head>', self.tag + b'</head>', 1)
            headers = [(k, v) for k, v in pending['headers']
                       if k.lower() not in (b'content-length', b'etag', b'last-modified')]
            headers.append((b'content-length', str(len(data)).encode()))
            await send(dict(pending, headers=headers))
            await send(dict(message, body=data))

        await self.app(scope, receive, edit)
