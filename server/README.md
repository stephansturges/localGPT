# Running localGPT

The components run as separate processes under one unprivileged user on Linux. Start in this directory with the environment from the [quick start](../README.md#try-it-locally). Run `python run.py init` once. It creates private directories and service keys, preserves existing keys and refuses a state directory inside this checkout.

## Model gateway

1. Set `LOCALGPT_CONTEXT` in the gateway and WebUI environments to the context length supported by your model server. The default is 131072 tokens.
2. Run a compatible llama.cpp server on loopback port 18021, with your own weights and the model alias `muse-glimmer-1.5-30b-abliterated`. Configure its API key file to use `gateway/api_key.txt` under the state directory. Keep the key out of command lines and shell history.
3. Start `python run.py gateway`. Check the upstream health with `curl --fail http://127.0.0.1:18022/health`. Inference and queue requests must arrive over loopback with the gateway key in the Authorization header.

The single-model gateway forwards chat completions, completions and responses. The upstream needs to implement the corresponding API, including `/tokenize`, `/detokenize` and `/v1/chat/completions/input_tokens` for context accounting. Streaming uses server-sent events. Disable buffering in any proxy serving chat traffic.

## Open WebUI

Install [Open WebUI](https://github.com/open-webui/open-webui) separately in the WebUI environment along with the dependencies in `requirements.txt`. The extension targets the Python interfaces of version 0.12.0. It hooks internal APIs, so verify compatibility before upgrading. Keep upstream branding and license terms in place.

Build the [phone client](../phone/README.md), then start `python run.py webui`. This uses a separate data directory under `LOCALGPT_HOME` and connects to the gateway on port 18022. Start with a clean environment and no inherited database or provider configuration. Use the normal Open WebUI setup at `http://127.0.0.1:8080/` and create your own account. Review signup settings before allowing other users. Sign in on the same origin before visiting `/phone/`.

- Enable native tool calling for the Glimmer model and use the [chat prompt](../prompts/chat.md) as its system instructions. Grant only the tools and workspace permissions each account needs.
- For early context checks and queue status, register [context_budget_filter.py](context_budget_filter.py) and [queue_filter.py](queue_filter.py) as enabled global request filters in that order. The launcher makes their Python imports available. Filter registration and model profiles live in your own WebUI database.
- The desktop script loads on the home screen and chat pages. For mobile access, terminate HTTPS at your own trusted proxy. Forward WebSocket upgrades and keep the phone client, API and desktop on one origin. Block external requests to internal routes, including `/api/localgpt/internal/`. Keep the gateway, workers and model ports private.

## Research and browsing

- Install `langgraph` and `langgraph-checkpoint-sqlite` in a worker environment and run `python run.py worker` alongside WebUI. It requests work from WebUI on port 8080 and stores checkpoints outside the repository. Research requires web search and knowledge workspace permissions.
- Search can contact public providers. The local search fallback expects a SearXNG-compatible JSON endpoint on loopback port 18023. Review [search_provider.py](localgpt/search_provider.py) and [sources.py](localgpt/sources.py) before enabling network access.
- For interactive pages, install Playwright in a browser environment with the server dependencies and run `python -m playwright install chromium`. Alternatively, set `LOCALGPT_BROWSER` to a compatible browser executable. Run `python run.py browser` with the Chromium sandbox available. It binds the service on port 18031 and an authenticated outbound proxy on 18032. Use a separate network sandbox for untrusted web content.

## Voice

Install the server dependencies plus `av`, `numpy`, `faster-whisper`, `lingua-language-detector` and `piper-tts` in a voice environment. Supply your own licensed model files under the state directory.

| Location under `voice/` | Contents |
| --- | --- |
| `models/whisper-small/` | Local faster-whisper model directory |
| `models/piper/` | `en_US-lessac-medium.onnx`, `fr_FR-siwis-medium.onnx` and their matching `.onnx.json` files |
| `setup/runtime.json` | `{"device":"cpu","compute_type":"int8"}` |
| `data/tts-runtime.json` | `{"languages":{"en":{"engine":"piper"},"fr":{"engine":"piper"}}}` |

Start `python run.py voice` on loopback port 18024. The baseline uses one Piper voice per language. Additional speaker presets need separate engines and weights. Phone dictation also uses the Open WebUI audio settings. The live microphone requires a secure browser context.

## Deployment boundaries

The gateway and offline tests run independently of the optional services. The tests exercise mocked inference, filter behavior and serving logic. Verify your own model, database, external providers and browser permissions before opening access. The image editing adapter expects a separate backend on port 18025. Keep optional tools disabled until their dependencies are ready.
