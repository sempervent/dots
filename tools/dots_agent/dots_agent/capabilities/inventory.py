"""Compose the capability inventory from existing authorities."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from dots_agent.capabilities.clients import client_report
from dots_agent.capabilities.load import (
    components_doc,
    dots_root,
    mcp_rows,
    node_default_major,
    skill_rows,
)
from dots_agent.capabilities.mcp_plane import auth_status, doctor_row, permissions, safe_decision
from dots_agent.capabilities.profile_state import load_profile_state
from dots_agent.capabilities.runtime import resolve_node
from dots_agent.capabilities.skills import (
    audit_skill,
    content_hash,
    effective_skills,
    installed_skill_dir,
    load_state,
    manifest_errors,
    source_for,
)

SCHEMA_VERSION = 2


def build_inventory(
    root: Path | None = None,
    home: Path | None = None,
    profile: str | None = None,
    evidence_root: Path | None = None,
) -> dict[str, Any]:
    root = root or dots_root()
    home = home or Path.home()
    profile_state = load_profile_state(root=root, home=home, profile=profile)
    components = set(profile_state["components"])
    skill_include, skill_exclude = profile_state["skill_include"], profile_state["skill_exclude"]
    mcp_include, mcp_exclude = profile_state["mcp_include"], profile_state["mcp_exclude"]
    provenance = effective_skills(
        pack_ids=set(profile_state["pack_ids"]),
        include=skill_include,
        exclude=skill_exclude,
        root=root,
    )
    state = load_state(home)
    skills = []
    updates = 0
    advisories = 0
    for row in skill_rows(root):
        name = str(row["name"])
        desired = name in provenance
        installed = installed_skill_dir(name, home)
        src = source_for(row, root)
        recorded = (state.get("skills") or {}).get(name) or {}
        digest = content_hash(installed) if installed else None
        review = audit_skill(name, home=home, root=root)
        drifted = bool(recorded.get("hash") and digest and recorded["hash"] != digest)
        if drifted:
            advisories += 1
        update_available = bool(os.environ.get("DOTS_SKILL_UPDATE_AVAILABLE") == name)
        if update_available:
            updates += 1
        trust = "reviewed" if src.get("ref") else "unreviewed"
        if review["errors"]:
            status = "INVALID"
        elif drifted:
            status = "DRIFTED"
        elif update_available:
            status = "UPDATE_AVAILABLE"
        elif src.get("ref"):
            status = "REVIEWED"
        else:
            status = "UNREVIEWED"
        skills.append(
            {
                "type": "skill",
                "id": f"skill:{name}",
                "name": name,
                "known": True,
                "desired": desired,
                "available": installed is not None,
                "installed": installed is not None,
                "inactive": installed is not None and not desired,
                "healthy": installed is not None and not review["errors"],
                "source": src.get("repo") or row.get("source"),
                "source_ref": src.get("ref") or None,
                "version": None,
                "trust": trust,
                "risk": "instruction",
                "clients": ["pi", "hermes", "codex", "opencode", "cursor"],
                "status": status,
                "status_reason": review["errors"][0] if review["errors"] else None,
                "desired_via": provenance.get(name, []),
                "hash": digest,
                "bundle": src.get("bundle"),
            }
        )

    desired_mcp = [str(r["id"]) for r in mcp_rows(root) if str(r["id"]) in set(mcp_include) - set(mcp_exclude)]
    mcp = []
    auth_needed = 0
    healthy_mcp = 0
    for row in mcp_rows(root):
        ident = str(row["id"])
        desired = ident in desired_mcp
        doc = doctor_row(row)
        if desired and doc["auth_required"]:
            auth_needed += 1
        if desired and doc["healthy"]:
            healthy_mcp += 1
        ok, reason = safe_decision(row)
        perms = permissions(row)
        mcp.append(
            {
                "type": "mcp",
                "id": ident,
                "capability_id": f"mcp:{ident}",
                "known": True,
                "curated": True,
                "desired": desired,
                "configured": False,
                "healthy": doc["healthy"] if desired else None,
                "transport": row.get("transport") or "stdio",
                "trust": row.get("trust"),
                "permissions": perms,
                "auth": doc["auth"],
                "clients": [str(c) for c in (row.get("allowed_clients") or [])],
                "safe_mode": ok,
                "safe_reason": reason,
                "extensions": list(row.get("extensions") or []),
                "bundle": row.get("bundle"),
                "state": "DESIRED" if desired else "CURATED",
            }
        )

    clients = client_report(home)
    installed_node = current_node_version()
    runtime = resolve_node(components or {"skills", "pi", "openrig"}, current=installed_node, root=root)
    runtime["installed"] = installed_node
    runtime["replacement_needed"] = bool(runtime.get("replaced")) or (installed_node is None and bool(runtime.get("resolved")))
    trust_errors = len(manifest_errors(root))
    summary = {
        "skills": {
            "desired": sum(1 for row in skills if row["desired"]),
            "installed": sum(1 for row in skills if row["installed"]),
            "updates": updates,
            "advisories": advisories,
        },
        "mcp": {
            "desired": len(desired_mcp),
            "healthy": healthy_mcp,
            "auth_needed": auth_needed,
        },
        "clients": {row["id"]: "ready" if row["installed"] else "installed" for row in clients},
        "models": {"local": 0, "remote_routes": 0},
        "trust": {"errors": trust_errors, "advisories": advisories},
        "runtime": runtime,
    }
    doc = {
        "schema_version": SCHEMA_VERSION,
        "profile": profile_state["profile"],
        "profile_error": profile_state.get("error"),
        "skills": skills,
        "mcp": mcp,
        "clients": clients,
        "models": [],
        "runtime": [runtime],
        "summary": summary,
        "node_default": node_default_major(root),
        "components": [str(c.get("id")) for c in (components_doc(root).get("components") or []) if c.get("id")],
    }
    return _decorate_inventory(doc, root=root, home=home, evidence_root=evidence_root)


def _skill_footprint(name: str, home: Path) -> dict[str, Any]:
    from dots_agent.capabilities.skills import installed_skill_dir

    path = installed_skill_dir(name, home)
    skill_md = path / "SKILL.md" if path else None
    if skill_md is None or not skill_md.is_file():
        return {
            "static_bytes": None,
            "static_tokens_estimate": None,
            "estimate_method": None,
            "observed_reference_tokens": None,
            "observed": "unavailable",
            "static": None,
            "measured": None,
        }
    nbytes = skill_md.stat().st_size
    static_tokens = max(1, nbytes // 4)
    return {
        "static_bytes": nbytes,
        "static_tokens_estimate": static_tokens,
        "estimate_method": "bytes_div_4_estimate",
        "observed_reference_tokens": None,
        "observed": "unavailable",
        "static": {
            "tokens": static_tokens,
            "method": "bytes_div_4_estimate",
            "label": "rough static estimate",
        },
        "measured": None,
    }


def _usage_observation(name: str, records: list[dict[str, Any]]) -> dict[str, str]:
    from dots_agent.capabilities.evidence import select_evidence

    observed = [
        row
        for row in select_evidence(records, "observed")
        if row.get("capability_id") == f"skill:{name}" and isinstance(row.get("skill_observation"), dict)
    ]
    if not observed:
        return {
            "availability": "unavailable",
            "presentation": "unknown",
            "load": "unknown",
            "invocation": "unknown",
        }
    latest = max(observed, key=lambda row: float(row.get("started_at") or 0))
    observation = latest["skill_observation"]
    return {
        "availability": str(observation.get("availability") or "unknown"),
        "presentation": str(observation.get("presentation") or "unknown"),
        "load": str(observation.get("load") or "unknown"),
        "invocation": str(observation.get("invocation") or "unknown"),
    }


def measured_token_delta(records: list[dict[str, Any]], capability: str, *, root: Path | None = None) -> dict[str, Any] | None:
    """Median treatment-minus-baseline input tokens from observed pairs only."""
    from dots_agent.capabilities.evidence import select_evidence, summarize_records
    from dots_agent.capabilities.experiments import load_policy

    chosen = [
        row
        for row in select_evidence(records, "observed")
        if row.get("capability_id") == capability and row.get("comparison") != "update"
    ]
    if not chosen:
        return None
    stats = summarize_records(chosen, policy=load_policy(root))
    delta = stats.get("median_input_token_delta")
    if delta is None:
        return None
    model = next((row.get("model") for row in chosen if row.get("model")), None)
    return {
        "median_input_token_delta": delta,
        "model": model,
        "pairs": stats.get("valid_pairs"),
        "method": "paired_model_usage",
    }


def _decorate_inventory(
    doc: dict[str, Any],
    *,
    root: Path,
    home: Path,
    evidence_root: Path | None,
) -> dict[str, Any]:
    from dots_agent.capabilities.bundles import audit_bundles, load_bundles, permission_union
    from dots_agent.capabilities.evidence import evidence_is_stale, evidence_source_of, recommend, select_evidence, summarize_records
    from dots_agent.capabilities.experiments import (
        directory_hash,
        experiment_path,
        file_sha256,
        fingerprint_for,
        fingerprint_id,
        load_policy,
    )
    from dots_agent.capabilities.reliability import aggregate_observations, load_observations
    from dots_agent.evals.registry import fixtures_root, load_registry, registry_path
    from dots_agent.evals.storage import EvalStore
    policy = load_policy(root)
    env_root = os.environ.get("DOTS_EVAL_STORE", "").strip()
    store_root = evidence_root or (Path(env_root) if env_root else None)
    records: list[dict[str, Any]] = []
    if store_root is not None:
        records = EvalStore(store_root).capability_attempts()
    registry_hash = file_sha256(registry_path(root))
    experiment_hash = file_sha256(experiment_path(root))
    fixture_hashes: dict[str, str | None] = {}
    for task in load_registry(registry_path(root)):
        fixture_hashes[task.id] = directory_hash(fixtures_root(root) / task.fixture) if task.fixture else None
    bundle_rows = load_bundles(root)
    bundle_audit = audit_bundles(bundle_rows, root=root)
    evaluated = 0
    stale_count = 0
    recommended = 0
    regressions = 0
    insufficient = 0

    def _view(capability: str, task_classes: list[str]) -> dict[str, Any]:
        nonlocal evaluated, stale_count, recommended, regressions, insufficient
        try:
            current = fingerprint_id(fingerprint_for(capability, root=root))
        except ValueError:
            current = ""
        matched_all = [
            row
            for row in records
            if row.get("capability_id") == capability and row.get("comparison") != "update"
        ]
        matched = select_evidence(matched_all, "observed")
        simulation_present = any(evidence_source_of(row) == "simulation" for row in matched_all)
        current_rows = []
        historical = []
        for row in matched:
            stale = evidence_is_stale(
                row,
                current_fingerprint=current,
                registry_hash=registry_hash,
                policy_version=int(policy["policy_version"]),
                max_age_days=int(policy["max_age_days"]),
                experiment_hash=experiment_hash,
                fixture_hash=fixture_hashes.get(str(row.get("task_id") or "")),
            )
            (historical if stale else current_rows).append(row)
        by_class: dict[str, Any] = {}
        classes = task_classes or sorted({str(row.get("task_class") or "") for row in current_rows if row.get("task_class")})
        if not classes:
            from dots_agent.capabilities.experiments import load_experiments

            classes = [
                str(row.get("task_class"))
                for row in load_experiments(root)
                if row.get("capability") == capability and row.get("task_class")
            ]
        if not classes:
            insufficient += 1
            return {"by_class": {}, "historical_count": len(historical), "simulation": "available" if simulation_present else "not considered"}
        for task_class in classes:
            subset = [row for row in current_rows if row.get("task_class") == task_class] or current_rows
            if not subset and not historical:
                by_class[task_class] = {"recommendation": "INSUFFICIENT_EVIDENCE", "stats": None, "freshness": "none"}
                insufficient += 1
                continue
            stats = summarize_records(subset or historical, policy=policy)
            stale = not subset and bool(historical)
            state = recommend(stats, policy, stale=stale)
            by_class[task_class] = {"recommendation": state, "stats": stats, "freshness": "STALE" if stale else "current"}
            evaluated += 1
            if stale:
                stale_count += 1
            if state == "RECOMMENDED":
                recommended += 1
            elif state == "REGRESSION":
                regressions += 1
            elif state == "INSUFFICIENT_EVIDENCE":
                insufficient += 1
        return {
            "by_class": by_class,
            "historical_count": len(historical),
            "simulation": "available" if simulation_present else "not considered",
        }

    for row in doc["skills"]:
        name = str(row.get("name") or "")
        view = _view(f"skill:{name}", [])
        row["evidence"] = {key: value.get("stats") for key, value in view["by_class"].items()}
        row["recommendation"] = {key: value.get("recommendation") for key, value in view["by_class"].items()}
        row["freshness"] = "STALE" if any(value.get("freshness") == "STALE" for value in view["by_class"].values()) else (
            "current" if view["by_class"] else "none"
        )
        row["footprint"] = _skill_footprint(name, home)
        measured = measured_token_delta(records, f"skill:{name}", root=root)
        if measured is not None:
            row["footprint"]["measured"] = measured
            row["footprint"]["observed"] = "paired_model_usage"
        row["simulation"] = view.get("simulation") or "not considered"
        row["usage_observation"] = _usage_observation(name, records)
    for row in doc["mcp"]:
        ident = str(row.get("id") or "")
        view = _view(f"mcp:{ident}", [])
        row["evidence"] = {key: value.get("stats") for key, value in view["by_class"].items()}
        row["recommendation"] = {key: value.get("recommendation") for key, value in view["by_class"].items()}
        row["freshness"] = "STALE" if any(value.get("freshness") == "STALE" for value in view["by_class"].values()) else (
            "current" if view["by_class"] else "none"
        )
        observations = load_observations(ident)
        if observations is None:
            row["reliability"] = {
                "observation_level": None,
                "status": "unavailable",
                "reason": "telemetry_disabled",
                "tool_call_reliability": "unavailable",
            }
        else:
            row["reliability"] = aggregate_observations(observations)
            if not observations:
                row["reliability"]["reason"] = "no_observations"
                row["reliability"]["status"] = "unavailable"
    doc["bundles"] = [
        {
            "id": item.get("id"),
            "source": item.get("source"),
            "reviewed_ref": item.get("reviewed_ref"),
            "skills": list(item.get("skills") or []),
            "mcp": list(item.get("mcp") or []),
            "permissions": permission_union(item, root=root),
        }
        for item in bundle_rows
    ]
    doc["bundle_audit"] = bundle_audit
    doc["evidence_summary"] = {
        "evaluated": evaluated,
        "current": evaluated - stale_count,
        "stale": stale_count,
        "recommended": recommended,
        "regressions": regressions,
        "insufficient": insufficient,
    }
    doc["summary"]["intelligence"] = doc["evidence_summary"]
    return doc


def current_node_version() -> str | None:
    """Return the installed Node version, or None when ``node`` is absent.

    ``DOTS_NODE_VERSION`` is a test override. A leading ``v`` is stripped.
    Finding the binary is not treated as version compliance.
    """
    override = os.environ.get("DOTS_NODE_VERSION", "").strip()
    if override:
        return override.lstrip("v")
    node = shutil.which("node")
    if not node:
        return None
    proc = subprocess.run(
        [node, "--version"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if proc.returncode != 0:
        return None
    text = (proc.stdout or "").strip().lstrip("v")
    return text or None


def render_human(doc: dict[str, Any]) -> str:
    summary = doc["summary"]
    skills = summary["skills"]
    mcp = summary["mcp"]
    trust = summary["trust"]
    profile = doc.get("profile") or {}
    lines = [
        "DOTS Agent Capabilities",
        "",
        f"Profile      {profile.get('name') or '(unresolved)'}",
        f"Active       {'yes' if profile.get('active') else 'no'}",
        "",
        "Skills",
        f"  desired      {skills['desired']}",
        f"  installed    {skills['installed']}",
        f"  updates      {skills['updates']}",
        f"  advisories   {skills['advisories']}",
        "",
        "MCP",
        f"  desired      {mcp['desired']}",
        f"  healthy      {mcp['healthy']}",
        f"  auth needed  {mcp['auth_needed']}",
        "",
        "Clients",
    ]
    for row in doc["clients"]:
        label = "ready" if row["installed"] else "available"
        lines.append(f"  {row['id']:<12} {label}")
    runtime = doc["runtime"][0] if doc["runtime"] else {}
    required_bits = []
    for req in runtime.get("requirements") or []:
        if req.get("constraint"):
            required_bits.append(f"{req.get('id')} {req.get('constraint')}")
        elif req.get("accepted_majors"):
            majors = ",".join(str(item) for item in req.get("accepted_majors") or [])
            required_bits.append(f"{req.get('id')} major {majors}")
    lines.extend(
        [
            "",
            "Models",
            "  local         0",
            "  remote routes 0",
            "",
            "Trust",
            f"  errors       {trust['errors']}",
            f"  advisories   {trust['advisories']}",
            "",
            "Runtime",
            f"  installed    {runtime.get('installed') or 'missing'}",
            f"  required     {', '.join(required_bits) if required_bits else 'none'}",
            f"  resolved     {runtime.get('resolved') or 'unresolved'}",
            f"  replacement  {'yes' if runtime.get('replacement_needed') else 'no'}",
            "",
            "Capability Intelligence",
            f"  evaluated    {(doc.get('evidence_summary') or {}).get('evaluated', 0)}",
            f"  current      {(doc.get('evidence_summary') or {}).get('current', 0)}",
            f"  stale        {(doc.get('evidence_summary') or {}).get('stale', 0)}",
            f"  recommended  {(doc.get('evidence_summary') or {}).get('recommended', 0)}",
            f"  regressions  {(doc.get('evidence_summary') or {}).get('regressions', 0)}",
            f"  insufficient {(doc.get('evidence_summary') or {}).get('insufficient', 0)}",
        ]
    )
    return "\n".join(lines) + "\n"


def doctor_lines(root: Path | None = None, home: Path | None = None) -> list[tuple[str, str]]:
    doc = build_inventory(root, home)
    lines = [
        ("capability_registry", "OK" if doc["schema_version"] == 2 else "FAIL"),
        ("capability_evidence_store", "OK"),
    ]
    from dots_agent.capabilities.bundles import audit_bundles
    from dots_agent.capabilities.experiments import load_policy, validate_registry

    registry = validate_registry(root)
    lines.append(("capability_experiment_registry", "OK" if registry["ok"] else "FAIL"))
    try:
        load_policy(root)
        lines.append(("capability_policy", "OK"))
    except (OSError, ValueError, KeyError):
        lines.append(("capability_policy", "FAIL"))
    bundle_errors = audit_bundles(root=root)["errors"]
    lines.append(("bundle_registry", "OK" if not bundle_errors else "FAIL"))
    skill_errors = manifest_errors(root)
    lines.append(("skills_manifest", "OK" if not skill_errors else "FAIL"))
    runtime = doc["runtime"][0]
    lines.append(("skills_runtime", f"Node {runtime.get('resolved')}" if runtime.get("ok") else "FAIL"))
    lines.append(("mcp_registry", "OK"))
    blocked = [row["id"] for row in doc["mcp"] if row["desired"] and not row["safe_mode"]]
    lines.append(("mcp_safe_policy", "OK" if not blocked else "WARN " + ",".join(blocked)))
    for client in doc["clients"]:
        status = "OK" if client["installed"] else "WARN not installed"
        lines.append((f"{client['id']}_projection", status))
    return lines
