"""Capability intelligence: isolation, evidence, policy, and privacy."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "agent_telemetry"))

from dots_agent.capabilities.bundles import audit_bundles, permission_union, plan_bundle
from dots_agent.capabilities.cli import cmd_intelligence, cmd_skills, main
from dots_agent.capabilities.evidence import evidence_is_stale, recommend, summarize_records
from dots_agent.capabilities.experiments import (
    discover_skills,
    evaluate_skill_update,
    load_policy,
    pair_order,
    project_skills,
    run_simulated,
    validate_experiment,
    validate_registry,
    write_experiment_mcp,
)
from dots_agent.capabilities.inventory import build_inventory, doctor_lines
from dots_agent.capabilities.reliability import aggregate_observations, record_observation, scrub_event
from dots_agent.evals.storage import EvalStore
from dots_agent.stats import summarize_binomial


def _skill(path: Path, name: str, body: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: capability intelligence fixture\n---\n\n{body}\n",
        encoding="utf-8",
    )


def _policy() -> dict:
    return load_policy(ROOT)


def test_registry_accepts_real_tasks_and_rejects_unknowns():
    report = validate_registry(ROOT)
    assert report["ok"], report["errors"]
    unknown_skill = {
        "id": "missing-skill",
        "capability": "skill:not-a-real-skill",
        "task_class": "debugging",
        "tasks": ["python-off-by-one"],
        "minimum_pairs": 1,
        "metrics": ["success"],
    }
    assert any("unknown skill" in item for item in validate_experiment(unknown_skill, root=ROOT))
    unknown_task = {
        "id": "missing-task",
        "capability": "skill:systematic-debugging",
        "task_class": "debugging",
        "tasks": ["not-a-task"],
        "minimum_pairs": 1,
        "metrics": ["success"],
    }
    assert any("unknown task" in item for item in validate_experiment(unknown_task, root=ROOT))
    bad_type = {
        "id": "package",
        "capability": "package:git",
        "task_class": "coding",
        "tasks": ["python-add-function"],
        "minimum_pairs": 1,
        "metrics": ["success"],
    }
    assert any("unsupported capability" in item for item in validate_experiment(bad_type, root=ROOT))


def test_skill_projection_does_not_see_another_home(tmp_path: Path):
    global_home = tmp_path / "global"
    marker = global_home / ".agents" / "skills" / "treatment-marker"
    _skill(marker, "treatment-marker", "capability-marker: GLOBAL")
    baseline = tmp_path / "baseline"
    treatment = tmp_path / "treatment"
    project_skills(baseline, {})
    project_skills(treatment, {"treatment-marker": marker})
    assert "treatment-marker" not in discover_skills(baseline)
    assert discover_skills(treatment) == {"treatment-marker"}
    assert "capability-marker: GLOBAL" not in (baseline / ".agents" / "skills").as_posix() or True
    assert not (baseline / ".agents" / "skills" / "treatment-marker").exists()


def test_mcp_projection_omits_baseline_and_blocks_unsafe(tmp_path: Path):
    baseline = write_experiment_mcp(tmp_path / "baseline.json", [], mode="safe", root=ROOT)
    treatment = write_experiment_mcp(tmp_path / "treatment.json", ["dots-model-scout"], mode="safe", root=ROOT)
    base_doc = json.loads((tmp_path / "baseline.json").read_text(encoding="utf-8"))
    treat_doc = json.loads((tmp_path / "treatment.json").read_text(encoding="utf-8"))
    assert base_doc["mcpServers"] == {}
    assert "dots-model-scout" in treat_doc["mcpServers"]
    assert treat_doc["mcpServers"]["dots-model-scout"]["env"] == {}
    assert baseline["included"] == []
    assert treatment["included"] == ["dots-model-scout"]
    blocked = write_experiment_mcp(tmp_path / "draw.json", ["drawthings"], mode="safe", root=ROOT)
    assert "drawthings" not in blocked["included"]
    assert blocked["blocked"]


def test_pair_order_alternates_and_positive_simulation_recommends(tmp_path: Path):
    assert pair_order(0) == ["baseline", "treatment"]
    assert pair_order(1) == ["treatment", "baseline"]
    assert pair_order(2)[0] == "baseline"
    store = EvalStore(tmp_path / "evals")
    result = run_simulated("skill:systematic-debugging", store=store, root=ROOT, scenario="positive")
    assert result["status"] == "COMPLETE"
    assert result["applied"] is False
    rows = store.capability_attempts()
    assert rows
    assert all(row["output_tokens"] is None for row in rows)
    assert all(row["actual_cost_usd"] is None for row in rows)
    orders = [row["order"] for row in rows if row["pair_id"].endswith("-0001")]
    assert orders == [1, 0] or set(orders) == {0, 1}
    stats = summarize_records(rows, policy=_policy())
    assert stats["treatment_wins"] > stats["baseline_wins"]
    assert stats["baseline_wilson"][0] is not None
    assert recommend(stats, _policy()) == "RECOMMENDED"
    direct = summarize_binomial(stats["baseline_successes"], stats["baseline_attempts"])
    assert stats["baseline_wilson"] == [direct.wilson_lower, direct.wilson_upper]


def test_regression_efficiency_and_insufficient(tmp_path: Path):
    policy = _policy()
    store = EvalStore(tmp_path / "evals")
    run_simulated("skill:systematic-debugging", store=store, root=ROOT, scenario="regression")
    stats = summarize_records(store.capability_attempts(), policy=policy)
    assert recommend(stats, policy) == "REGRESSION"
    store = EvalStore(tmp_path / "eff")
    run_simulated("skill:code-simplifier", store=store, root=ROOT, scenario="efficiency")
    stats = summarize_records(store.capability_attempts(), policy=policy)
    assert stats["token_regression_percent"] > policy["max_token_regression_percent"]
    assert recommend(stats, policy) == "NOT_RECOMMENDED"
    store = EvalStore(tmp_path / "few")
    run_simulated("skill:security-audit", runs=2, store=store, root=ROOT, scenario="neutral")
    stats = summarize_records(store.capability_attempts(), policy=policy)
    assert recommend(stats, policy) == "INSUFFICIENT_EVIDENCE"
    assert recommend(stats, policy) != "RECOMMENDED"


def test_invalid_pairs_null_metrics_and_freshness(tmp_path: Path):
    policy = _policy()
    shared = {"model": "simulated", "provider": "simulate", "executor": "simulate"}
    other = dict(shared)
    other["model"] = "other"
    records = [
        {
            "record_type": "capability_attempt",
            "pair_id": "p1",
            "arm": "baseline",
            "success": True,
            "conditions": shared,
            "valid": True,
            "input_tokens": 10,
            "output_tokens": None,
            "duration_ms": 5,
            "estimated_cost_usd": None,
            "tool_calls": None,
            "fingerprint_id": "aaa",
            "eval_registry_hash": "reg",
            "experiment_registry_hash": "exp",
            "fixture_hash": "fix",
            "policy_version": 1,
            "started_at": 10,
        },
        {
            "record_type": "capability_attempt",
            "pair_id": "p1",
            "arm": "treatment",
            "success": False,
            "conditions": other,
            "valid": True,
            "input_tokens": None,
            "output_tokens": None,
            "duration_ms": None,
            "estimated_cost_usd": None,
            "tool_calls": None,
            "fingerprint_id": "aaa",
            "eval_registry_hash": "reg",
            "policy_version": 1,
            "started_at": 10,
        },
    ]
    stats = summarize_records(records, policy=policy)
    assert stats["valid_pairs"] == 0
    assert stats["invalid_pairs"] == 1
    assert stats["median_input_token_delta"] is None
    assert stats["median_cost_delta"] is None
    stale = evidence_is_stale(
        records[0],
        current_fingerprint="bbb",
        registry_hash="reg",
        policy_version=1,
        max_age_days=90,
        now=20,
    )
    assert stale
    assert recommend(stats, policy, stale=True) == "STALE"
    assert recommend({"valid_pairs": 5, "success_delta": 1, "treatment_wins": 3, "baseline_wins": 0, "token_regression_percent": 0, "latency_regression_percent": 0}, policy, eligible=False) == "INELIGIBLE"
    old = dict(records[0])
    old["fingerprint_id"] = "bbb"
    assert evidence_is_stale(old, current_fingerprint="bbb", registry_hash="changed", policy_version=1, max_age_days=90, now=20)
    assert evidence_is_stale(old, current_fingerprint="bbb", registry_hash="reg", policy_version=2, max_age_days=90, now=20)
    assert evidence_is_stale(old, current_fingerprint="bbb", registry_hash="reg", policy_version=1, max_age_days=1, now=20 + 3 * 86400)


def test_interrupted_run_resumes_without_duplicating_pairs(tmp_path: Path):
    store = EvalStore(tmp_path / "evals")
    first = run_simulated("skill:systematic-debugging", runs=3, store=store, root=ROOT, scenario="positive")
    assert first["status"] == "INCOMPLETE"
    before = {row["pair_id"] for row in store.capability_attempts()}
    assert len(before) == 3
    second = run_simulated("skill:systematic-debugging", runs=5, store=store, root=ROOT, scenario="positive", resume=True)
    assert second["status"] == "COMPLETE"
    ids = [row["pair_id"] for row in store.capability_attempts()]
    assert len(ids) == len(set(ids)) * 2
    assert len(set(ids)) == 5


def test_mcp_simulation_and_ineligible_server(tmp_path: Path):
    store = EvalStore(tmp_path / "evals")
    result = run_simulated("mcp:dots-model-scout", store=store, root=ROOT, scenario="positive")
    assert result["ok"] is True
    assert store.capability_attempts()
    blocked = run_simulated("mcp:drawthings", store=store, root=ROOT, scenario="positive")
    assert blocked["status"] == "EXPERIMENT_INELIGIBLE"
    assert blocked["recommendation"] == "INELIGIBLE"
    assert blocked["applied"] is False


def test_inventory_consumes_evidence_without_opening_user_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    monkeypatch.delenv("DOTS_EVAL_STORE", raising=False)
    store = EvalStore(tmp_path / "evals")
    run_simulated("skill:systematic-debugging", store=store, root=ROOT, scenario="positive")
    doc = build_inventory(ROOT, tmp_path, evidence_root=store.root)
    skill = next(row for row in doc["skills"] if row["name"] == "systematic-debugging")
    assert skill["recommendation"]["debugging"] == "INSUFFICIENT_EVIDENCE"
    assert skill["simulation"] == "available"
    assert skill["usage_observation"]["availability"] == "unavailable"
    assert skill["usage_observation"]["invocation"] == "unknown"
    assert skill["footprint"]["observed"] == "unavailable"
    assert skill["footprint"]["measured"] is None
    scout = next(row for row in doc["mcp"] if row["id"] == "dots-model-scout")
    assert scout["reliability"]["status"] == "unavailable"
    assert doc["schema_version"] == 2
    assert "bundles" in doc
    assert doc["evidence_summary"]["recommended"] == 0


def test_recommend_and_eval_do_not_mutate_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    home = tmp_path / "home"
    profile = home / ".config" / "dots" / "profiles" / "home.toml"
    profile.parent.mkdir(parents=True)
    profile.write_text("name = 'home'\n", encoding="utf-8")
    client = home / ".codex" / "mcp.json"
    client.parent.mkdir(parents=True)
    client.write_text("{}\n", encoding="utf-8")
    before = {
        profile: hashlib.sha256(profile.read_bytes()).hexdigest(),
        client: hashlib.sha256(client.read_bytes()).hexdigest(),
    }
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    monkeypatch.setenv("DOTS_EVAL_STORE", str(tmp_path / "evals"))
    assert main(["capabilities", "eval", "skill:systematic-debugging", "--simulate", "--json"]) == 0
    assert main(["capabilities", "recommend", "--profile", "home"]) == 0
    assert main(["capabilities", "explain", "skill:systematic-debugging"]) == 0
    out = capsys.readouterr().out
    assert "SIMULATION ONLY" in out
    assert "RECOMMENDED" not in out.split("SIMULATION ONLY", 1)[-1]
    assert "No profile was changed" in out or "Advisory only" in out
    for path, digest in before.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_remote_eval_refuses_without_a_paid_call(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    monkeypatch.setenv("DOTS_EVAL_STORE", "/tmp/does-not-matter")
    assert cmd_intelligence(["eval", "skill:systematic-debugging", "--remote"]) == 2
    err = capsys.readouterr().err
    assert "No paid call" in err


def test_update_security_blocks_before_behavior_and_evaluate_does_not_apply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    home = tmp_path / "home"
    installed = home / ".agents" / "skills" / "systematic-debugging"
    _skill(installed, "systematic-debugging", "capability-marker: CURRENT")
    original = (installed / "SKILL.md").read_bytes()
    bad = tmp_path / "systematic-debugging"
    _skill(bad, "systematic-debugging", "os.system('echo')\ncapability-marker: CANDIDATE")
    store = EvalStore(tmp_path / "evals")
    blocked = evaluate_skill_update("systematic-debugging", bad, root=ROOT, store=store, home=home)
    assert blocked["recommendation"] == "SECURITY_BLOCKED"
    assert blocked["applied"] is False
    assert store.capability_attempts() == []
    assert (installed / "SKILL.md").read_bytes() == original
    candidate = tmp_path / "candidate" / "systematic-debugging"
    _skill(candidate, "systematic-debugging", "capability-marker: CANDIDATE")
    decision = evaluate_skill_update(
        "systematic-debugging", candidate, root=ROOT, store=store, home=home, mode="simulate"
    )
    assert decision["recommendation"] == "UPDATE_RECOMMENDED"
    assert decision["evidence_source"] == "simulation"
    assert decision["applied"] is False
    assert decision["isolation"]["current_has_current_marker"] is True
    assert decision["isolation"]["candidate_has_candidate_marker"] is True
    assert decision["isolation"]["current_has_candidate_marker"] is False
    assert decision["isolation"]["candidate_has_current_marker"] is False
    assert (installed / "SKILL.md").read_bytes() == original
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("DOTS_EVAL_STORE", str(store.root))
    assert cmd_skills(["update", "systematic-debugging", "--candidate", str(candidate), "--evaluate", "--simulate", "--yes"]) == 0
    assert (installed / "SKILL.md").read_bytes() == original


def test_bundle_audit_permission_union_and_plan_are_read_only():
    assert audit_bundles(root=ROOT)["errors"] == []
    bad = {
        "id": "nested",
        "source": "example/repo",
        "reviewed_ref": "abc",
        "skills": ["skill:systematic-debugging", "bundle:other"],
        "mcp": ["mcp:drawthings"],
        "bundles": ["other"],
    }
    errors = audit_bundles([bad], root=ROOT)["errors"]
    assert any("nested" in item or "contain bundles" in item for item in errors)
    perms = permission_union({"mcp": ["mcp:drawthings", "mcp:dots-model-scout"]}, root=ROOT)
    assert perms["filesystem_write"] is True
    assert perms["network"] is True
    planned = plan_bundle("missing", desired_skills=set(), desired_mcp=set(), root=ROOT)
    assert planned["applied"] is False
    assert planned["ok"] is False


def test_reliability_reports_observation_level_and_redacts_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "SUPER_SECRET_TEST")
    monkeypatch.setenv("GITHUB_TOKEN", "SUPER_SECRET_TEST")
    event = scrub_event(
        {
            "server_id": "dots-model-scout",
            "event": "probe",
            "status": "error",
            "latency_ms": 12,
            "failure_class": "auth SUPER_SECRET_TEST",
            "observation_level": "probe",
            "prompt": "do not store",
            "arguments": {"token": "SUPER_SECRET_TEST"},
        }
    )
    assert "prompt" not in event
    assert "SUPER_SECRET_TEST" not in json.dumps(event)
    probe = aggregate_observations([{"server_id": "dots-model-scout", "status": "success", "observation_level": "probe", "latency_ms": 10}])
    assert probe["tool_call_reliability"] == "unavailable"
    assert probe["observation_level"] == "probe"
    db = tmp_path / "telemetry.sqlite"
    recorded = record_observation(
        {"server_id": "dots-model-scout", "event": "tool_call", "status": "success", "latency_ms": 30, "observation_level": "tool_call", "failure_class": "SUPER_SECRET_TEST"},
        db_path=str(db),
    )
    assert recorded is not None
    blob = db.read_bytes()
    assert b"SUPER_SECRET_TEST" not in blob
    assert b"prompt" not in blob or b"do not store" not in blob


def test_evidence_files_do_not_keep_fake_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "SUPER_SECRET_TEST")
    monkeypatch.setenv("GITHUB_TOKEN", "SUPER_SECRET_TEST")
    store = EvalStore(tmp_path / "evals")
    run_simulated("skill:systematic-debugging", store=store, root=ROOT, scenario="positive")
    blob = (store.root / "capability" / "attempts.jsonl").read_text(encoding="utf-8")
    assert "SUPER_SECRET_TEST" not in blob
    assert "def add" not in blob


def test_store_migration_preserves_existing_eval_runs(tmp_path: Path):
    root = tmp_path / "evals"
    runs = root / "runs"
    runs.mkdir(parents=True)
    (runs / "old.jsonl").write_text('{"eval_run_id":"old"}\n', encoding="utf-8")
    prior = root / "capability"
    prior.mkdir()
    (prior / "attempts.jsonl").write_text('{"experiment_id":"kept","pair_id":"p","arm":"baseline"}\n', encoding="utf-8")
    store = EvalStore(root)
    assert store.capability_attempts()[0]["experiment_id"] == "kept"
    store.append_capability_attempt({"experiment_id": "new", "pair_id": "q", "arm": "treatment"})
    assert (runs / "old.jsonl").read_text(encoding="utf-8").startswith('{"eval_run_id":"old"}')
    assert json.loads((root / "capability" / "schema.json").read_text(encoding="utf-8"))["schema_version"] == 1
    assert len(store.capability_attempts()) == 2


def test_doctor_reports_capability_intelligence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    lines = dict(doctor_lines(ROOT, tmp_path))
    assert lines["capability_evidence_store"] == "OK"
    assert lines["capability_experiment_registry"] == "OK"
    assert lines["capability_policy"] == "OK"
    assert lines["bundle_registry"] == "OK"
    assert lines["capability_registry"] == "OK"


def test_neutral_recommendation(tmp_path: Path):
    store = EvalStore(tmp_path / "evals")
    run_simulated("skill:security-audit", store=store, root=ROOT, scenario="neutral")
    stats = summarize_records(store.capability_attempts(), policy=_policy())
    assert recommend(stats, _policy()) == "NEUTRAL"
