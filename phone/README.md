# localGPT phone client

The phone client uses the same Open WebUI session and saved conversations as the desktop app. It streams replies, shows source links and research progress, supports editing and retries, and offers dictation and spoken conversation.

## Build and serve

From this directory, use Node.js 22 or later with npm.

```sh
npm ci
npm test
npm run build
```

Serve the contents of `dist/` under **`/phone/`** on the same HTTPS origin as Open WebUI. For example, a reverse proxy can serve this directory as static files while leaving all other URLs with the existing app. Keep the trailing slash. The build writes `index.html`, content-hashed scripts and styles, `release.json` and third-party notices. Deploy the files together and let the browser revalidate `index.html`. Use a fresh build directory when changing the optional assets.

Sign in to Open WebUI and open `/phone/` in that browser. The client expects the standard browser session, WebUI chat and file APIs under `/api/`, and WebSocket support on `/ws/socket.io`. It keeps chat IDs in the query string so reloading a chat works on an ordinary static server. The **Full WebUI** action opens the original app. The Glimmer model ID in [mobile.js](mobile.js) enables the reasoning controls. A different available model can be selected in the header.

- Voice chat and dictation need microphone permission. Voice chat uses `/api/localgpt/transcribe` for server recognition and `/api/localgpt/speech` for reply playback. The dictation button uses Open WebUI’s `/api/v1/audio/transcriptions`.
- Research needs the localGPT extension at `/api/localgpt/research/jobs`. The available web, image and memory tools depend on the configured model and the signed-in user's permissions.
- The browser tests run offline when `playwright-core` and its Chromium build are available locally. Without them, the Node test runner skips those checks.

## Optional on-device speech recognition

The standard build uses server transcription. For English and French live captions, obtain a clean copy of [TinyASR at the pinned revision](https://github.com/dkaraush/tinyasr/tree/39021c5372df3d311c9968583c60331e03ab097b) outside this project. Include its source tree, build scripts, license, `web/tinyasr.wasm` and these compressed packs.

- `models/silero_vad.onnx.gz`
- `models/en-ru-uk.tzf.gz`
- `models/fr-de.tzf.gz`

With Python 3 installed, point the build at that directory.

```sh
TINYASR_DIR=/path/to/tinyasr npm run build
```

The [packager](pack_asr.py) checks SHA-256 digests of the source file index, Wasm and model packs. It copies the verified files into the build and produces a corresponding source archive with TinyASR and Silero notices. Keep these files together when serving the optional build. Serve the `.bin` files as the original bytes without a gzip Content-Encoding header. The worker verifies and decompresses them itself.

The first use loads about 36 MB from your server. Only model files are cached in IndexedDB. The conversation still goes through the server. If on-device transcription fails, the app falls back to sending the recorded turn to the server for transcription. The separate dictation button also uses server recognition.

See [frontend license notices](THIRD-PARTY-NOTICES.txt) and the [Silero license](SILERO-LICENSE.txt).
