"""Ephemeral LiteLLM virtual keys for remote capability evaluation.

The control process uses the master key only to create and revoke a key.
Pi receives the virtual key. There is no master-key fallback.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class CredentialUnavailable(RuntimeError):
    """Virtual-key creation or revocation could not be completed."""


@dataclass
class ScopedKey:
    key: str
    expires: str | None
    models: list[str]
    max_budget: float
    duration: str
    key_type: str


def create_virtual_key(
    *,
    master_key: str,
    model: str,
    budget_usd: float,
    duration: str = "30m",
    metadata: dict[str, Any] | None = None,
    endpoint: str = "http://127.0.0.1:4000",
) -> ScopedKey:
    if not master_key:
        raise CredentialUnavailable("LiteLLM master key is unset")
    payload = {
        "models": [model],
        "max_budget": float(budget_usd),
        "duration": duration,
        "key_type": "llm_api",
        "metadata": dict(metadata or {}),
    }
    body = _request(
        endpoint.rstrip("/") + "/key/generate",
        master_key,
        payload,
    )
    token = str(body.get("key") or body.get("token") or "")
    if not token or token == master_key:
        raise CredentialUnavailable("LiteLLM did not return a virtual key")
    return ScopedKey(
        key=token,
        expires=str(body.get("expires") or "") or None,
        models=[model],
        max_budget=float(budget_usd),
        duration=duration,
        key_type="llm_api",
    )


def revoke_virtual_key(
    *,
    master_key: str,
    key: str,
    endpoint: str = "http://127.0.0.1:4000",
) -> None:
    if not master_key or not key:
        raise CredentialUnavailable("cannot revoke without a master key and virtual key")
    _request(endpoint.rstrip("/") + "/key/delete", master_key, {"keys": [key]})


def _request(url: str, master_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    raw = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        method="POST",
        headers={
            "Authorization": f"Bearer {master_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        raise CredentialUnavailable("LiteLLM virtual key request failed") from exc
    if not isinstance(parsed, dict):
        raise CredentialUnavailable("LiteLLM virtual key response was not an object")
    return parsed
