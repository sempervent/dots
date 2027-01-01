"""Live solver plumbing uses a fake Pi. No model and no paid call."""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "agent_telemetry"))

from dots_agent.capabilities.cli import cmd_intelligence
from dots_agent.capabilities.evidence import (
    recommend,
    select_evidence,
    summarize_records,
)
from dots_agent.capabilities.experiments import (
    load_policy,
    run_observed,
    skill_fingerprint,
)
from dots_agent.capabilities.inventory import _skill_footprint, measured_token_delta
from dots_agent.capabilities.reliability import record_observation
from dots_agent.capabilities.skills import manifest_errors
from dots_agent.evals.pi_solver import PiEvalSolver
from dots_agent.evals.registry import EvalTask
from dots_agent.evals.storage import EvalStore
from dots_agent.pi_events import summarize_pi_events
from dots_agent.providers import LocalProvider


def _task() -> EvalTask:
    return EvalTask(
        id="toy",
        task_class="coding",
        language="python",
        difficulty="basic",
        timeout_seconds=30,
        max_output_tokens=100,
        sandbox=True,
        suites=("smoke",),
        fixture="coding/python-add-function",
        prompt="Add the requested function.",
        prerequisites=(),
        scorer={"type": "filesystem"},
        expected={"answer": "hidden-answer"},
        tags=(),
    )


def _fake_pi(path: Path) -> None:
    path.write_text(
        """#!/usr/bin/env python3
import json, sys
from pathlib import Path
raw = sys.stdin.readline()
cmd = json.loads(raw)
Path("received-prompt.txt").write_text(cmd.get("message") or "")
Path("solved.txt").write_text("done\\n")
rid = cmd.get("id")

def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

emit({"type": "response", "id": rid, "command": "prompt", "success": True, "data": {}})
sys.stdout.write("not-json\\n")
sys.stdout.flush()
emit({"type": "message_end", "message": {"role": "assistant", "usage": {"input": 11, "output": 3, "totalTokens": 14}, "content": "SUPER_SECRET_TEST"}})
emit({"type": "tool_execution_end", "toolName": "mcp__docs__search", "isError": False, "durationMs": 8, "args": {"token": "SUPER_SECRET_TEST"}, "result": "SUPER_SECRET_TEST"})
emit({"type": "unknown_future_event", "payload": "SUPER_SECRET_TEST"})
emit({"type": "turn_end", "turnIndex": 0})
emit({"type": "agent_settled", "aborted": False})
""",
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_event_summary_keeps_metrics_and_drops_payloads():
    summary = summarize_pi_events(
        [
            {"type": "message_end", "message": {"usage": {"input": 4, "output": 2, "totalTokens": 6}}},
            {"type": "tool_execution_end", "toolName": "mcp__my_server__tool", "isError": False, "durationMs": 3, "args": {"x": 1}, "result": "secret"},
            {"type": "skill_loaded", "name": "systematic-debugging"},
            "not-a-dict",
            {"type": "agent_settled", "aborted": False},
        ]
    )
    assert summary["input_tokens"] == 4
    assert summary["output_tokens"] == 2
    assert summary["tool_calls"] == 1
    assert summary["skills_loaded"] == ["systematic-debugging"]
    assert summary["skills_invoked"] is None
    assert summary["mcp_tool_calls"][0]["server_id"] == "unknown"
    assert summary["mcp_tool_calls"][0]["observation_level"] == "tool"
    blob = json.dumps(summary)
    assert "secret" not in blob
    assert "malformed event" in summary["diagnostics"]


def test_fake_pi_solver_scores_files_and_ignores_secrets(tmp_path: Path):
    fake = tmp_path / "pi"
    _fake_pi(fake)
    home = tmp_path / "home"
    work = tmp_path / "work"
    work.mkdir()
    (work / "_oracle").mkdir()
    (work / "_oracle" / "answer.txt").write_text("hidden-answer", encoding="utf-8")
    solver = PiEvalSolver(
        provider="ollama",
        model="fake",
        home=home,
        pi_bin=str(fake),
        require_sandbox=False,
        known_servers=set(),
        real_home=tmp_path / "real",
    )
    result = solver.solve(_task(), work)
    assert result["input_tokens"] == 11
    assert result["output_tokens"] == 3
    assert result["tool_calls"] == 1
    assert result["iterations"] == 1
    assert result["evidence_source"] == "observed"
    assert (work / "solved.txt").is_file()
    assert not (work / "_oracle").exists()
    prompt = (work / "received-prompt.txt").read_text(encoding="utf-8")
    assert "hidden-answer" not in prompt
    assert "baseline" not in prompt.lower()
    assert "SUPER_SECRET_TEST" not in json.dumps(result)
    assert (home / ".pi" / "agent" / "sandbox.json").is_file()
    calls = result
    assert "args" not in json.dumps(calls)


def test_local_unavailable_does_not_simulate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "dots_agent.providers.detect_local",
        lambda *args, **kwargs: LocalProvider("ollama", "http://127.0.0.1:11434", "", False, "provider unreachable"),
    )
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    store = EvalStore(tmp_path / "evals")
    result = run_observed("skill:systematic-debugging", runs=1, store=store, root=ROOT)
    assert result["status"] == "LOCAL_EVALUATION_UNAVAILABLE"
    assert result["provider"] == "ollama"
    assert "11434" in result["endpoint"]
    assert store.capability_attempts() == []


def test_remote_gates_and_mocked_settlement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    store = EvalStore(tmp_path / "evals")

    class Solver:
        def solve(self, task, work_dir):
            return {"ok": True, "input_tokens": 5, "output_tokens": 1, "actual_cost_usd": 0.01, "tool_calls": 0, "iterations": 1}

    refused = run_observed("skill:systematic-debugging", mode="remote", runs=1, store=store, root=ROOT, model="openrouter/acme/cheap")
    assert refused["status"] == "REFUSED"
    assert store.capability_attempts() == []
    unbound = run_observed(
        "skill:systematic-debugging",
        mode="remote",
        runs=5,
        store=store,
        root=ROOT,
        model="openrouter/acme/cheap",
        budget=0.05,
        approved=True,
        solver_factory=lambda **kwargs: Solver(),
    )
    assert unbound["status"] == "REFUSED"
    settled = run_observed(
        "skill:systematic-debugging",
        mode="remote",
        runs=1,
        store=store,
        root=ROOT,
        model="openrouter/acme/cheap",
        budget=0.05,
        approved=True,
        solver_factory=lambda **kwargs: Solver(),
        skill_dirs={"baseline": {}, "treatment": {}},
    )
    assert settled["status"] in {"INCOMPLETE", "COMPLETE", "INCOMPLETE_BUDGET"}
    rows = store.capability_attempts()
    assert rows
    assert all(row["evidence_source"] == "observed" for row in rows)
    blob = json.dumps(rows)
    assert "OPENROUTER" not in blob
    assert "sk-" not in blob


def test_observed_pairs_isolate_homes_and_skills(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    skill = tmp_path / "systematic-debugging"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: systematic-debugging\ndescription: fixture\n---\n\nbody\n", encoding="utf-8")
    seen: list[tuple[str, set[str]]] = []

    class Solver:
        def __init__(self, home: Path, skills: dict):
            self.home = home
            self.skills = skills

        def solve(self, task, work_dir):
            seen.append((self.home.parent.name, set(self.skills)))
            return {"ok": True, "input_tokens": 30 if self.skills else 10, "output_tokens": 2, "tool_calls": 0, "iterations": 1}

    store = EvalStore(tmp_path / "evals")
    result = run_observed(
        "skill:systematic-debugging",
        runs=1,
        store=store,
        root=ROOT,
        solver_factory=lambda home, skills, **kwargs: Solver(home, skills),
        skill_dirs={"baseline": {}, "treatment": {"systematic-debugging": skill}},
    )
    assert result["evidence_source"] == "observed"
    homes = {row[0] for row in seen}
    assert homes == {"baseline", "treatment"}
    projected = {frozenset(skills) for _home, skills in seen}
    assert projected == {frozenset(), frozenset({"systematic-debugging"})}
    rows = store.capability_attempts()
    assert {row["arm"] for row in rows} == {"baseline", "treatment"}
    assert all(row["skill_observation"]["invocation"] == "unknown" for row in rows)
    treatment = next(row for row in rows if row["arm"] == "treatment")
    assert treatment["skill_observation"]["presentation"] == "provided"
    stats = summarize_records(select_evidence(rows, "observed"), policy=load_policy(ROOT))
    assert stats["median_input_token_delta"] == 20


def test_simulation_does_not_override_observed_recommendation(tmp_path: Path):
    observed = []
    for index in range(5):
        pair = f"p{index}"
        for arm, tokens, success in (("baseline", 10, False), ("treatment", 12, True)):
            observed.append(
                {
                    "pair_id": pair,
                    "arm": arm,
                    "success": success,
                    "valid": True,
                    "input_tokens": tokens,
                    "duration_ms": 10,
                    "estimated_cost_usd": 0,
                    "tool_calls": 1,
                    "conditions": {"model": "m"},
                    "evidence_source": "observed",
                    "execution_mode": "local",
                }
            )
    simulated = [{**row, "evidence_source": "simulation", "execution_mode": "simulate", "success": False} for row in observed]
    policy = load_policy(ROOT)
    assert recommend(summarize_records(select_evidence(observed + simulated, "observed"), policy=policy), policy) == "RECOMMENDED"
    assert recommend(summarize_records(select_evidence(simulated, "observed"), policy=policy), policy) == "INSUFFICIENT_EVIDENCE"


def test_telemetry_autopath_and_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db = tmp_path / "telemetry.sqlite"
    config = tmp_path / "telemetry.toml"
    config.write_text(
        f"enabled = true\n\n[sqlite]\npath = {str(db)!r}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DOTS_TELEMETRY", "1")
    monkeypatch.setenv("DOTS_TELEMETRY_CONFIG", str(config))
    monkeypatch.delenv("DOTS_TELEMETRY_DB", raising=False)
    recorded = record_observation(
        {"server_id": "dots-model-scout", "event": "tool_call", "status": "success", "latency_ms": 4, "observation_level": "tool_call", "failure_class": "SUPER_SECRET_TEST"}
    )
    assert recorded is not None
    assert db.is_file()
    assert b"SUPER_SECRET_TEST" not in db.read_bytes()
    monkeypatch.setenv("DOTS_TELEMETRY", "0")
    other = tmp_path / "other.sqlite"
    config.write_text(f"enabled = false\n\n[sqlite]\npath = {str(other)!r}\n", encoding="utf-8")
    assert record_observation({"server_id": "dots-model-scout", "event": "probe", "status": "success", "observation_level": "probe"}) is None
    assert not other.exists()


def test_token_methods_are_labeled(tmp_path: Path):
    home = tmp_path / "home"
    skill = home / ".agents" / "skills" / "example"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: example\ndescription: x\n---\n\n" + ("word " * 40), encoding="utf-8")
    footprint = _skill_footprint("example", home)
    assert footprint["static"]["method"] == "bytes_div_4_estimate"
    assert footprint["measured"] is None
    records = [
        {"capability_id": "skill:example", "pair_id": "p", "arm": "baseline", "valid": True, "success": True, "input_tokens": 100, "evidence_source": "observed", "conditions": {"model": "qwen"}, "model": "qwen"},
        {"capability_id": "skill:example", "pair_id": "p", "arm": "treatment", "valid": True, "success": True, "input_tokens": 140, "evidence_source": "observed", "conditions": {"model": "qwen"}, "model": "qwen"},
    ]
    measured = measured_token_delta(records, "skill:example", root=ROOT)
    assert measured is not None
    assert measured["method"] == "paired_model_usage"
    assert measured["median_input_token_delta"] == 40


def test_source_pins_and_installed_ref_stay_distinct():
    errors = manifest_errors(ROOT)
    assert not any("no reviewed source ref" in item for item in errors)
    fingerprint = skill_fingerprint("systematic-debugging", root=ROOT, content=ROOT / "configs")
    assert fingerprint["reviewed_ref"]
    assert fingerprint["source_repo"] == "magnus919/agent-skills"
    assert fingerprint["installed_ref"] is None
    assert fingerprint["installed_ref"] != fingerprint["reviewed_ref"]


def test_remote_cli_requires_model_budget_and_consent(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    monkeypatch.setenv("DOTS_EVAL_STORE", "/tmp/dots-eval-does-not-matter")
    assert cmd_intelligence(["eval", "skill:systematic-debugging", "--remote", "--budget", "0.25", "--yes"]) == 2
    assert cmd_intelligence(["eval", "skill:systematic-debugging", "--remote", "--model", "openrouter/acme/cheap", "--yes"]) == 2
    assert cmd_intelligence(["eval", "skill:systematic-debugging", "--remote", "--model", "openrouter/acme/cheap", "--budget", "0.25"]) == 2
    err = capsys.readouterr().err
    assert "No paid call was made." in err
    assert "OPENROUTER_API_KEY" not in err
