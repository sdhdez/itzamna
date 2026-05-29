# itzamna

> **This is a development/test setup. It is NOT ready for production.**
> Credentials are stored in plain `.env` files, auth is disabled in the UI,
> and no TLS or network isolation is configured.

Local AI agent infrastructure running on Arch Linux with NVIDIA GPU support.
Provides a self-hosted LLM stack accessible from the local network.

## Stack

| Service | Image | Port | Purpose |
|---------|-------|------|---------|
| `ollama` | `local build` (Arch + CUDA) | 11434 | LLM inference API |
| `ollama-pull` | same | — | One-time model downloader (init container) |
| `itzamna-mcp` | `local build` (Arch + Python) | 8000 | MCP server for Claude Code integration |
| `playwright-mcp` | `mcp/playwright` | 8931 | Headless-Chromium browser automation (MCP) |
| `open-webui` | `openwebui/open-webui:latest` | 3000 | Chat UI |

`Dockerfile.devel` is also present in the repo — a standalone dev image (Arch + ollama-cuda) not included in the main compose stack.

## Use cases

- Local LLM inference with GPU acceleration (no data leaves the machine)
- Chat interface via Open WebUI at `http://localhost:3000`
- Raw API access at `http://localhost:11434` (OpenAI-compatible)
- Multi-model setup: conversational, coding, and browser-control models loaded from a single env var

## Requirements

- Docker with the NVIDIA Container Toolkit (`nvidia-ctk`)
- An NVIDIA GPU with enough VRAM for the models you configure
- A bind-mount directory for model storage (set via `OLLAMA_DATA`)

## Local environment

A conda environment provides Node.js and `npx`, required by the `ollama` MCP server in `.mcp.json`.

```bash
conda env create -f conda/environment.yml --prefix .conda
conda activate ./.conda
```

The environment is created locally in `.conda/` inside the project directory. Once active, `npx` is available in `$PATH` and Claude Code can spawn the `ollama-mcp` stdio server automatically.

## Configuration

Copy and edit the env files before starting:

```
.env          # core settings (user, model list, volume path)
.env-webui    # Open WebUI auth settings
```

### `.env`

```env
MYUSER=hunahpu                          # non-root user inside the ollama container
OLLAMA_DATA=/path/to/your/volume        # host path where models are stored
PULL_MODELS=qwen3:8b qwen3-coder:30b   # space-separated list of models to pull on first run
OLLAMA_URL=http://ollama:11434          # Ollama API URL used by open-webui and itzamna-mcp
WEBUI_DATA=/path/to/webui/volume        # host path for Open WebUI data (bind mount)
WEBUI_URL=http://localhost:3000         # Open WebUI public URL (informational; unused by compose)
```

> **Do not use `OLLAMA_MODELS`** — that is a reserved ollama env var for the storage path.

### `.env-webui`

Controls Open WebUI authentication. See `docker-compose.yml` comments for available vars.

## Claude Code / MCP integration

The stack includes an MCP server (`itzamna-mcp`) that exposes stack metadata to Claude Code.
When the stack is running, Claude Code connects automatically via `.mcp.json`.

Three MCP servers are registered:
- `ollama` — direct model access via `npx -y ollama-mcp` (requires Node.js on the host)
- `itzamna` — live Ollama model inventory over HTTP at `http://localhost:8000/mcp`
- `playwright` — headless-Chromium browser automation over HTTP at `http://localhost:8931/mcp`

No manual configuration is needed; `.mcp.json` is committed to the repo.

To load or reload MCP servers after starting the stack or changing `.mcp.json`, reload the VS Code window:

```
Ctrl+Shift+P → Developer: Reload Window
```

After reload, all three servers should appear as **Connected** in the MCP panel (accessible via the Claude Code chat).

## Usage

**First run** — builds the image, downloads models, then starts all services:

```bash
sudo docker compose up --build
```

`ollama-pull` runs first, downloads all models from `PULL_MODELS` into the shared volume,
then exits. `ollama` starts only after `ollama-pull` completes successfully.
Re-running is safe — `ollama pull` skips models that are already present.

**Subsequent runs:**

```bash
sudo docker compose up
```

**Add a new model** — add it to `PULL_MODELS` in `.env` and restart:

```bash
sudo docker compose up ollama-pull   # pulls missing models
sudo docker compose restart ollama
```

**API test:**

```bash
# list loaded models
curl http://localhost:11434/api/tags

# generate a response
curl http://localhost:11434/api/generate -d '{
  "model": "qwen3:8b",
  "prompt": "Hello",
  "stream": false
}'
```

## Known limitations (test version)

- No TLS — traffic is plain HTTP
- `WEBUI_AUTH=False` — the UI has no login, anyone on the network can access it
- Credentials in `.env-webui` are plain text — do not commit them
- No resource limits set on containers beyond `shm_size`
