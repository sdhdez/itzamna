"""
itzamna MCP server — unified model inventory across Ollama and vLLM backends.

Reads OLLAMA_URL (required), VLLM_EMBED_URL and VLLM_GEN_URL (optional) from
the environment. All env vars are validated once at startup.

Tools:
  list_live_models() — all available models across every configured backend,
                       including which Ollama models are currently loaded in GPU memory.
"""
import asyncio
import os
import re

import httpx
from fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Config — read once at startup, fail loudly if required vars are missing
# ---------------------------------------------------------------------------

def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set")
    return value

def _valid_url(value: str, name: str) -> str:
    if not re.match(r"^https?://[^\s]+$", value):
        raise ValueError(f"'{name}' does not look like a valid URL: {value!r}")
    return value

def _optional_url(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    return _valid_url(value, name)


OLLAMA_URL     = _valid_url(_require("OLLAMA_URL"), "OLLAMA_URL")
VLLM_EMBED_URL = _optional_url("VLLM_EMBED_URL")
VLLM_GEN_URL   = _optional_url("VLLM_GEN_URL")

# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = FastMCP("itzamna")


async def _ollama_models(client: httpx.AsyncClient) -> list[dict]:
    try:
        tags, ps = await asyncio.gather(
            client.get(f"{OLLAMA_URL}/api/tags", timeout=5),
            client.get(f"{OLLAMA_URL}/api/ps",   timeout=5),
        )
        tags.raise_for_status()
        ps.raise_for_status()
    except Exception as exc:
        return [{"name": "_error", "backend": "ollama", "error": str(exc)}]

    running = {m["name"] for m in ps.json().get("models", [])}
    return [
        {
            "name":         m["name"],
            "backend":      "ollama",
            "type":         "generative",
            "size_gb":      round(m["size"] / 1e9, 2),
            "quantization": m.get("details", {}).get("quantization_level", ""),
            "running":      m["name"] in running,
        }
        for m in tags.json().get("models", [])
    ]


async def _vllm_models(client: httpx.AsyncClient, url: str, model_type: str) -> list[dict]:
    try:
        resp = await client.get(f"{url}/v1/models", timeout=5)
        resp.raise_for_status()
    except Exception as exc:
        return [{"name": "_error", "backend": "vllm", "url": url, "error": str(exc)}]

    return [
        {
            "name":         m["id"],
            "backend":      "vllm",
            "type":         model_type,
            "size_gb":      None,
            "quantization": None,
            "running":      True,
        }
        for m in resp.json().get("data", [])
    ]


@mcp.tool()
async def list_live_models() -> list:
    """
    Return all models available across every configured backend (Ollama + vLLM).

    Each entry includes:
      name         — model identifier
      backend      — "ollama" or "vllm"
      type         — "generative" or "embedding"
      size_gb      — disk size (Ollama only; null for vLLM)
      quantization — quantization level (Ollama only; null for vLLM)
      running      — true if currently loaded in GPU memory (Ollama); always true for vLLM

    If a backend is unreachable its entry is {"name": "_error", "backend": "...", "error": "..."}.
    """
    async with httpx.AsyncClient() as client:
        coros = [_ollama_models(client)]
        if VLLM_EMBED_URL:
            coros.append(_vllm_models(client, VLLM_EMBED_URL, "embedding"))
        if VLLM_GEN_URL:
            coros.append(_vllm_models(client, VLLM_GEN_URL, "generative"))

        results = await asyncio.gather(*coros)

    return [entry for backend in results for entry in backend]


# ASGI app — used by gunicorn: `gunicorn mcp_server:app -k uvicorn.workers.UvicornWorker`
app = mcp.http_app(path="/mcp")

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)
