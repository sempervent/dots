"""Local inference provider detection (llama.cpp / Ollama)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import AgentConfig


@dataclass
class LocalProvider:
    name: str  # llamacpp | ollama | none
    base_url: str
    model: str
    healthy: bool
    detail: str = ""


def _get_json(url: str, timeout: float = 2.0) -> Any | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def probe_llamacpp(base: str) -> LocalProvider:
    root = base.rstrip("/")
    if root.endswith("/v1"):
        models_url = root + "/models"
    else:
        models_url = root + "/v1/models"
    data = _get_json(models_url)
    if not data:
        return LocalProvider("llamacpp", base, "", False, "unreachable")
    models = data.get("data") or []
    mid = ""
    if models and isinstance(models[0], dict):
        mid = str(models[0].get("id") or "")
    return LocalProvider("llamacpp", base, mid, True, f"{len(models)} model(s)")


def probe_ollama(base: str) -> LocalProvider:
    root = base.rstrip("/")
    data = _get_json(root + "/api/tags")
    if not data:
        return LocalProvider("ollama", base, "", False, "unreachable")
    models = data.get("models") or []
    mid = ""
    if models and isinstance(models[0], dict):
        mid = str(models[0].get("name") or models[0].get("model") or "")
    return LocalProvider("ollama", base, mid, True, f"{len(models)} model(s)")


def list_local_models(local: LocalProvider) -> list[dict[str, Any]]:
    """Models the healthy local provider currently exposes. No second registry."""
    if not local.healthy:
        return []
    if local.name == "ollama":
        data = _get_json(local.base_url.rstrip("/") + "/api/tags") or {}
        rows = []
        for item in data.get("models") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "")
            if name:
                rows.append({"provider": "ollama", "id": name, "tool_use": None, "structured_output": None})
        return rows
    if local.name == "llamacpp":
        root = local.base_url.rstrip("/")
        url = root + "/models" if root.endswith("/v1") else root + "/v1/models"
        data = _get_json(url) or {}
        rows = []
        for item in data.get("data") or []:
            if isinstance(item, dict) and item.get("id"):
                rows.append(
                    {
                        "provider": "llamacpp",
                        "id": str(item["id"]),
                        "tool_use": None,
                        "structured_output": None,
                    }
                )
        return rows
    return []


def ollama_model_details(base: str, model: str) -> dict[str, Any]:
    """Optional Ollama /api/show details. Missing fields stay unknown."""
    root = base.rstrip("/")
    raw = json.dumps({"name": model}).encode("utf-8")
    req = urllib.request.Request(
        root + "/api/show",
        data=raw,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def bind_local_model(
    local: LocalProvider,
    requested: str,
    *,
    require_tools: bool = False,
    require_structured: bool = False,
    min_context: int = 0,
) -> dict[str, Any]:
    """Select an explicit local model or explain why it cannot run the experiment."""
    name = requested.strip()
    if name.startswith("ollama/"):
        name = name.split("/", 1)[1]
    if name.startswith("llamacpp/"):
        name = name.split("/", 1)[1]
    if not local.healthy:
        return {"ok": False, "status": "MODEL_INELIGIBLE", "reason": "provider unreachable", "model": name}
    known = list_local_models(local)
    match = next((row for row in known if row["id"] == name), None)
    if match is None:
        return {"ok": False, "status": "MODEL_INELIGIBLE", "reason": f"model not served by {local.name}", "model": name}
    tool_use = None
    structured = None
    context = None
    if local.name == "ollama":
        details = ollama_model_details(local.base_url, name)
        caps = {str(item).lower() for item in (details.get("capabilities") or [])}
        if caps:
            tool_use = "tools" in caps
            structured = "structured_output" in caps or "json" in caps
        info = details.get("model_info") or details.get("details") or {}
        if isinstance(info, dict):
            for key, value in info.items():
                if value and str(key).endswith("context_length"):
                    context = int(value)
    if require_tools and tool_use is False:
        return {"ok": False, "status": "MODEL_INELIGIBLE", "reason": "model does not support tool use", "model": name}
    if require_structured and structured is False:
        return {"ok": False, "status": "MODEL_INELIGIBLE", "reason": "model does not support structured output", "model": name}
    if context is not None and min_context and context < min_context:
        return {"ok": False, "status": "MODEL_INELIGIBLE", "reason": "context window is too small", "model": name}
    bound = LocalProvider(local.name, local.base_url, name, True, local.detail)
    return {
        "ok": True,
        "provider": bound,
        "tool_use": tool_use,
        "structured_output": structured,
        "context": context,
    }


def detect_local(cfg: AgentConfig) -> LocalProvider:
    pref = (cfg.local_provider or "auto").lower()
    model_cfg = cfg.local_model
    llama_url = str(cfg.raw.get("local", {}).get("llamacpp_base_url", "http://127.0.0.1:8080/v1"))
    ollama_url = str(cfg.raw.get("local", {}).get("ollama_base_url", "http://127.0.0.1:11434"))

    if pref == "llamacpp":
        p = probe_llamacpp(llama_url)
        if model_cfg and model_cfg != "auto":
            p.model = model_cfg
        return p
    if pref == "ollama":
        p = probe_ollama(ollama_url)
        if model_cfg and model_cfg != "auto":
            p.model = model_cfg
        return p

    # auto: prefer llama.cpp if healthy, else ollama
    llama = probe_llamacpp(llama_url)
    if llama.healthy:
        if model_cfg and model_cfg != "auto":
            llama.model = model_cfg
        llama.detail = "auto→llamacpp; " + llama.detail
        return llama
    ollama = probe_ollama(ollama_url)
    if ollama.healthy:
        if model_cfg and model_cfg != "auto":
            ollama.model = model_cfg
        ollama.detail = "auto→ollama; " + ollama.detail
        return ollama
    return LocalProvider("none", "", "", False, "no local provider reachable")
