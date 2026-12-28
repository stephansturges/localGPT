# localGPT

Run a chat assistant on your own model server. Use the desktop interface for research and the phone interface for text, dictation and live voice. The inference gateway gives interactive conversations priority over background work.

| Component | What it does |
| --- | --- |
| [Server](server/README.md) | Queues requests, streams responses, checks context limits and connects Open WebUI to local tools. |
| [Phone](phone/README.md) | Shares chats with the desktop, displays citations and shows when the microphone is listening. Supports optional on-device speech recognition. |
| [Research](server/README.md#research-and-browsing) | Reads public pages, saves sources and resumes background research from checkpoints. |
| [Prompts](prompts/) | Provides separate instructions for [chat](prompts/chat.md) and [extended research](prompts/deep.md). |
| [Blender exporter](assets/README.md) | Builds a scene from a JSON plan, checks geometry and groups parts for material assignment. Works independently of the chat server. |

## Try it locally

Use Python 3.11 on Linux and a new virtual environment. The first command below creates an environment outside the checkout. The tests use simulated model responses.

```sh
python3.11 -m venv ../localgpt-env
. ../localgpt-env/bin/activate
cd server
python -m pip install -r requirements.txt
PYTHONPATH=.:gateway python -m unittest discover -s gateway
PYTHONPATH=.:gateway python -m unittest discover -s tests
python run.py init
```

[Start the model gateway and connect Open WebUI](server/README.md). To use the phone interface, [build the client](phone/README.md) before starting WebUI and open `/phone/` after signing in.

## What stays on your machine

Initialization creates fresh service keys under `~/.local/share/localgpt` by default. Choose a separate private directory with `LOCALGPT_HOME` before initialization. Use the same setting for all services. Keep the directory out of version control and protect its backups. It can contain conversations, documents, research history, provider credentials and user settings.

Inference runs on your configured server. Web search and browsing send queries or page requests to external services. For offline use, disable web tools and external integrations and preinstall the required models.

This source distribution includes the application code and offline exporter. Supply your own model weights, Open WebUI installation, accounts, provider settings and network configuration. The optional image backend and automated 3D generation service are separate. See [phone notices](phone/THIRD-PARTY-NOTICES.txt) and the [Silero license](phone/SILERO-LICENSE.txt) for third-party terms.
