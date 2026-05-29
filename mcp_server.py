"""
itzamna MCP server — Ollama model inventory.

Reads OLLAMA_URL (required) from the environment, validated once at startup.

Tools:
  list_live_models() — all available Ollama models, including which are
                       currently loaded in GPU memory.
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

OLLAMA_URL = _valid_url(_require("OLLAMA_URL"), "OLLAMA_URL")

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


@mcp.tool()
async def list_live_models() -> list:
    """
    Return all models available from the Ollama backend.

    Each entry includes:
      name         — model identifier
      backend      — "ollama"
      type         — "generative"
      size_gb      — disk size
      quantization — quantization level
      running      — true if currently loaded in GPU memory

    If Ollama is unreachable the result is a single
    {"name": "_error", "backend": "ollama", "error": "..."} entry.
    """
    async with httpx.AsyncClient() as client:
        return await _ollama_models(client)


# ASGI app — used by gunicorn: `gunicorn mcp_server:app -k uvicorn.workers.UvicornWorker`
app = mcp.http_app(path="/mcp")

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)
