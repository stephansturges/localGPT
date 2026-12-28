"""Launch one localGPT service per process. Run from a fresh environment."""
import argparse
import os
from pathlib import Path
import runpy
import sys

from runtime_paths import STATE, initialize, read_key

HERE = Path(__file__).resolve().parent
PORTS = {'webui': 8080, 'browser': 18031, 'voice': 18024}


def webui():
    # Keep both the single and multi-provider defaults on the same local gateway.
    url = 'http://127.0.0.1:18022/v1'
    key = read_key('gateway')
    os.environ.update(DATA_DIR=str(STATE / 'webui'), WEBUI_SECRET_KEY=read_key('webui'),
                      WEBUI_AUTH='true', ENABLE_OLLAMA_API='false', ENABLE_OPENAI_API='true',
                      OPENAI_API_BASE_URL=url, OPENAI_API_BASE_URLS=url,
                      OPENAI_API_KEY=key, OPENAI_API_KEYS=key)
    from open_webui.main import app
    from starlette.staticfiles import StaticFiles
    from localgpt import api, search_api, voice_context
    from desktop import DesktopScript

    api.install(app)
    search_api.install(app)
    voice_context.install(app)
    app.add_middleware(DesktopScript)
    phone = HERE.parent / 'phone' / 'dist'
    if (phone / 'index.html').is_file():
        app.mount('/phone', StaticFiles(directory=phone, html=True), name='phone')
        app.router.routes.insert(0, app.router.routes.pop())
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('service', choices=['init', 'gateway', 'worker', *PORTS])
    service = parser.parse_args().service
    os.umask(0o077)
    if service == 'init':
        initialize()
        print('Initialized private state. Existing keys preserved.')
        return
    read_key(service)
    sys.path.insert(0, str(HERE / 'gateway'))
    if service in ('gateway', 'worker'):
        script = HERE / ('gateway/server.py' if service == 'gateway' else 'worker.py')
        runpy.run_path(str(script), run_name='__main__')
        return
    import uvicorn
    if service == 'webui':
        app = webui()
    else:
        sys.path.insert(0, str(HERE / service))
        app = runpy.run_path(str(HERE / service / 'server.py'), run_name='localgpt_' + service)['app']
    uvicorn.run(app, host='127.0.0.1', port=PORTS[service], proxy_headers=False, access_log=False)


if __name__ == '__main__':
    main()
