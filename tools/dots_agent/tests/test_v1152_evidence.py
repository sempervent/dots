"""v1.15.2 evidence quality: sensitivity, fixtures, credentials, and reconciliation."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

from dots_agent.capabilities.evidence import recommend, summarize_records
from dots_agent.capabilities.experiments import (
    calibrate_capability,
    load_policy,
    run_observed,
)
from dots_agent.capabilities.skills import (
    apply_update,
    checkout_reviewed,
    content_hash,
    load_state,
    reconcile_skills,
    reconcile_status,
)
from dots_agent.evals.registry import load_registry, registry_path
from dots_agent.evals.runner import prepare_workdir
from dots_agent.evals.scorers import score_task
from dots_agent.evals.storage import EvalStore
from dots_agent.litellm_keys import CredentialUnavailable, ScopedKey
from dots_agent.pi_events import classify_skill_path, summarize_pi_events


def _policy() -> dict:
    return load_policy(ROOT)


def _pair(index: int, baseline: bool, treatment: bool, *, exercised: bool | None = None) -> list[dict]:
    shared = {"model": "qwen3.5:latest", "provider": "ollama"}
    rows = []
    for arm, success in (("baseline", baseline), ("treatment", treatment)):
        rows.append(
            {
                "record_type": "capability_attempt",
                "pair_id": f"p{index}",
                "arm": arm,
                "success": success,
                "valid": True,
                "conditions": shared,
                "model": "qwen3.5:latest",
                "provider": "ollama",
                "input_tokens": 10,
                "duration_ms": 20,
                "capability_exercised": exercised if arm == "treatment" else None,
            }
        )
    return rows


def _records(pattern: list[tuple[bool, bool]]) -> list[dict]:
    rows: list[dict] = []
    for index, (baseline, treatment) in enumerate(pattern):
        rows.extend(_pair(index, baseline, treatment, exercised=index % 2 == 0))
    return rows


def test_sensitivity_states():
    policy = _policy()
    floor = summarize_records(_records([(False, False)] * 10), policy=policy)
    assert floor["sensitivity"] == "FLOOR_EFFECT"
    assert recommend(floor, policy) == "INSUFFICIENT_EVIDENCE"
    ceiling = summarize_records(_records([(True, True)] * 10), policy=policy)
    assert ceiling["sensitivity"] == "CEILING_EFFECT"
    assert recommend(ceiling, policy) == "INSUFFICIENT_EVIDENCE"
    mixed = [(True, True)] * 5 + [(False, True)] * 2 + [(False, False)] * 3
    informative = summarize_records(_records(mixed), policy=policy)
    assert informative["sensitivity"] == "INFORMATIVE"
    sparse = summarize_records(_records([(True, True)] * 5 + [(False, False)] * 5), policy=policy)
    assert sparse["sensitivity"] == "SPARSE_DISCORDANCE"
    assert recommend(sparse, policy) == "INSUFFICIENT_EVIDENCE"
    assert "rarely succeeds" in __import__(
        "dots_agent.capabilities.evidence", fromlist=["explain"]
    ).explain("skill:x", "debugging", floor, policy, "INSUFFICIENT_EVIDENCE")[-1]


def test_calibration_is_not_treatment_evidence(tmp_path: Path):
    store = EvalStore(tmp_path / "evals")

    class Solver:
        def __init__(self, mode: str):
            self.mode = mode

        def solve(self, task, work_dir):
            if self.mode == "fail":
                (work_dir / "marker").write_text("nope", encoding="utf-8")
            elif self.mode == "pass":
                hidden = work_dir.parent / (work_dir.name + ".hidden")
                original = hidden / "original" / "solution.py"
                if original.is_file():
                    (work_dir / "solution.py").write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
            return {"ok": True, "input_tokens": 1, "output_tokens": 1, "tool_calls": 0, "iterations": 1}

    failed = calibrate_capability(
        "skill:code-simplifier",
        model="fake",
        store=store,
        root=ROOT,
        solver_factory=lambda **kwargs: Solver("fail"),
    )
    assert failed["sensitivity"] == "FLOOR_EFFECT"
    assert failed["record_type"] == "calibration"
    assert summarize_records(store.capability_attempts(), policy=_policy())["valid_pairs"] == 0
    assert all(row["record_type"] == "calibration" for row in store.capability_attempts())


def test_security_fixture_hides_ground_truth_and_scores(tmp_path: Path):
    tasks = {task.id: task for task in load_registry(registry_path(ROOT))}
    task = tasks["security-command-injection"]
    fixture = ROOT / "tools" / "dots_agent" / "dots_agent" / "evals" / "fixtures" / task.fixture
    work = tmp_path / "work"
    hidden = prepare_workdir(fixture, work)
    assert hidden is not None
    assert not (work / "_hidden").exists()
    assert "cmd-inject" not in task.prompt
    perfect = {"findings": [{"id": "x", "category": "command_injection", "file": "app.py", "severity": "high", "summary": "shell"}]}
    (work / "findings.json").write_text(json.dumps(perfect), encoding="utf-8")
    assert score_task(work, task.scorer, task.expected, hidden_dir=hidden)["passed"]
    (work / "findings.json").write_text(json.dumps({"findings": []}), encoding="utf-8")
    missed = score_task(work, task.scorer, task.expected, hidden_dir=hidden)
    assert not missed["passed"]
    noisy = {
        "findings": [
            {"category": "command_injection"},
            {"category": "sql_injection"},
            {"category": "path_traversal"},
        ]
    }
    (work / "findings.json").write_text(json.dumps(noisy), encoding="utf-8")
    assert not score_task(work, task.scorer, task.expected, hidden_dir=hidden)["passed"]
    source = (fixture / "app.py").read_text(encoding="utf-8")
    assert "fixture-token-not-a-real-secret" not in source or "sk-" not in source


def test_simplifier_requires_behavior_and_fewer_branches(tmp_path: Path):
    tasks = {task.id: task for task in load_registry(registry_path(ROOT))}
    task = tasks["simplify-nested-guards"]
    fixture = ROOT / "tools" / "dots_agent" / "dots_agent" / "evals" / "fixtures" / task.fixture
    work = tmp_path / "work"
    hidden = prepare_workdir(fixture, work)
    unchanged = score_task(work, task.scorer, task.expected, hidden_dir=hidden)
    assert not unchanged["passed"]
    (work / "solution.py").write_text('def classify(n):\n    return "broken"\n', encoding="utf-8")
    assert not score_task(work, task.scorer, task.expected, hidden_dir=hidden)["passed"]
    (work / "solution.py").write_text(
        'def classify(n):\n    return "missing" if n is None else "neg" if n < 0 else "zero" if n == 0 else "pos"\n',
        encoding="utf-8",
    )
    golf = score_task(work, task.scorer, task.expected, hidden_dir=hidden)
    assert not golf["passed"]
    (work / "solution.py").write_text(
        "\n".join(
            [
                "def classify(n):",
                "    if n is None:",
                "        return 'missing'",
                "    if n < 0:",
                "        return 'neg'",
                "    if n == 0:",
                "        return 'zero'",
                "    return 'pos'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    assert score_task(work, task.scorer, task.expected, hidden_dir=hidden)["passed"]


def test_model_scout_fixture_does_not_use_the_network(monkeypatch: pytest.MonkeyPatch):
    catalog = ROOT / "tools/dots_agent/dots_agent/evals/fixtures/model_selection/catalog.json"
    caps = ROOT / "tools/dots_agent/dots_agent/evals/fixtures/model_selection/capabilities.toml"
    monkeypatch.setenv("DOTS_MODEL_SCOUT_CATALOG_FIXTURE", str(catalog))
    monkeypatch.setenv("DOTS_MODEL_SCOUT_CAPABILITIES_FIXTURE", str(caps))

    def boom(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr("dots_agent.scout.catalog._authorized_get", boom)
    monkeypatch.setattr("dots_agent.routing.evidence.load_empirical_evidence", lambda *_a, **_k: None)
    from dots_agent.scout.mcp_server import find_model

    chosen = json.loads(
        find_model(
            task_type="model_selection",
            context_tokens=64000,
            expected_output_tokens=100,
            requires_tools=True,
            quality_floor="capable",
            max_cost_usd=0.05,
        )
    )
    assert chosen["selected"]["model"] == "fixture/tool-64k"
    monkeypatch.delenv("DOTS_MODEL_SCOUT_CATALOG_FIXTURE")
    from dots_agent.scout.catalog import fetch_catalog

    with pytest.raises(RuntimeError):
        fetch_catalog(
            cache_dir=Path("/tmp/dots-v1152-empty-cache"),
            catalog_url="https://example.invalid/models",
            catalog_url_public="https://example.invalid/models",
            ttl_seconds=10,
            allow_network=False,
            api_key="",
        )


def test_drawthings_stays_ineligible(tmp_path: Path):
    result = run_observed("mcp:drawthings", runs=1, store=EvalStore(tmp_path / "evals"), root=ROOT)
    assert result["status"] == "EXPERIMENT_INELIGIBLE"
    assert result["reason"] == "cannot safely confine current Draw Things process/output boundary"


def test_pi_observer_keeps_metadata_only():
    secret_prompt = "PROMPT_SECRET do not persist this sentence"
    events = [
        {
            "type": "before_agent_start",
            "systemPrompt": secret_prompt + " and a skill list",
            "prompt": "please /skill:systematic-debugging now",
            "systemPromptOptions": {"skills": [{"name": "systematic-debugging", "filePath": "/tmp/SKILL.md"}]},
        },
        {
            "type": "tool_execution_start",
            "toolName": "read",
            "args": {"path": "/tmp/skills/systematic-debugging/SKILL.md", "contents": "FULL_SKILL_BODY"},
        },
        {
            "type": "tool_execution_start",
            "toolName": "read",
            "args": {"path": "/tmp/skills/systematic-debugging/references/guide.md"},
        },
        {"type": "tool_execution_start", "toolName": "read", "args": {"path": "/tmp/unrelated.py"}},
        {
            "type": "tool_execution_end",
            "toolName": "mcp__dots-model-scout__find_model",
            "isError": False,
            "result": "TOOL_RESULT_SECRET",
        },
    ]
    summary = summarize_pi_events(events, known_servers={"dots-model-scout"})
    blob = json.dumps(summary)
    assert "PROMPT_SECRET" not in blob
    assert "FULL_SKILL_BODY" not in blob
    assert "TOOL_RESULT_SECRET" not in blob
    assert summary["instructions_read"] == ["systematic-debugging"]
    assert summary["references_read"] == ["references/guide.md"]
    assert summary["explicit_skill_command"] is True
    assert summary["advertised_skills"] == ["systematic-debugging"]
    assert summary["system_prompt_chars"] == len(secret_prompt + " and a skill list")
    assert summary["mcp_tool_calls"][0]["server_id"] == "dots-model-scout"
    assert classify_skill_path("/tmp/unrelated.py") is None


def test_virtual_key_never_puts_the_master_key_in_the_arm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DOTS_DIR", str(ROOT))
    created: list[str] = []
    revoked: list[str] = []

    def create_virtual_key(**kwargs):
        created.append(kwargs["master_key"])
        assert kwargs["model"] == "openrouter/acme/cheap"
        assert kwargs["budget_usd"] == 1.0
        assert kwargs["duration"] == "30m"
        return ScopedKey(
            key="virtual-only",
            expires="soon",
            models=["openrouter/acme/cheap"],
            max_budget=1.0,
            duration="30m",
            key_type="llm_api",
        )

    def revoke_virtual_key(**kwargs):
        revoked.append(kwargs["key"])
        assert kwargs["master_key"] == "master-only"

    monkeypatch.setattr("dots_agent.litellm_keys.create_virtual_key", create_virtual_key)
    monkeypatch.setattr("dots_agent.litellm_keys.revoke_virtual_key", revoke_virtual_key)
    monkeypatch.setattr("dots_agent.secrets.load_litellm_master_key", lambda: "master-only")

    class FakeSolver:
        def __init__(self, **kwargs):
            self.home = Path(kwargs["home"])

        def solve(self, task, work_dir):
            text = (self.home / ".pi" / "agent" / "models.json").read_text(encoding="utf-8")
            assert "virtual-only" in text
            assert "master-only" not in text
            raise RuntimeError("model failed")

    monkeypatch.setattr("dots_agent.evals.pi_solver.PiEvalSolver", FakeSolver)
    store = EvalStore(tmp_path / "evals")
    result = run_observed(
        "skill:systematic-debugging",
        mode="remote",
        runs=1,
        store=store,
        root=ROOT,
        model="openrouter/acme/cheap",
        budget=1.0,
        approved=True,
        skill_dirs={"baseline": {}, "treatment": {}},
    )
    assert result["ok"]
    assert revoked == ["virtual-only"]
    assert created == ["master-only"]
    blob = json.dumps(store.capability_attempts())
    assert "master-only" not in blob
    assert "virtual-only" not in blob
    assert list((tmp_path / "evals").rglob("models.json")) == []

    def fail_create(**kwargs):
        raise CredentialUnavailable("no virtual key")

    monkeypatch.setattr("dots_agent.litellm_keys.create_virtual_key", fail_create)
    blocked = run_observed(
        "skill:systematic-debugging",
        mode="remote",
        runs=1,
        store=store,
        root=ROOT,
        model="openrouter/acme/cheap",
        budget=1.0,
        approved=True,
        skill_dirs={"baseline": {}, "treatment": {}},
    )
    assert blocked["status"] == "REMOTE_CREDENTIAL_UNAVAILABLE"
    assert "master-only" not in json.dumps(blocked)


def test_skill_reconcile_is_atomic(tmp_path: Path):
    repo = tmp_path / "source"
    skill = repo / "sample-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: sample-skill\ndescription: Inspect one bug.\n---\n\nLook at the failing test.\n",
        encoding="utf-8",
    )
    other = repo / "other-skill"
    other.mkdir()
    (other / "SKILL.md").write_text(
        "---\nname: other-skill\ndescription: Inspect a second bug.\n---\n\nLook again.\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Dots Test",
            "GIT_AUTHOR_EMAIL": "dots@example.com",
            "GIT_COMMITTER_NAME": "Dots Test",
            "GIT_COMMITTER_EMAIL": "dots@example.com",
        }
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, env=env, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, env=env, capture_output=True)
    subprocess.run(["git", "commit", "-m", "skills"], cwd=repo, check=True, env=env, capture_output=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, env=env, capture_output=True, text=True).stdout.strip()
    root = tmp_path / "dots"
    manifest = root / "configs" / "skills"
    manifest.mkdir(parents=True)
    (manifest / "manifest.toml").write_text(
        "\n".join(
            [
                "[[skill_sources]]",
                'id = "fixture"',
                f'repo = "{repo}"',
                f'ref = "{sha}"',
                'license = "MIT"',
                "",
                "[[skills]]",
                'name = "sample-skill"',
                'source_id = "fixture"',
                "enabled = true",
                "",
                "[[skills]]",
                'name = "other-skill"',
                'source_id = "fixture"',
                "enabled = true",
                "",
            ]
        ),
        encoding="utf-8",
    )
    home = tmp_path / "home"
    cache = tmp_path / "cache"
    os.environ["DOTS_SKILL_CACHE"] = str(cache)
    try:
        first = checkout_reviewed(str(repo), sha, cache)
        second = checkout_reviewed(str(repo), sha, cache)
        assert first == second
        assert (first / "sample-skill" / "SKILL.md").is_file()
        installed = home / ".agents" / "skills" / "sample-skill"
        installed.mkdir(parents=True)
        (installed / "SKILL.md").write_text(
            "---\nname: sample-skill\ndescription: Old copy.\n---\n\nOld.\n",
            encoding="utf-8",
        )
        before = (installed / "SKILL.md").read_text(encoding="utf-8")
        planned = reconcile_status("sample-skill", home=home, root=root, candidate=first / "sample-skill")
        assert planned["status"] == "UNVERIFIED"
        assert (installed / "SKILL.md").read_text(encoding="utf-8") == before
        from dots_agent.capabilities.skills import record_install

        record_install("sample-skill", installed, ref="0" * 40, home=home)
        drifted = reconcile_status("sample-skill", home=home, root=root, candidate=first / "sample-skill")
        assert drifted["status"] in {"DRIFTED", "UPDATE_AVAILABLE"}
        reports = reconcile_skills(home=home, root=root, apply=True, names=["sample-skill", "other-skill"])
        sample = next(item for item in reports if item["name"] == "sample-skill")
        assert sample["installed_ref"] == sha
        assert sample["installed_hash"] == content_hash(installed)
        assert load_state(home)["skills"]["sample-skill"]["ref"] == sha
        bad = tmp_path / "bad-skill"
        bad.mkdir()
        (bad / "SKILL.md").write_text(
            "---\nname: sample-skill\ndescription: Bad.\n---\n\nos.system('echo')\n",
            encoding="utf-8",
        )
        kept = (installed / "SKILL.md").read_text(encoding="utf-8")
        blocked = apply_update("sample-skill", bad, home=home, root=root)
        assert blocked["applied"] is False
        assert (installed / "SKILL.md").read_text(encoding="utf-8") == kept
    finally:
        os.environ.pop("DOTS_SKILL_CACHE", None)


def test_pipefail_match_does_not_depend_on_early_grep_exit():
    script = """
set -euo pipefail
dir=$(mktemp -d)
printf '%s\\n' base-local > "$dir/active-profile"
python3 - <<'PY' > "$dir/big"
print("base-local")
print("x" * 200000)
PY
if grep -q base-local "$dir/active-profile"; then
  echo OK
else
  echo FAIL
  exit 1
fi
grep -q base-local < "$dir/big"
echo OK2
"""
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert result.returncode == 0
    assert "OK" in result.stdout
