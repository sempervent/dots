"""Curated capability bundles. Composition only; no install from a URL."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from dots_agent.capabilities.load import dots_root, known_mcp_ids, known_skill_ids, mcp_rows
from dots_agent.capabilities.mcp_plane import permissions


def bundles_path(root: Path | None = None) -> Path:
    return (root or dots_root()) / "configs" / "agents" / "bundles.toml"


def load_bundles(root: Path | None = None) -> list[dict[str, Any]]:
    path = bundles_path(root)
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    rows = data.get("bundles") or []
    return [row for row in rows if isinstance(row, dict)]


def audit_bundles(rows: list[dict[str, Any]] | None = None, *, root: Path | None = None) -> dict[str, list[str]]:
    root = root or dots_root()
    rows = load_bundles(root) if rows is None else rows
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    skills = known_skill_ids(root)
    servers = known_mcp_ids(root)
    for row in rows:
        ident = str(row.get("id") or "")
        if not ident:
            errors.append("bundle id is required")
            continue
        if ident in seen:
            errors.append(f"duplicate bundle: {ident}")
        seen.add(ident)
        if row.get("bundles"):
            errors.append(f"{ident}: bundles cannot contain bundles")
        if not str(row.get("reviewed_ref") or "").strip():
            errors.append(f"{ident}: missing reviewed ref")
        if not str(row.get("source") or "").strip():
            errors.append(f"{ident}: unreviewed source")
        constituents: list[str] = []
        for skill in row.get("skills") or []:
            text = str(skill)
            constituents.append(text)
            name = text.split(":", 1)[1] if text.startswith("skill:") else text
            if text.startswith("bundle:"):
                errors.append(f"{ident}: nested bundle {text}")
            elif name not in skills:
                errors.append(f"{ident}: unknown skill {name}")
        for server in row.get("mcp") or []:
            text = str(server)
            constituents.append(text)
            name = text.split(":", 1)[1] if text.startswith("mcp:") else text
            if name not in servers:
                errors.append(f"{ident}: unknown mcp {name}")
        if len(constituents) != len(set(constituents)):
            errors.append(f"{ident}: duplicate constituent")
    return {"errors": errors, "warnings": warnings}


def permission_union(row: dict[str, Any], *, root: Path | None = None) -> dict[str, bool]:
    root = root or dots_root()
    rows = {str(item.get("id")): item for item in mcp_rows(root)}
    union = {
        "network": False,
        "filesystem_read": False,
        "filesystem_write": False,
        "shell": False,
        "remote_write": False,
        "billable": False,
        "credentials": False,
    }
    for server in row.get("mcp") or []:
        name = str(server).split(":", 1)[-1]
        perms = permissions(rows.get(name) or {})
        for key, value in perms.items():
            union[key] = bool(union.get(key) or value)
    return union


def plan_bundle(bundle_id: str, *, desired_skills: set[str], desired_mcp: set[str], root: Path | None = None) -> dict[str, Any]:
    root = root or dots_root()
    row = next((item for item in load_bundles(root) if item.get("id") == bundle_id), None)
    if row is None:
        return {"ok": False, "error": f"unknown bundle: {bundle_id}", "applied": False}
    add_skills = []
    have_skills = []
    for skill in row.get("skills") or []:
        name = str(skill).split(":", 1)[-1]
        (have_skills if name in desired_skills else add_skills).append(f"skill:{name}")
    add_mcp = []
    have_mcp = []
    for server in row.get("mcp") or []:
        name = str(server).split(":", 1)[-1]
        (have_mcp if name in desired_mcp else add_mcp).append(f"mcp:{name}")
    return {
        "ok": True,
        "id": bundle_id,
        "applied": False,
        "would_add": add_skills + add_mcp,
        "already_desired": have_skills + have_mcp,
        "permissions": permission_union(row, root=root),
        "source": row.get("source"),
        "reviewed_ref": row.get("reviewed_ref"),
    }
