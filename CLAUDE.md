# itzamna — Local AI Agent Infrastructure

## Orchestration Strategy

Claude Code is the orchestrator. Before solving tasks directly, delegate to the local Ollama instance first.

### Available local models (http://localhost:11434)
- `qwen3-coder:30b` — prefer for coding, Dockerfiles, shell scripts, config files
- `qwen3:8b` — prefer for general reasoning, explanations, analysis
- `qwen3.5:4b` — prefer for quick/simple lookups or when speed matters

### Delegation rules
1. **Try Ollama first** using the `ollama` MCP tool with the appropriate model
2. **Evaluate the response**: if it's complete and correct, use it
3. **Augment or override** if Ollama's response is incomplete, incorrect, or unsafe
4. For tasks requiring real-time data (web search, file reads, bash execution), handle directly — Ollama cannot do these

### Model selection guide
| Task type | Model |
|-----------|-------|
| Write/fix code, Dockerfiles, compose files | `qwen3-coder:30b` |
| Explain concepts, analyze configs | `qwen3:8b` |
| Simple one-liners, quick answers | `qwen3.5:4b` |

## Project context

This is a local AI infrastructure stack (Ollama + Open WebUI) running on Arch Linux with NVIDIA GPU support.
It is a **development/test setup — NOT production ready**.

### Services
- **ollama** — LLM inference API on port 11434, custom Arch+CUDA image
- **ollama-pull** — one-shot init container; pulls models into the shared volume before `ollama` starts
- **itzamna-mcp** — MCP server exposing stack info to Claude Code over HTTP (port 8000)
- **open-webui** — Chat UI on port 3000

### Key files
- `docker-compose.yml` — full stack definition
- `Dockerfile.ollama` — custom Ollama image (Arch + CUDA)
- `Dockerfile.mcp` — MCP server image
- `.env` — `MYUSER`, `OLLAMA_DATA`, `PULL_MODELS`
- `.env-webui` — WebUI auth settings
- `mcp_server.py` — FastMCP server exposing stack info as MCP tools (see below)

## Build & GPU notes

### Arch rolling-release requirement
`Dockerfile.ollama` runs `pacman -Syu` before installing packages. This is required on
Arch — skipping it causes ABI mismatches (e.g. curl vs ngtcp2) that silently break builds.
Do not remove or merge this step with the package install layer.

### Ollama installation
Ollama is installed from the official GitHub release tarball (`ollama-linux-amd64.tar.zst`),
not via `install.sh`. The install script exits 0 without placing the binary in container
environments (no systemd), so the tarball is fetched and extracted to `/usr/local` directly.
Tarball format is `.tar.zst` (Zstandard) as of Ollama v0.23+.

### NVIDIA GPU (CUDA) in Docker
Two settings in `docker-compose.yml` are required for CUDA to work inside the `ollama` container:
- `runtime: nvidia` — explicit runtime declaration
- `NVIDIA_DRIVER_CAPABILITIES=compute,utility` — without this, the NVIDIA Container Runtime
  only injects graphics/utility libraries and omits `libcuda.so`, causing Ollama to fall back to CPU

The host must have an up-to-date `nvidia-container-toolkit`. Older toolkit versions do not
correctly inject CUDA libraries for newer GPU architectures. Update via `pacman -Syu nvidia-container-toolkit`
then `systemctl restart docker` if Ollama reports `library=cpu` at startup despite a GPU being present.

### Diagnosing CPU fallback
If Ollama logs show `library=cpu` and `total_vram=0 B` at startup:
1. Verify `libcuda.so` is being injected: `docker exec <container> cat /proc/mounts | grep libcuda`
2. Test CUDA init: `docker exec <container> python3 -c "import ctypes; lib=ctypes.CDLL('/lib/libcuda.so.1'); print(lib.cuInit(0))"`
   — should print `0`; `999` means the runtime or toolkit setup is incomplete

## itzamna MCP server

Use the `itzamna` MCP tools **before** querying Ollama for stack metadata — they read local config files without network calls.

| Tool | When to use |
|------|-------------|
| `get_stack_info()` | Quick orientation: services, URLs, configured models |
| `list_configured_models()` | Which models are in `.env` (no Ollama needed) |
| `list_services()` | Full service list from `docker-compose.yml` |
| `list_live_models()` | Actually-loaded models from the running Ollama instance |
