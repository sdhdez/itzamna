"""
itzamna MCP server — exposes stack info to Claude without needing live Ollama queries.

Reads config from OS environment variables (set in docker-compose.yml environment block).
All env vars are read and validated once at startup — tools only use the sanitized config.

Tools:
  get_stack_info()         — combined summary: services, URLs, configured models
  list_configured_models() — models from PULL_MODELS env var (no network needed)
  list_services()          — static service registry with descriptions and URLs
  list_live_models()       — live query to running Ollama for actually-loaded models
"""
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

def _valid_model_list(value: str) -> list[str]:
    # Allow only alphanumeric, colon, dot, hyphen, underscore — standard Ollama model names
    models = value.split()
    for m in models:
        if not re.match(r"^[\w.:-]+$", m):
            raise ValueError(f"Model name contains unexpected characters: {m!r}")
    return models


OLLAMA_URL = _valid_url(_require("OLLAMA_URL"), "OLLAMA_URL")
WEBUI_URL  = _valid_url(_require("WEBUI_URL"),  "WEBUI_URL")

# ---------------------------------------------------------------------------
# Static descriptors
# ---------------------------------------------------------------------------

SERVICES = {
    "ollama": {
        "url": OLLAMA_URL,
        "description": (
            "Ollama LLM inference API. Serves local language models over HTTP. "
            "Custom Arch Linux + CUDA image with NVIDIA GPU support."
        ),
        "restart": "unless-stopped",
    },
    "open-webui": {
        "url": WEBUI_URL,
        "description": (
            "Open WebUI. Browser-based chat interface that connects to Ollama. "
            "Auth disabled; admin user pre-configured."
        ),
        "restart": "unless-stopped",
    },
}

# Hints are static documentation — source of truth for the model list is PULL_MODELS
_MODEL_HINTS = {
    "qwen3-coder:30b": "Best for coding, Dockerfiles, shell scripts, config files.",
    "qwen3:8b": "Best for general reasoning, explanations, and analysis.",
    "qwen3.5:4b": "Best for quick lookups and simple tasks where speed matters.",
}

# Built once at startup: model list from env, hints looked up as enrichment
MODELS = [
    {"name": m, "hint": _MODEL_HINTS.get(m, "")}
    for m in _valid_model_list(os.environ.get("PULL_MODELS", ""))
]

# ---------------------------------------------------------------------------
# MCP tools
# ---------------------------------------------------------------------------

mcp = FastMCP("itzamna")


@mcp.tool()
def get_stack_info() -> dict:
    """
    Combined summary of the itzamna stack: services with URLs and configured models.
    Use this for a quick orientation — no network call required.
    """
    return {
        "services": {name: {"url": svc["url"], "description": svc["description"]} for name, svc in SERVICES.items()},
        "configured_models": MODELS,
        "note": "Call list_live_models() to confirm what is actually loaded in the running Ollama instance.",
    }


@mcp.tool()
def list_services() -> dict:
    """
    Return all services in the itzamna stack with their URLs and descriptions.
    No network call required.
    """
    return {
        name: {"url": svc["url"], "description": svc["description"], "restart": svc["restart"]}
        for name, svc in SERVICES.items()
    }


@mcp.tool()
def list_configured_models() -> list:
    """
    Return models configured in PULL_MODELS with usage hints.
    Does not require Ollama to be running.
    """
    return MODELS


@mcp.tool()
async def list_live_models() -> list:
    """
    Query the running Ollama instance and return actually-loaded models with sizes.
    Requires Ollama to be reachable.
    """
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        resp.raise_for_status()
        data = resp.json()
    return [
        {
            "name": m["name"],
            "size_gb": round(m["size"] / 1e9, 2),
            "modified": m.get("modified_at", ""),
            "hint": _MODEL_HINTS.get(m["name"], ""),
        }
        for m in data.get("models", [])
    ]


# ASGI app — used by gunicorn: `gunicorn mcp_server:app -k uvicorn.workers.UvicornWorker`
app = mcp.http_app(path="/mcp")

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)
