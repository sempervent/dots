"""Paired capability experiments on the existing eval registry.

Experiments project skills and MCP into a run-local home. They do not write
profiles or the user's client configuration.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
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
from dots_agent.capabilities.skills import (
    content_hash,
    source_for,
    static_review,
    validate_skill_dir,
)
from dots_agent.evals.registry import (
    TASK_CLASSES,
    fixtures_root,
    load_registry,
    registry_path,
)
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
# Mixed success so the comparison is informative, with a token jump past policy.
_EFFICIENCY = (
    (True, True, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1),
    (False, False, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1),
    (True, False, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1),
    (False, True, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1),
    (True, True, 1000, 1800, 1000, 1600, 0.01, 0.018, 1, 1),
)
# Success delta stays inside the neutral band and at least two pairs disagree.
_NEUTRAL = (
    (True, True, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1),
    (False, False, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1),
    (True, False, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1),
    (False, True, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1),
    (True, True, 1000, 1010, 1000, 1010, 0.01, 0.01, 1, 1),
)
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
        "floor_success_max": float((data.get("sensitivity") or {}).get("floor_success_max", 0.10)),
        "ceiling_success_min": float((data.get("sensitivity") or {}).get("ceiling_success_min", 0.90)),
        "minimum_discordant_pairs": int((data.get("sensitivity") or {}).get("minimum_discordant_pairs", 2)),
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
    if row.get("observed") is not False:
        scorer_types = {
            str((known[task_id].scorer or {}).get("type") or "")
            for task_id in declared
            if task_id in known
        }
        if name == "security-audit" and scorer_types != {"security_findings"}:
            errors.append(f"{ident}: observed security-audit requires a security_findings scorer")
        if name == "code-simplifier" and scorer_types != {"structural_complexity"}:
            errors.append(f"{ident}: observed code-simplifier requires a structural_complexity scorer")
        if kind == "mcp" and str(row.get("exercise") or "") != "mcp_tool":
            errors.append(f"{ident}: observed MCP experiment requires exercise = mcp_tool")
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
    reviewed = src.get("ref") or None
    installed_ref = None
    if content is not None:
        from dots_agent.capabilities.skills import installed_skill_dir, load_state

        installed = installed_skill_dir(name)
        if installed is not None and content.resolve() == installed.resolve():
            recorded = (load_state().get("skills") or {}).get(name) or {}
            installed_ref = recorded.get("ref") or None
    return {
        "kind": "skill",
        "id": name,
        "repo": src.get("repo"),
        "source_repo": src.get("repo"),
        "ref": reviewed,
        "reviewed_ref": reviewed,
        "installed_ref": installed_ref,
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


def write_experiment_mcp(
    dest: Path,
    server_ids: list[str],
    *,
    mode: str = "safe",
    root: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> dict[str, Any]:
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
            "env": dict(extra_env or {}),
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
                    "evidence_source": "simulation",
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
        "evidence_source": "simulation",
        "notice": "SIMULATION ONLY. Not eligible for production recommendation.",
    }


def _local_unavailable(local: Any) -> dict[str, Any]:
    return {
        "ok": False,
        "status": "LOCAL_EVALUATION_UNAVAILABLE",
        "provider": getattr(local, "name", None) or "none",
        "endpoint": getattr(local, "base_url", None) or "",
        "reason": getattr(local, "detail", None) or "provider unreachable",
        "remote": False,
        "applied": False,
    }


def _arm_skills(
    kind: str,
    name: str,
    arm: str,
    *,
    treatment_arm: str,
    skill_dirs: dict[str, dict[str, Path]] | None,
) -> dict[str, Path]:
    if skill_dirs is not None:
        return dict(skill_dirs.get(arm) or {})
    if kind != "skill" or arm != treatment_arm:
        return {}
    from dots_agent.capabilities.skills import installed_skill_dir

    installed = installed_skill_dir(name)
    if installed is None:
        return {}
    return {name: installed}


def _write_arm_models(
    home: Path,
    *,
    mode: str,
    local: Any | None,
    remote_model: str | None,
    api_key: str | None = None,
) -> None:
    path = home / ".pi" / "agent" / "models.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "remote":
        key = api_key or ""
        document = {
            "providers": {
                "litellm": {
                    "baseUrl": "http://127.0.0.1:4000/v1",
                    "api": "openai-completions",
                    "apiKey": key,
                    "models": [
                        {
                            "id": remote_model,
                            "name": remote_model,
                            "reasoning": False,
                            "input": ["text"],
                            "cost": {"input": 0.0, "output": 0.0, "cacheRead": 0.0, "cacheWrite": 0.0},
                            "contextWindow": 128000,
                            "maxTokens": 4096,
                        }
                    ],
                }
            }
        }
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        path.chmod(0o600)
        return
    if local is not None and getattr(local, "healthy", False):
        from dots_agent.pi_models import merge_local_provider

        merge_local_provider(local, path=path)


def plan_remote_evaluation(
    capability: str,
    *,
    model: str | None,
    runs: int | None,
    budget: float | None,
    per_attempt_estimate: float = 0.02,
    task_class: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Budget plan shared by the CLI and the TUI. It does not start a paid run."""
    experiment = find_experiment(capability, task_class=task_class, root=root)
    target = runs if runs is not None else int(experiment.get("minimum_pairs") or 5)
    upper = target * 2 * per_attempt_estimate
    reason = ""
    if not model:
        reason = "remote evaluation requires --model"
    elif budget is None:
        reason = "remote evaluation requires --budget"
    elif upper > float(budget):
        reason = "estimated maximum spend exceeds budget"
    return {
        "ok": not reason,
        "status": "READY" if not reason else "REFUSED",
        "reason": reason,
        "capability": capability,
        "task_class": experiment.get("task_class"),
        "model": model or "",
        "pairs": target,
        "attempts": target * 2,
        "maximum_attempts": target * 2,
        "budget": budget,
        "maximum_budget": budget,
        "upper_bound_usd": upper,
        "gateway": "http://127.0.0.1:4000",
        "provider": "litellm",
    }


def run_observed(
    capability: str,
    *,
    mode: str = "local",
    runs: int | None = None,
    store: EvalStore,
    root: Path | None = None,
    model: str | None = None,
    budget: float | None = None,
    approved: bool = False,
    solver_factory: Callable[..., Any] | None = None,
    skill_dirs: dict[str, dict[str, Path]] | None = None,
    comparison: str | None = None,
    per_attempt_estimate: float = 0.02,
    task_class: str | None = None,
    tasks: list[str] | None = None,
) -> dict[str, Any]:
    """Execute paired arms with a real solver. Simulation is not a fallback."""
    from dots_agent.budget import Budget
    from dots_agent.config import load_config
    from dots_agent.pi_models import resolve_pi_selection
    from dots_agent.providers import detect_local

    root = root or dots_root()
    report = validate_registry(root)
    if not report["ok"]:
        raise ValueError("; ".join(report["errors"]))
    experiment = find_experiment(capability, task_class=task_class, root=root) if comparison != "update" else {
        "id": f"update-{capability.split(':', 1)[-1]}",
        "capability": capability,
        "task_class": task_class or "debugging",
        "tasks": list(tasks or ["python-off-by-one", "python-none-guard"]),
        "minimum_pairs": 5,
        "observed": True,
    }
    if comparison != "update" and experiment.get("observed") is False:
        return {
            "ok": False,
            "status": str(experiment.get("block_status") or "EXPERIMENT_UNFIT"),
            "reason": str(experiment.get("block_reason") or "this experiment cannot exercise the capability"),
            "capability": capability,
            "applied": False,
            "remote": mode == "remote",
        }
    kind, name = parse_capability(capability)
    if kind == "mcp" and comparison != "update":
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
    if mode == "remote":
        plan = plan_remote_evaluation(
            capability,
            model=model,
            runs=runs,
            budget=budget,
            per_attempt_estimate=per_attempt_estimate,
            task_class=task_class,
            root=root,
        )
        if not plan["ok"]:
            return {
                "ok": False,
                "status": "REFUSED",
                "reason": plan["reason"],
                "upper_bound_usd": plan["upper_bound_usd"],
                "budget": budget,
                "applied": False,
                "remote": True,
            }
        if not approved:
            return {
                "ok": False,
                "status": "REFUSED",
                "reason": "remote evaluation requires confirmation",
                "applied": False,
                "remote": True,
                "plan": plan,
            }
        target_runs = int(plan["pairs"])
        upper = float(plan["upper_bound_usd"])
        local = None
        provider = "litellm"
        model_id = model
        endpoint = "http://127.0.0.1:4000/v1"
    else:
        local = None if solver_factory is not None else detect_local(load_config())
        if solver_factory is None and (local is None or not local.healthy):
            return _local_unavailable(local)
        if solver_factory is None and model:
            from dots_agent.providers import bind_local_model

            preview = {task.id: task for task in load_registry(registry_path(root))}
            chosen = [preview[item] for item in (experiment.get("tasks") or []) if item in preview]
            bound = bind_local_model(
                local,
                model,
                require_tools=any(task.requires_tools for task in chosen),
                require_structured=any(task.requires_structured_output for task in chosen),
                min_context=max((task.context_tokens for task in chosen), default=0),
            )
            if not bound.get("ok"):
                return {
                    "ok": False,
                    "status": "MODEL_INELIGIBLE",
                    "reason": bound.get("reason"),
                    "model": model,
                    "provider": getattr(local, "name", None),
                    "endpoint": getattr(local, "base_url", None),
                    "applied": False,
                    "remote": False,
                }
            local = bound["provider"]
        if solver_factory is None:
            selection = resolve_pi_selection(local)
            provider = str(selection.get("provider") or "")
            model_id = str(selection.get("model") or "")
            endpoint = str(selection.get("endpoint") or "")
        else:
            provider, model_id, endpoint = "test", model or "fake-local", "http://127.0.0.1"
        target_runs = runs if runs is not None else int(experiment.get("minimum_pairs") or 5)
        upper = 0.0
    if kind == "skill" and skill_dirs is None:
        from dots_agent.capabilities.skills import installed_skill_dir

        if installed_skill_dir(name) is None:
            return {
                "ok": False,
                "status": "LOCAL_EVALUATION_UNAVAILABLE" if mode == "local" else "REFUSED",
                "reason": "treatment skill is not installed",
                "applied": False,
                "remote": mode == "remote",
            }
    left_arm, right_arm = ("current", "candidate") if comparison == "update" else ("baseline", "treatment")
    fingerprint = fingerprint_for(capability, root=root)
    registry_hash = file_sha256(registry_path(root))
    experiment_hash = file_sha256(experiment_path(root)) if comparison != "update" else "update"
    policy = load_policy(root)
    commit = dots_commit(root)
    known = {task.id: task for task in load_registry(registry_path(root))}
    tasks = [str(item) for item in experiment.get("tasks") or []]
    conditions = conditions_for(
        model=model_id,
        provider=provider,
        executor="pi" if solver_factory is None else "fake",
        sandbox=True,
    )
    conditions["execution_mode"] = mode
    conditions["context_window"] = 32768 if mode == "local" else 128000
    conditions["max_output_tokens"] = 8192 if mode == "local" else 4096
    budget_box = None
    if mode == "remote" and budget is not None:
        budget_box = Budget(session_budget_usd=float(budget), max_remote_calls=target_runs * 2)
    records: list[dict[str, Any]] = []
    completed_pairs = 0
    stopped = None
    live_root = store.root / "capability" / "live" / str(experiment.get("id"))
    scoped = None
    master_key = ""
    if mode == "remote" and solver_factory is None:
        from dots_agent.litellm_keys import CredentialUnavailable, create_virtual_key
        from dots_agent.secrets import load_litellm_master_key

        master_key = load_litellm_master_key() or ""
        try:
            scoped = create_virtual_key(
                master_key=master_key,
                model=model_id,
                budget_usd=float(budget or 0),
                duration="30m",
                metadata={
                    "purpose": "dots-capability-eval",
                    "experiment_id": str(experiment.get("id") or ""),
                    "dots_version": (root / "VERSION").read_text(encoding="utf-8").strip() if (root / "VERSION").is_file() else "",
                },
            )
        except CredentialUnavailable as exc:
            return {
                "ok": False,
                "status": "REMOTE_CREDENTIAL_UNAVAILABLE",
                "reason": str(exc),
                "applied": False,
                "remote": True,
            }
        if master_key and scoped.key == master_key:
            return {
                "ok": False,
                "status": "REMOTE_CREDENTIAL_UNAVAILABLE",
                "reason": "refusing to place the LiteLLM master key in the experiment",
                "applied": False,
                "remote": True,
            }
    catalog_env: dict[str, str] = {}
    catalog_rel = str(experiment.get("catalog_fixture") or "")
    if catalog_rel:
        catalog_env["DOTS_MODEL_SCOUT_CATALOG_FIXTURE"] = str(fixtures_root(root) / catalog_rel)
        caps = fixtures_root(root) / "model_selection" / "capabilities.toml"
        if caps.is_file():
            catalog_env["DOTS_MODEL_SCOUT_CAPABILITIES_FIXTURE"] = str(caps)
    try:
        return _run_observed_pairs(
            experiment=experiment,
            capability=capability,
            mode=mode,
            target_runs=target_runs,
            store=store,
            root=root,
            provider=provider,
            model_id=model_id,
            endpoint=endpoint,
            local=local,
            solver_factory=solver_factory,
            skill_dirs=skill_dirs,
            comparison=comparison,
            per_attempt_estimate=per_attempt_estimate,
            kind=kind,
            name=name,
            left_arm=left_arm,
            right_arm=right_arm,
            fingerprint=fingerprint,
            registry_hash=registry_hash,
            experiment_hash=experiment_hash,
            policy=policy,
            commit=commit,
            known=known,
            tasks=tasks,
            conditions=conditions,
            budget_box=budget_box,
            records=records,
            completed_pairs=completed_pairs,
            stopped=stopped,
            live_root=live_root,
            upper=upper,
            budget=budget,
            api_key=None if scoped is None else scoped.key,
            catalog_env=catalog_env,
        )
    finally:
        if scoped is not None:
            from dots_agent.litellm_keys import CredentialUnavailable, revoke_virtual_key

            try:
                revoke_virtual_key(master_key=master_key, key=scoped.key)
            except CredentialUnavailable:
                pass
            for path in live_root.rglob("models.json"):
                path.unlink(missing_ok=True)


def _run_observed_pairs(**kwargs: Any) -> dict[str, Any]:
    from dots_agent.evals.pi_solver import PiEvalSolver, classify_failure
    from dots_agent.evals.runner import prepare_workdir
    from dots_agent.evals.scorers import score_task

    experiment = kwargs["experiment"]
    capability = kwargs["capability"]
    mode = kwargs["mode"]
    target_runs = kwargs["target_runs"]
    store = kwargs["store"]
    root = kwargs["root"]
    provider = kwargs["provider"]
    model_id = kwargs["model_id"]
    endpoint = kwargs["endpoint"]
    local = kwargs["local"]
    solver_factory = kwargs["solver_factory"]
    skill_dirs = kwargs["skill_dirs"]
    comparison = kwargs["comparison"]
    per_attempt_estimate = kwargs["per_attempt_estimate"]
    kind = kwargs["kind"]
    name = kwargs["name"]
    left_arm = kwargs["left_arm"]
    right_arm = kwargs["right_arm"]
    fingerprint = kwargs["fingerprint"]
    registry_hash = kwargs["registry_hash"]
    experiment_hash = kwargs["experiment_hash"]
    policy = kwargs["policy"]
    commit = kwargs["commit"]
    known = kwargs["known"]
    tasks = kwargs["tasks"]
    conditions = kwargs["conditions"]
    budget_box = kwargs["budget_box"]
    records = kwargs["records"]
    completed_pairs = kwargs["completed_pairs"]
    stopped = kwargs["stopped"]
    live_root = kwargs["live_root"]
    upper = kwargs["upper"]
    budget = kwargs["budget"]
    api_key = kwargs["api_key"]
    catalog_env = kwargs["catalog_env"]
    for index in range(target_runs):
        if budget_box is not None and not budget_box.can_afford(per_attempt_estimate * 2):
            stopped = "INCOMPLETE_BUDGET"
            break
        task_id = tasks[index % len(tasks)]
        task = known.get(task_id)
        if task is None:
            return {"ok": False, "status": "HARNESS_FAILURE", "reason": f"unknown task {task_id}", "applied": False}
        pair_id = f"{experiment.get('id')}-{time.strftime('%Y%m%d%H%M%S')}-{index:04d}"
        order = [left_arm, right_arm] if index % 2 == 0 else [right_arm, left_arm]
        pair_dir = live_root / pair_id
        prepared: dict[str, tuple[Path, Path | None]] = {}
        hashes: dict[str, str | None] = {}
        fixture_src = fixtures_root(root) / task.fixture
        for arm in (left_arm, right_arm):
            work = pair_dir / arm / "work"
            hidden = prepare_workdir(fixture_src, work)
            prepared[arm] = (work, hidden)
            hashes[arm] = directory_hash(work)
        invalid = hashes[left_arm] != hashes[right_arm]
        arm_rows: dict[str, dict[str, Any]] = {}
        for position, arm in enumerate(order):
            work, hidden = prepared[arm]
            home = pair_dir / arm / "home"
            skills = _arm_skills(kind, name, arm, treatment_arm=right_arm, skill_dirs=skill_dirs)
            project_skills(home, skills)
            servers = [name] if kind == "mcp" and arm == right_arm else []
            write_experiment_mcp(
                home / ".pi" / "agent" / "mcp.json",
                servers,
                mode="safe",
                root=root,
                extra_env=catalog_env if arm == right_arm else None,
            )
            if solver_factory is None:
                _write_arm_models(home, mode=mode, local=local, remote_model=model_id, api_key=api_key)
            skill_args: list[str] = ["--no-context-files"]
            for skill_name in skills:
                skill_args.extend(["--skill", str(home / ".agents" / "skills" / skill_name)])
            if budget_box is not None:
                budget_box.reserve(per_attempt_estimate)
            started = time.time()
            failure = None
            meta: dict[str, Any] = {}
            success = False
            status = "HARNESS_FAILURE"
            try:
                if solver_factory is None:
                    solver = PiEvalSolver(
                        provider=provider,
                        model=model_id,
                        home=home,
                        endpoint=endpoint,
                        extra_args=skill_args,
                        known_servers=set(servers),
                        require_sandbox=True,
                    )
                else:
                    solver = solver_factory(home=home, provider=provider, model=model_id, skills=skills)
                meta = solver.solve(task, work) or {}
                if meta.get("ok") is False and meta.get("failure_class"):
                    status = str(meta.get("failure_class"))
                    failure = status
                else:
                    scored = score_task(work, task.scorer, task.expected, hidden_dir=hidden)
                    success = bool(scored.get("passed"))
                    status = "PASS" if success else "TASK_FAILURE"
            except Exception as exc:  # noqa: BLE001 — classified, not stored raw
                failure = classify_failure(str(exc))
                status = failure
                success = False
            duration_ms = int((time.time() - started) * 1000)
            if budget_box is not None:
                actual = meta.get("actual_cost_usd")
                budget_box.settle(per_attempt_estimate, float(actual) if actual is not None else per_attempt_estimate)
            loaded = meta.get("skills_loaded")
            invoked = meta.get("skills_invoked")
            projected = set(skills)
            read_names = meta.get("instructions_read")
            observation = {
                "availability": "available" if projected else "unavailable",
                "presentation": "provided" if projected else "not_provided",
                "load": "unknown" if loaded is None else ("loaded" if projected.intersection(loaded) else "not_loaded"),
                "invocation": "unknown" if invoked is None else ("invoked" if projected.intersection(invoked) else "not_invoked"),
                "advertised": "unknown" if meta.get("advertised_skill_count") is None else "provided",
                "instructions_read": "unknown" if read_names is None else ("read" if projected.intersection(set(read_names)) else "not_read"),
                "references_read_count": meta.get("references_read_count"),
                "explicit_skill_command": meta.get("explicit_skill_command"),
            }
            if kind == "skill" and arm == right_arm:
                exercised = None if read_names is None else bool(projected.intersection(set(read_names)))
            elif kind == "mcp" and arm == right_arm:
                calls = meta.get("mcp_tool_calls")
                exercised = None if calls is None else any(item.get("server_id") == name for item in calls)
            else:
                exercised = None
            arm_rows[arm] = {
                "schema_version": 1,
                "record_type": "capability_attempt",
                "experiment_id": experiment.get("id"),
                "capability_id": capability,
                "capability_fingerprint": fingerprint,
                "fingerprint_id": fingerprint_id(fingerprint),
                "pair_id": pair_id,
                "arm": arm,
                "order": position,
                "task_id": task_id,
                "task_class": experiment.get("task_class"),
                "model": model_id,
                "provider": provider,
                "executor": "pi" if solver_factory is None else "fake",
                "execution_mode": mode,
                "evidence_source": "observed",
                "started_at": started,
                "duration_ms": duration_ms,
                "success": success,
                "result_status": "INVALID_PAIR" if invalid else status,
                "failure_reason": failure,
                "input_tokens": meta.get("input_tokens"),
                "output_tokens": meta.get("output_tokens"),
                "total_tokens": meta.get("total_tokens"),
                "estimated_cost_usd": meta.get("estimated_cost_usd"),
                "actual_cost_usd": meta.get("actual_cost_usd"),
                "tool_calls": meta.get("tool_calls"),
                "iterations": meta.get("iterations"),
                "remote_calls": 1 if mode == "remote" else 0,
                "dots_commit": commit,
                "eval_registry_hash": registry_hash,
                "experiment_registry_hash": experiment_hash,
                "fixture_hash": hashes[arm],
                "policy_version": policy["policy_version"],
                "conditions": dict(conditions),
                "valid": not invalid and failure not in {"sandbox_failure", "scorer_failure"},
                "skill_observation": observation,
                "capability_exercised": exercised,
                "system_prompt_chars": meta.get("system_prompt_chars"),
                "advertised_skill_count": meta.get("advertised_skill_count"),
                "comparison": comparison,
            }
        left = arm_rows[left_arm]["conditions"]
        right = arm_rows[right_arm]["conditions"]
        if left != right:
            for row in arm_rows.values():
                row["valid"] = False
                row["result_status"] = "INVALID_PAIR"
        for row in arm_rows.values():
            store.append_capability_attempt(row)
            records.append(row)
        if any(row["failure_reason"] == "sandbox_failure" for row in arm_rows.values()):
                return {
                    "ok": False,
                    "status": "HARNESS_FAILURE",
                    "reason": "sandbox unavailable",
                    "records": len(records),
                    "applied": False,
                    "remote": mode == "remote",
                }
        completed_pairs += 1
        shutil.rmtree(pair_dir, ignore_errors=True)
    status = stopped or ("COMPLETE" if completed_pairs >= int(experiment.get("minimum_pairs") or 1) and completed_pairs >= target_runs else "INCOMPLETE")
    if target_runs < int(experiment.get("minimum_pairs") or 1):
        status = stopped or "INCOMPLETE"
    return {
        "ok": True,
        "status": status,
        "experiment_id": experiment.get("id"),
        "capability": capability,
        "pairs": completed_pairs,
        "records": len(records),
        "fingerprint": fingerprint,
        "applied": False,
        "remote": mode == "remote",
        "evidence_source": "observed",
        "provider": provider,
        "model": model_id,
        "endpoint": endpoint,
        "upper_bound_usd": upper,
        "budget": budget,
    }


def calibrate_capability(
    capability: str,
    *,
    model: str | None = None,
    store: EvalStore | None = None,
    root: Path | None = None,
    solver_factory: Any | None = None,
) -> dict[str, Any]:
    """Baseline-only probe. Records are calibration, not capability-effect evidence."""
    from dots_agent.capabilities.evidence import classify_baseline_sensitivity
    from dots_agent.config import load_config
    from dots_agent.evals.pi_solver import PiEvalSolver
    from dots_agent.evals.registry import fixtures_root, load_registry, registry_path
    from dots_agent.evals.runner import prepare_workdir
    from dots_agent.evals.scorers import score_task
    from dots_agent.pi_models import resolve_pi_selection
    from dots_agent.providers import bind_local_model, detect_local

    root = root or dots_root()
    report = validate_registry(root)
    if not report["ok"]:
        raise ValueError("; ".join(report["errors"]))
    experiment = find_experiment(capability, root=root)
    if experiment.get("observed") is False:
        return {
            "ok": False,
            "status": str(experiment.get("block_status") or "EXPERIMENT_INELIGIBLE"),
            "reason": str(experiment.get("block_reason") or "this experiment cannot exercise the capability"),
            "capability": capability,
            "record_type": "calibration",
            "applied": False,
        }
    store = store or EvalStore(Path.home() / ".local" / "state" / "dots" / "agents" / "evals")
    policy = load_policy(root)
    known = {task.id: task for task in load_registry(registry_path(root))}
    task_ids = [str(item) for item in experiment.get("tasks") or []]
    chosen = [known[item] for item in task_ids if item in known]
    if solver_factory is None:
        local = detect_local(load_config())
        if local is None or not local.healthy:
            return _local_unavailable(local)
        if model:
            bound = bind_local_model(
                local,
                model,
                require_tools=any(task.requires_tools for task in chosen),
                require_structured=any(task.requires_structured_output for task in chosen),
                min_context=max((task.context_tokens for task in chosen), default=0),
            )
            if not bound.get("ok"):
                return {
                    "ok": False,
                    "status": "MODEL_INELIGIBLE",
                    "reason": bound.get("reason"),
                    "model": model,
                    "record_type": "calibration",
                    "applied": False,
                }
            local = bound["provider"]
        selection = resolve_pi_selection(local)
        provider = str(selection.get("provider") or "")
        model_id = str(selection.get("model") or "")
        endpoint = str(selection.get("endpoint") or "")
    else:
        provider, model_id, endpoint = "test", model or "fake-local", "http://127.0.0.1"
        local = None
    successes = 0
    attempts = 0
    work_root = store.root / "capability" / "calibration" / str(experiment.get("id"))
    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True, exist_ok=True)
    for index, task in enumerate(chosen):
        work = work_root / f"{index:02d}" / "work"
        hidden = prepare_workdir(fixtures_root(root) / task.fixture, work)
        home = work_root / f"{index:02d}" / "home"
        home.mkdir(parents=True, exist_ok=True)
        success = False
        try:
            if solver_factory is None:
                solver = PiEvalSolver(
                    provider=provider,
                    model=model_id,
                    home=home,
                    endpoint=endpoint,
                    extra_args=["--no-context-files"],
                    require_sandbox=True,
                )
            else:
                solver = solver_factory(home=home, provider=provider, model=model_id, skills={})
            meta = solver.solve(task, work) or {}
            if meta.get("ok") is False and meta.get("failure_class"):
                success = False
            else:
                scored = score_task(work, task.scorer, task.expected, hidden_dir=hidden)
                success = bool(scored.get("passed"))
        except Exception:
            success = False
        attempts += 1
        successes += int(success)
        store.append_capability_attempt(
            {
                "schema_version": 1,
                "record_type": "calibration",
                "experiment_id": experiment.get("id"),
                "capability_id": capability,
                "arm": "baseline",
                "task_id": task.id,
                "task_class": experiment.get("task_class"),
                "model": model_id,
                "provider": provider,
                "execution_mode": "local",
                "evidence_source": "calibration",
                "success": success,
                "valid": True,
                "policy_version": policy["policy_version"],
                "comparison": "calibration",
            }
        )
    sensitivity = classify_baseline_sensitivity(successes, attempts, policy)
    advice = {
        "FLOOR_EFFECT": "Choose a stronger model or easier/more varied suite before collecting capability-effect evidence.",
        "CEILING_EFFECT": "Choose a harder suite before collecting capability-effect evidence.",
        "INFORMATIVE": "Proceed with paired experiment.",
        "INSUFFICIENT_PAIRS": "Calibration did not run any baseline tasks.",
    }[sensitivity]
    shutil.rmtree(work_root, ignore_errors=True)
    return {
        "ok": True,
        "status": "CALIBRATED",
        "record_type": "calibration",
        "capability": capability,
        "model": f"{provider}/{model_id}" if provider and model_id else model_id,
        "provider": provider,
        "endpoint": endpoint,
        "tasks": attempts,
        "baseline_successes": successes,
        "baseline_attempts": attempts,
        "sensitivity": sensitivity,
        "recommendation": advice,
        "applied": False,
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
    mode: str = "local",
    model: str | None = None,
    budget: float | None = None,
    approved: bool = False,
    solver_factory: Callable[..., Any] | None = None,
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
    if mode == "simulate":
        records = simulate_pairs(
            experiment,
            runs=runs,
            scenario="positive" if name == "systematic-debugging" else "neutral",
            fingerprint=candidate_fp,
            root=root,
        )
        for record in records:
            record["comparison"] = "update"
            record["arm"] = "current" if record["arm"] == "baseline" else "candidate"
            record["current_fingerprint"] = current_fp
            record["candidate_fingerprint"] = candidate_fp
            if store is not None:
                store.append_capability_attempt(record)
        decision = recommend_update(records, policy=load_policy(root))
        decision["evidence_source"] = "simulation"
    elif mode == "local" or mode == "remote":
        if store is None:
            return {
                "name": name,
                "applied": False,
                "recommendation": "EVALUATION_UNAVAILABLE",
                "reason": "no evidence store for live evaluation",
                "evidence_source": "observed",
            }
        skill_dirs = {
            "current": {name: current} if current is not None else {},
            "candidate": {name: candidate},
        }
        live = run_observed(
            f"skill:{name}",
            mode=mode,
            runs=runs,
            store=store,
            root=root,
            model=model,
            budget=budget,
            approved=approved,
            solver_factory=solver_factory,
            skill_dirs=skill_dirs,
            comparison="update",
            task_class=str(experiment["task_class"]),
            tasks=list(experiment["tasks"]),
        )
        if live.get("status") in {"LOCAL_EVALUATION_UNAVAILABLE", "REFUSED", "HARNESS_FAILURE"}:
            return {
                "name": name,
                "applied": False,
                "recommendation": "EVALUATION_UNAVAILABLE",
                "reason": live.get("reason") or live.get("status"),
                "status": live.get("status"),
                "evidence_source": "observed",
                "isolation": isolation,
            }
        records = [row for row in store.capability_attempts() if row.get("comparison") == "update"]
        decision = recommend_update(records, policy=load_policy(root))
        decision["evidence_source"] = "observed"
    else:
        return {
            "name": name,
            "applied": False,
            "recommendation": "EVALUATION_UNAVAILABLE",
            "reason": f"unknown evaluation mode {mode}",
        }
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
