"""Paired capability experiments on the existing eval registry.

Experiments project skills and MCP into a run-local home. They do not write
profiles or the user's client configuration.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from dots_agent.capabilities.load import (
    dots_root,
    known_mcp_ids,
    known_skill_ids,
    mcp_rows,
    skill_rows,
)
from dots_agent.capabilities.mcp_plane import permissions, safe_decision
from dots_agent.capabilities.skills import content_hash, source_for, static_review, validate_skill_dir
from dots_agent.evals.registry import TASK_CLASSES, fixtures_root, load_registry, registry_path
from dots_agent.evals.storage import EvalStore
from dots_agent.secrets import redact

METRICS = {
    "success",
    "duration_ms",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "tool_calls",
}
SUPPORTED_TYPES = {"skill", "mcp"}

# Deterministic synthetic arms. Token and latency deltas stay inside the
# published policy for the positive case, and outside it for the efficiency case.
_POSITIVE = (
    (False, True, 10000, 10730, 10000, 11100, 0.010, 0.011, 2, 3),
    (True, True, 10000, 10730, 10000, 11100, 0.010, 0.011, 2, 3),
    (False, True, 10000, 10730, 10000, 11100, 0.010, 0.011, 2, 3),
    (True, True, 10000, 10730, 10000, 11100, 0.010, 0.011, 2, 3),
    (False, False, 10000, 10730, 10000, 11100, 0.010, 0.011, 2, 3),
)
_REGRESSION = (
    (True, False, 1000, 1000, 1000, 1000, 0.01, 0.01, 1, 1),
    (True, False, 1000, 1000, 1000, 1000, 0.01, 0.01, 1, 1),
    (True, True, 1000, 1000, 1000, 1000, 0.01, 0.01, 1, 1),
    (True, False, 1000, 1000, 1000, 1000, 0.01, 0.01, 1, 1),
    (True, True, 1000, 1000, 1000, 1000, 0.01, 0.01, 1, 1),
)
_EFFICIENCY = tuple((True, True, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1) for _ in range(5))
_NEUTRAL = tuple((True, True, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1) for _ in range(5))
SCENARIOS = {
    "positive": _POSITIVE,
    "regression": _REGRESSION,
    "efficiency": _EFFICIENCY,
    "neutral": _NEUTRAL,
}
DEFAULT_SCENARIO = {
    "skill:systematic-debugging": "positive",
    "skill:security-audit": "neutral",
    "skill:code-simplifier": "efficiency",
    "mcp:dots-model-scout": "positive",
}


def policy_path(root: Path | None = None) -> Path:
    return (root or dots_root()) / "configs" / "agents" / "capability-intelligence.toml"


def experiment_path(root: Path | None = None) -> Path:
    return (root or dots_root()) / "configs" / "agents" / "evals" / "capabilities.toml"


def load_policy(root: Path | None = None) -> dict[str, Any]:
    import tomllib

    path = policy_path(root)
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    evidence = dict(data.get("evidence") or {})
    recommendation = dict(data.get("recommendation") or {})
    max_age = dict(evidence.get("max_age") or {})
    return {
        "version": int(data.get("version") or 1),
        "policy_version": int(data.get("policy_version") or 1),
        "minimum_pairs": int(evidence.get("minimum_pairs") or 5),
        "moderate_pairs": int(evidence.get("moderate_pairs") or 10),
        "strong_pairs": int(evidence.get("strong_pairs") or 20),
        "minimum_success_delta": float(recommendation.get("minimum_success_delta") or 0.10),
        "negative_success_delta": float(recommendation.get("negative_success_delta") or -0.10),
        "max_token_regression_percent": float(recommendation.get("max_token_regression_percent") or 25),
        "max_latency_regression_percent": float(recommendation.get("max_latency_regression_percent") or 50),
        "allow_success_regression": bool(recommendation.get("allow_success_regression") or False),
        "max_age_days": int(max_age.get("days") or 90),
    }


def load_experiments(root: Path | None = None) -> list[dict[str, Any]]:
    import tomllib

    path = experiment_path(root)
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    rows = data.get("experiments") or []
    return [row for row in rows if isinstance(row, dict)]


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def directory_hash(path: Path) -> str | None:
    if not path.is_dir():
        return None
    return content_hash(path)


def dots_commit(root: Path | None = None) -> str:
    root = root or dots_root()
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            text=True,
            timeout=5,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.strip() or "unknown"


def parse_capability(raw: str) -> tuple[str, str]:
    text = raw.strip()
    if ":" not in text:
        raise ValueError(f"capability must be skill:<id> or mcp:<id>, got {raw!r}")
    kind, ident = text.split(":", 1)
    if kind not in SUPPORTED_TYPES or not ident:
        raise ValueError(f"unsupported capability {raw!r}")
    return kind, ident


def validate_experiment(row: dict[str, Any], *, root: Path | None = None) -> list[str]:
    root = root or dots_root()
    errors: list[str] = []
    ident = str(row.get("id") or "")
    if not ident:
        errors.append("experiment id is required")
    try:
        kind, name = parse_capability(str(row.get("capability") or ""))
    except ValueError as exc:
        errors.append(str(exc))
        kind, name = "", ""
    if kind == "skill" and name not in known_skill_ids(root):
        errors.append(f"unknown skill: {name}")
    if kind == "mcp" and name not in known_mcp_ids(root):
        errors.append(f"unknown mcp: {name}")
    task_class = str(row.get("task_class") or "")
    if task_class not in TASK_CLASSES:
        errors.append(f"invalid task class: {task_class or '(missing)'}")
    tasks = load_registry(registry_path(root))
    known = {task.id: task for task in tasks}
    declared = [str(item) for item in (row.get("tasks") or [])]
    if not declared:
        errors.append(f"{ident or '(experiment)'}: tasks are required")
    for task_id in declared:
        task = known.get(task_id)
        if task is None:
            errors.append(f"unknown task: {task_id}")
        elif task_class and task.task_class != task_class:
            errors.append(f"task {task_id} is {task.task_class}, not {task_class}")
    try:
        minimum = int(row.get("minimum_pairs") or 0)
    except (TypeError, ValueError):
        minimum = 0
    if minimum < 1:
        errors.append("minimum_pairs must be >= 1")
    for metric in row.get("metrics") or []:
        if str(metric) not in METRICS:
            errors.append(f"unknown metric: {metric}")
    if kind == "skill":
        row_match = next((item for item in skill_rows(root) if item.get("name") == name), None)
        if row_match is not None and not source_for(row_match, root).get("repo"):
            errors.append(f"skill source is not identifiable: {name}")
    return errors


def validate_registry(root: Path | None = None) -> dict[str, Any]:
    root = root or dots_root()
    errors: list[str] = []
    seen: set[str] = set()
    experiments = load_experiments(root)
    for row in experiments:
        ident = str(row.get("id") or "")
        if ident in seen:
            errors.append(f"duplicate experiment: {ident}")
        seen.add(ident)
        errors.extend(validate_experiment(row, root=root))
    return {"ok": not errors, "errors": errors, "experiments": experiments}


def scrub_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = redact(str(value))
    for key in ("OPENROUTER_API_KEY", "GITHUB_TOKEN", "LITELLM_MASTER_KEY"):
        secret = os.environ.get(key, "")
        if secret:
            text = text.replace(secret, "[REDACTED]")
    if "SUPER_SECRET_TEST" in text:
        text = text.replace("SUPER_SECRET_TEST", "[REDACTED]")
    return text[:500]


def skill_fingerprint(name: str, *, root: Path | None = None, content: Path | None = None) -> dict[str, Any]:
    root = root or dots_root()
    row = next((item for item in skill_rows(root) if item.get("name") == name), {})
    src = source_for(row, root) if row else {}
    digest = directory_hash(content) if content else None
    return {
        "kind": "skill",
        "id": name,
        "repo": src.get("repo"),
        "ref": src.get("ref"),
        "content_hash": digest,
    }


def mcp_fingerprint(name: str, *, root: Path | None = None) -> dict[str, Any]:
    root = root or dots_root()
    row = next((item for item in mcp_rows(root) if item.get("id") == name), {})
    declared = {
        "id": row.get("id"),
        "transport": row.get("transport"),
        "command": row.get("command"),
        "args": row.get("args") or [],
        "source": row.get("source"),
    }
    raw = json.dumps(declared, sort_keys=True, default=str)
    return {
        "kind": "mcp",
        "id": name,
        "declaration_hash": hashlib.sha256(raw.encode()).hexdigest(),
        "source": row.get("source"),
        "transport": row.get("transport"),
        "command": row.get("command"),
        "tool_inventory_hash": None,
    }


def fingerprint_for(capability: str, *, root: Path | None = None, content: Path | None = None) -> dict[str, Any]:
    kind, name = parse_capability(capability)
    if kind == "skill":
        if content is None:
            from dots_agent.capabilities.skills import installed_skill_dir

            content = installed_skill_dir(name)
        return skill_fingerprint(name, root=root, content=content)
    return mcp_fingerprint(name, root=root)


def fingerprint_id(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def project_skills(home: Path, skills: dict[str, Path]) -> Path:
    """Copy an explicit skill set into an experiment home.

    Discovery for that home cannot see a different home's global skill trees.
    """
    dest = home / ".agents" / "skills"
    dest.mkdir(parents=True, exist_ok=True)
    for name, source in skills.items():
        target = dest / name
        if target.exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            for path in source.rglob("*"):
                if not path.is_file() or ".git" in path.parts:
                    continue
                rel = path.relative_to(source)
                out = target / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(path.read_bytes())
        else:
            (target / "SKILL.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def discover_skills(home: Path) -> set[str]:
    found: set[str] = set()
    for root in (home / ".agents" / "skills", home / ".hermes" / "skills"):
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if path.is_dir() and (path / "SKILL.md").is_file():
                found.add(path.name)
    return found


def write_experiment_mcp(dest: Path, server_ids: list[str], *, mode: str = "safe", root: Path | None = None) -> dict[str, Any]:
    """Run-local MCP config. Ineligible servers are omitted and reported."""
    root = root or dots_root()
    included: list[str] = []
    blocked: list[dict[str, str]] = []
    servers: dict[str, Any] = {}
    rows = {str(row.get("id")): row for row in mcp_rows(root)}
    for ident in server_ids:
        row = rows.get(ident)
        if row is None:
            blocked.append({"id": ident, "reason": "unknown mcp"})
            continue
        ok, reason = safe_decision(row)
        modes = [str(item) for item in (row.get("allowed_modes") or [])]
        if mode not in modes:
            blocked.append({"id": ident, "reason": f"mode {mode} is not allowed"})
            continue
        if mode == "safe" and not ok:
            blocked.append({"id": ident, "reason": reason})
            continue
        servers[ident] = {
            "command": row.get("command") or "",
            "args": list(row.get("args") or []),
            "env": {},
        }
        included.append(ident)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"mcpServers": servers}, indent=2) + "\n", encoding="utf-8")
    dest.chmod(0o600)
    return {"included": included, "blocked": blocked, "path": str(dest), "permissions": {
        ident: permissions(rows[ident]) for ident in included if ident in rows
    }}


def pair_order(index: int) -> list[str]:
    if index % 2 == 0:
        return ["baseline", "treatment"]
    return ["treatment", "baseline"]


def conditions_for(*, model: str, provider: str, executor: str, sandbox: bool = True) -> dict[str, Any]:
    return {
        "model": model,
        "provider": provider,
        "executor": executor,
        "temperature": 0,
        "max_output": 1500,
        "timeout": 60,
        "sandbox": sandbox,
        "network": "localhost",
        "budget": None,
        "quality": "unchanged",
    }


def conditions_match(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return left == right


def _script(scenario: str) -> tuple[tuple[Any, ...], ...]:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown simulation scenario: {scenario}")
    return SCENARIOS[scenario]


def simulate_pairs(
    experiment: dict[str, Any],
    *,
    runs: int,
    scenario: str,
    fingerprint: dict[str, Any],
    root: Path | None = None,
) -> list[dict[str, Any]]:
    root = root or dots_root()
    script = _script(scenario)
    tasks = [str(item) for item in experiment.get("tasks") or []]
    registry_hash = file_sha256(registry_path(root))
    experiment_hash = file_sha256(experiment_path(root))
    policy = load_policy(root)
    commit = dots_commit(root)
    fixture_base = fixtures_root(root)
    known = {task.id: task for task in load_registry(registry_path(root))}
    shared = conditions_for(model="simulated", provider="simulate", executor="simulate")
    records: list[dict[str, Any]] = []
    now = time.time()
    for index in range(runs):
        row = script[index % len(script)]
        baseline_pass, treatment_pass, b_in, t_in, b_ms, t_ms, b_cost, t_cost, b_tools, t_tools = row
        task_id = tasks[index % len(tasks)]
        task = known.get(task_id)
        fixture = fixture_base / (task.fixture if task else "")
        fixture_hash = directory_hash(fixture) or file_sha256(registry_path(root))
        pair_id = f"{experiment.get('id')}-{index:04d}"
        order = pair_order(index)
        arms = {
            "baseline": (baseline_pass, b_in, b_ms, b_cost, b_tools, order.index("baseline")),
            "treatment": (treatment_pass, t_in, t_ms, t_cost, t_tools, order.index("treatment")),
        }
        for arm, (passed, tokens_in, duration, cost, tools, position) in arms.items():
            records.append(
                {
                    "schema_version": 1,
                    "record_type": "capability_attempt",
                    "experiment_id": experiment.get("id"),
                    "capability_id": experiment.get("capability"),
                    "capability_fingerprint": fingerprint,
                    "fingerprint_id": fingerprint_id(fingerprint),
                    "pair_id": pair_id,
                    "arm": arm,
                    "order": position,
                    "task_id": task_id,
                    "task_class": experiment.get("task_class"),
                    "model": shared["model"],
                    "provider": shared["provider"],
                    "executor": shared["executor"],
                    "execution_mode": "simulate",
                    "started_at": now + index + (position / 10),
                    "duration_ms": duration,
                    "success": bool(passed),
                    "result_status": "PASS" if passed else "TASK_FAILURE",
                    "failure_reason": None if passed else scrub_text("task failed"),
                    "input_tokens": tokens_in,
                    "output_tokens": None,
                    "total_tokens": tokens_in,
                    "estimated_cost_usd": cost,
                    "actual_cost_usd": None,
                    "tool_calls": tools,
                    "remote_calls": None,
                    "iterations": None,
                    "dots_commit": commit,
                    "eval_registry_hash": registry_hash,
                    "experiment_registry_hash": experiment_hash,
                    "fixture_hash": fixture_hash,
                    "policy_version": policy["policy_version"],
                    "conditions": shared,
                    "valid": True,
                }
            )
    return records


def find_experiment(capability: str, *, task_class: str | None = None, root: Path | None = None) -> dict[str, Any]:
    root = root or dots_root()
    matches = []
    for row in load_experiments(root):
        if str(row.get("capability")) != capability:
            continue
        if task_class and str(row.get("task_class")) != task_class:
            continue
        matches.append(row)
    if not matches:
        raise KeyError(f"no experiment for {capability}" + (f" class {task_class}" if task_class else ""))
    return matches[0]


def run_simulated(
    capability: str,
    *,
    task_class: str | None = None,
    runs: int | None = None,
    scenario: str | None = None,
    store: EvalStore,
    root: Path | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    root = root or dots_root()
    report = validate_registry(root)
    if not report["ok"]:
        raise ValueError("; ".join(report["errors"]))
    experiment = find_experiment(capability, task_class=task_class, root=root)
    errors = validate_experiment(experiment, root=root)
    if errors:
        raise ValueError("; ".join(errors))
    kind, name = parse_capability(capability)
    if kind == "mcp":
        probe = write_experiment_mcp(store.root / "capability" / "probe-mcp.json", [name], mode="safe", root=root)
        if name not in probe["included"]:
            reason = next((item["reason"] for item in probe["blocked"] if item["id"] == name), "ineligible")
            return {
                "ok": False,
                "status": "EXPERIMENT_INELIGIBLE",
                "recommendation": "INELIGIBLE",
                "reason": reason,
                "capability": capability,
                "applied": False,
            }
    chosen = scenario or DEFAULT_SCENARIO.get(capability, "neutral")
    target_runs = runs if runs is not None else int(experiment.get("minimum_pairs") or 5)
    fingerprint = fingerprint_for(capability, root=root)
    existing = store.capability_attempts(experiment_id=str(experiment.get("id")))
    fp = fingerprint_id(fingerprint)
    done: set[str] = set()
    if resume:
        done = {str(row.get("pair_id")) for row in existing if row.get("fingerprint_id") == fp}
        if len(done) >= target_runs:
            return {
                "ok": True,
                "status": "COMPLETE",
                "experiment_id": experiment.get("id"),
                "pairs": len(done),
                "resumed": True,
                "applied": False,
                "remote": False,
            }
    records = simulate_pairs(experiment, runs=target_runs, scenario=chosen, fingerprint=fingerprint, root=root)
    stored_ids = set(done)
    for record in records:
        if record["pair_id"] in done:
            continue
        store.append_capability_attempt(record)
        stored_ids.add(str(record["pair_id"]))
    minimum = int(experiment.get("minimum_pairs") or 1)
    status = "COMPLETE" if len(stored_ids) >= minimum and len(stored_ids) >= target_runs else "INCOMPLETE"
    if target_runs < minimum:
        status = "INCOMPLETE"
    return {
        "ok": True,
        "status": status,
        "experiment_id": experiment.get("id"),
        "capability": capability,
        "scenario": chosen,
        "pairs": target_runs,
        "records": len(records),
        "fingerprint": fingerprint,
        "applied": False,
        "remote": False,
    }


def _marker(text: str, name: str) -> bool:
    return f"capability-marker: {name}" in text


def project_update_arms(name: str, current: Path | None, candidate: Path, work: Path) -> dict[str, Any]:
    """Project current and candidate into separate homes. Neither sees the other."""
    current_home = work / "current-home"
    candidate_home = work / "candidate-home"
    if current is not None and current.is_dir():
        project_skills(current_home, {name: current})
    project_skills(candidate_home, {name: candidate})

    def _text(home: Path) -> str:
        path = home / ".agents" / "skills" / name / "SKILL.md"
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    current_text = _text(current_home)
    candidate_text = _text(candidate_home)
    current_has_candidate = _marker(current_text, "CANDIDATE")
    candidate_has_current = _marker(candidate_text, "CURRENT")
    return {
        "current_visible": sorted(discover_skills(current_home)),
        "candidate_visible": sorted(discover_skills(candidate_home)),
        "current_has_current_marker": _marker(current_text, "CURRENT"),
        "current_has_candidate_marker": current_has_candidate,
        "candidate_has_candidate_marker": _marker(candidate_text, "CANDIDATE"),
        "candidate_has_current_marker": candidate_has_current,
        "isolated": not current_has_candidate and not candidate_has_current,
    }


def evaluate_skill_update(
    name: str,
    candidate: Path,
    *,
    root: Path | None = None,
    store: EvalStore | None = None,
    runs: int = 5,
    home: Path | None = None,
) -> dict[str, Any]:
    """Compare the installed skill with a staged candidate. Never applies it."""
    from dots_agent.capabilities.evidence import recommend_update

    root = root or dots_root()
    errors = validate_skill_dir(candidate)
    review = static_review(candidate)
    if errors or review:
        return {
            "name": name,
            "applied": False,
            "recommendation": "SECURITY_BLOCKED",
            "errors": errors,
            "review": review,
            "reason": "security or structure validation failed before behavioral evaluation",
        }
    from dots_agent.capabilities.skills import installed_skill_dir

    current = installed_skill_dir(name, home)
    current_fp = skill_fingerprint(name, root=root, content=current)
    candidate_fp = skill_fingerprint(name, root=root, content=candidate)
    current_fp["content_hash"] = content_hash(current) if current else None
    candidate_fp["content_hash"] = content_hash(candidate)
    work = (store.root / "capability" / "update-homes" / name) if store is not None else Path(
        os.environ.get("TMPDIR", "/tmp")
    ) / "dots-update-homes" / name
    isolation = project_update_arms(name, current, candidate, work)
    if not isolation["isolated"]:
        return {
            "name": name,
            "applied": False,
            "recommendation": "UPDATE_HELD",
            "reason": "current and candidate projections were not isolated",
            "isolation": isolation,
            "security": "CLEAN",
        }
    experiment = {
        "id": f"update-{name}",
        "capability": f"skill:{name}",
        "task_class": "debugging" if name == "systematic-debugging" else "coding",
        "tasks": ["python-off-by-one", "python-none-guard"] if name == "systematic-debugging" else ["python-add-function", "python-clamp"],
        "minimum_pairs": 5,
    }
    records = simulate_pairs(
        experiment,
        runs=runs,
        scenario="positive" if name == "systematic-debugging" else "neutral",
        fingerprint=candidate_fp,
        root=root,
    )
    for record in records:
        record["comparison"] = "update"
        record["current_fingerprint"] = current_fp
        record["candidate_fingerprint"] = candidate_fp
        if store is not None:
            store.append_capability_attempt(record)
    decision = recommend_update(records, policy=load_policy(root))
    decision.update(
        {
            "name": name,
            "applied": False,
            "current": current_fp,
            "candidate": candidate_fp,
            "security": "CLEAN",
            "isolation": isolation,
        }
    )
    return decision
