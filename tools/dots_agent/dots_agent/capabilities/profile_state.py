"""Read capability desired state from the canonical DOTS profile JSON.

Environment variables remain test and diagnostic overrides. Production
inventory calls ``./dots profile show --json`` and does not reimplement
profile inheritance.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from dots_agent.capabilities.load import dots_root

DESIRED_STATES = {"local", "inherited"}
PACK_COMPONENTS = {"skills", "ai-skills", "frontend-skills", "archify"}
_OVERRIDE_KEYS = (
    "DOTS_CAPABILITY_COMPONENTS",
    "DOTS_CAPABILITY_SKILLS",
    "DOTS_CAPABILITY_SKILLS_EXCLUDE",
    "DOTS_CAPABILITY_MCP",
    "DOTS_CAPABILITY_MCP_EXCLUDE",
    "DOTS_CAPABILITY_MCP_EXPLICIT",
    "DOTS_CAPABILITY_PROFILE_JSON",
)


def overrides_active() -> bool:
    return any(key in os.environ for key in _OVERRIDE_KEYS)


def _split_env(name: str) -> list[str]:
    return [part.strip() for part in os.environ.get(name, "").split(",") if part.strip()]


def _selected(table: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    include: list[str] = []
    exclude: list[str] = []
    for ident, row in (table or {}).items():
        state = str((row or {}).get("state") or "")
        if state in DESIRED_STATES:
            include.append(str(ident))
        elif state == "excluded":
            exclude.append(str(ident))
    return include, exclude


def _from_override(profile: str | None) -> dict[str, Any]:
    raw_path = os.environ.get("DOTS_CAPABILITY_PROFILE_JSON", "").strip()
    if raw_path:
        payload = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        return normalize_profile_payload(payload, requested=profile)
    components = _split_env("DOTS_CAPABILITY_COMPONENTS")
    skills = _split_env("DOTS_CAPABILITY_SKILLS")
    skill_exclude = _split_env("DOTS_CAPABILITY_SKILLS_EXCLUDE")
    mcp = _split_env("DOTS_CAPABILITY_MCP")
    mcp_exclude = _split_env("DOTS_CAPABILITY_MCP_EXCLUDE")
    return {
        "profile": {"name": profile or "override", "file": "", "active": False},
        "components": components,
        "pack_ids": [item for item in components if item in PACK_COMPONENTS],
        "skill_include": skills,
        "skill_exclude": skill_exclude,
        "mcp_include": mcp,
        "mcp_exclude": mcp_exclude,
        "source": "override",
        "error": None,
    }


def normalize_profile_payload(payload: dict[str, Any], *, requested: str | None = None) -> dict[str, Any]:
    components, _comp_exclude = _selected(payload.get("components"))
    skill_include, skill_exclude = _selected(payload.get("skills"))
    mcp_include, mcp_exclude = _selected(payload.get("mcp"))
    name = str(payload.get("profile") or requested or "")
    return {
        "profile": {
            "name": name,
            "file": str(payload.get("profile_file") or ""),
            "active": bool(payload.get("active")),
        },
        "components": components,
        "pack_ids": [item for item in components if item in PACK_COMPONENTS],
        "skill_include": skill_include,
        "skill_exclude": skill_exclude,
        "mcp_include": mcp_include,
        "mcp_exclude": mcp_exclude,
        "source": "profile",
        "error": None,
    }


def _extract_json(text: str) -> dict[str, Any]:
    start = text.find("{")
    if start < 0:
        raise ValueError("profile show returned no JSON object")
    return json.loads(text[start:])


def profile_show_command(root: Path, profile: str | None = None) -> list[str]:
    cmd = [str(root / "dots"), "profile", "show"]
    if profile:
        cmd.append(profile)
    cmd.append("--json")
    return cmd


def load_profile_state(
    *,
    root: Path | None = None,
    home: Path | None = None,
    profile: str | None = None,
) -> dict[str, Any]:
    """Return effective components, skills, and MCP for one profile."""
    if overrides_active():
        return _from_override(profile)
    root = root or dots_root()
    cmd = profile_show_command(root, profile)
    env = os.environ.copy()
    env["DOTS_DIR"] = str(root)
    env["DOTS_UI_NONINTERACTIVE"] = "1"
    if home is not None:
        env["HOME"] = str(home)
    proc = subprocess.run(
        cmd,
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "profile show failed").strip()
        return {
            "profile": {"name": profile or "", "file": "", "active": False},
            "components": [],
            "pack_ids": [],
            "skill_include": [],
            "skill_exclude": [],
            "mcp_include": [],
            "mcp_exclude": [],
            "source": "profile",
            "error": detail,
        }
    try:
        payload = _extract_json(proc.stdout)
    except (json.JSONDecodeError, ValueError) as exc:
        return {
            "profile": {"name": profile or "", "file": "", "active": False},
            "components": [],
            "pack_ids": [],
            "skill_include": [],
            "skill_exclude": [],
            "mcp_include": [],
            "mcp_exclude": [],
            "source": "profile",
            "error": str(exc),
        }
    return normalize_profile_payload(payload, requested=profile)
