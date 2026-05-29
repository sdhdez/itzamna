# itzamna — Local AI Agent Infrastructure

## Ground rules

1. **Stay in the project directory.** Only read, search, or execute within `./` (the project root). Never access system paths (`~`, `/root`, `/tmp`, `/usr`, `/var`, package caches, or any path outside this repo). If information is not in this directory, say so and ask the user.

2. **Never assume — ask first.** This applies to every aspect: system state, installed tools, package contents, user intent, what a command does on this specific system, what the user wants next, or any inference not directly supported by project files or the user's explicit words. If something is not stated or directly visible in `./`, stop and ask.

## Local memory

At the start of every session, read `.claude/memory/MEMORY.md` for persistent context about this project and working preferences. Write new memories there (not to `~/.claude/`).

## Coding guidelines

Behavioral guidelines to reduce common LLM coding mistakes.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them — don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

### 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it — don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

### 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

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
- **playwright-mcp** — Playwright MCP server (headless Chromium) over HTTP (port 8931)
- **open-webui** — Chat UI on port 3000

### Key files
- `docker-compose.yml` — full stack definition
- `Dockerfile.ollama` — custom Ollama image (Arch + CUDA)
- `Dockerfile.mcp` — MCP server image
- `.env` — `MYUSER`, `OLLAMA_DATA`, `PULL_MODELS`, `OLLAMA_URL`, `WEBUI_URL`
- `.env-webui` — WebUI auth settings
- `mcp_server.py` — FastMCP server exposing stack info as MCP tools (see below)
- `Dockerfile.devel` — dev image (Arch + ollama-cuda); not used in main compose
- `.mcp.json` — Claude Code MCP client config: `ollama` server (npx ollama-mcp), `itzamna` server (HTTP localhost:8000), and `playwright` server (HTTP localhost:8931)
- `conda/environment.yml` — conda environment with Node.js; required for the `ollama` MCP stdio server (`npx ollama-mcp`). Install to `.conda/` with `conda env create -f conda/environment.yml --prefix .conda`, then activate with `conda activate ./.conda`.
- `configs/` — `pacman.conf` and `vimrc` copied into all three Dockerfiles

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

Three MCP servers are configured in `.mcp.json`. The `ollama` server (via `npx -y ollama-mcp`) provides direct model interaction with the running Ollama instance. The `playwright` server (HTTP at `localhost:8931/mcp`) provides headless-Chromium browser automation. The `itzamna` server (HTTP at `localhost:8000/mcp`) exposes a live model inventory by querying the running Ollama instance.

| Tool | When to use |
|------|-------------|
| `list_live_models()` | List all Ollama models with size, quantization, and which are currently loaded in GPU memory |
