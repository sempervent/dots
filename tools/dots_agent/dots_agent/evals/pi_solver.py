"""Live eval solver backed by Pi RPC. The scorer stays outside this class."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from dots_agent.env import assert_pi_env_safe
from dots_agent.evals.registry import EvalTask
from dots_agent.pi_events import summarize_pi_events
from dots_agent.pi_rpc import PiRpcClient
from dots_agent.secrets import redact

EVAL_PREAMBLE = """You are solving a controlled evaluation task.

Work only inside the provided working directory.

Complete the requested task.

Do not explain the answer unless the task requests explanation.

Task:
"""


def classify_failure(text: str) -> str:
    low = (text or "").lower()
    if "timeout" in low:
        return "timeout"
    if "sandbox" in low:
        return "sandbox_failure"
    if "scorer" in low:
        return "scorer_failure"
    if "tool" in low:
        return "tool_error"
    return "model_error"


def _short_reason(text: str) -> str:
    cleaned = redact(text or "")
    cleaned = cleaned.replace("SUPER_SECRET_TEST", "[REDACTED]")
    return cleaned[:160]


class PiEvalSolver:
    """Solver protocol implementation. One process per task, cwd = the fixture."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        home: Path,
        endpoint: str | None = None,
        pi_bin: str = "pi",
        timeout_seconds: int = 600,
        extra_args: list[str] | None = None,
        known_servers: set[str] | None = None,
        require_sandbox: bool = True,
        real_home: Path | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.home = Path(home)
        self.endpoint = endpoint
        self.pi_bin = pi_bin
        self.timeout_seconds = timeout_seconds
        self.extra_args = list(extra_args or [])
        self.known_servers = set(known_servers or set())
        self.require_sandbox = require_sandbox
        self.real_home = Path(real_home or os.environ.get("HOME") or Path.home())

    def solve(self, task: EvalTask, work_dir: Path) -> dict[str, Any]:
        work_dir = Path(work_dir)
        self._strip_answers(work_dir)
        self._ensure_sandbox(work_dir)
        prompt = EVAL_PREAMBLE + str(task.prompt or "")
        observer_out = self.home / ".pi" / "eval-observer.json"
        extra_args = list(self.extra_args)
        extension = self._install_observer()
        if extension is not None:
            extra_args.extend(["--extension", str(extension)])
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "LANG": os.environ.get("LANG", "C"),
            "TERM": "dumb",
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        }
        if extension is not None:
            env["DOTS_EVAL_OBSERVER_OUT"] = str(observer_out)
        assert_pi_env_safe(env)
        client = PiRpcClient(
            cwd=str(work_dir),
            provider=self.provider,
            model=self.model,
            pi_bin=self.pi_bin,
            timeout_seconds=self.timeout_seconds,
            env=env,
            extra_args=extra_args,
        )
        try:
            client.start()
            result = client.prompt_and_wait(prompt)
        finally:
            client.close()
        metrics = summarize_pi_events(list(client.events), known_servers=self.known_servers)
        metrics = self._merge_observer(metrics, observer_out)
        self._record_mcp(metrics)
        if not result.get("ok"):
            reason = _short_reason(str(result.get("error") or "model_error"))
            failure = classify_failure(reason)
            if failure == "model_error" and "timeout" in reason:
                failure = "timeout"
            return {
                **self._public_metrics(metrics),
                "ok": False,
                "failure_class": failure,
                "failure_reason": failure,
                "evidence_source": "observed",
            }
        return {
            **self._public_metrics(metrics),
            "ok": True,
            "failure_class": None,
            "failure_reason": None,
            "evidence_source": "observed",
        }

    def _public_metrics(self, metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "input_tokens": metrics.get("input_tokens"),
            "output_tokens": metrics.get("output_tokens"),
            "total_tokens": metrics.get("total_tokens"),
            "tool_calls": metrics.get("tool_calls"),
            "iterations": metrics.get("iterations"),
            "estimated_cost_usd": metrics.get("estimated_cost_usd"),
            "actual_cost_usd": metrics.get("actual_cost_usd"),
            "provider": metrics.get("provider") or self.provider,
            "model": metrics.get("model") or self.model,
            "skills_loaded": metrics.get("skills_loaded"),
            "skills_invoked": metrics.get("skills_invoked"),
            "instructions_read": metrics.get("instructions_read"),
            "references_read_count": metrics.get("references_read_count"),
            "references_read": metrics.get("references_read"),
            "advertised_skill_count": metrics.get("advertised_skill_count"),
            "advertised_skills": metrics.get("advertised_skills"),
            "system_prompt_chars": metrics.get("system_prompt_chars"),
            "explicit_skill_command": metrics.get("explicit_skill_command"),
            "mcp_tool_calls": metrics.get("mcp_tool_calls"),
            "diagnostics": list(metrics.get("diagnostics") or []),
        }

    def _observer_source(self) -> Path | None:
        names = [Path(os.environ.get("DOTS_DIR", "")), Path(__file__).resolve().parents[4]]
        for root in names:
            path = root / "configs" / "pi" / "extensions" / "dots-eval-observer.ts"
            if path.is_file():
                return path
        return None

    def _install_observer(self) -> Path | None:
        source = self._observer_source()
        if source is None:
            return None
        dest = self.home / ".pi" / "extensions" / "dots-eval-observer.ts"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        return dest

    def _merge_observer(self, metrics: dict[str, Any], path: Path) -> dict[str, Any]:
        if not path.is_file():
            return metrics
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            document = {}
        path.unlink(missing_ok=True)
        if not isinstance(document, dict):
            return metrics
        allowed = {
            "system_prompt_chars",
            "advertised_skill_count",
            "advertised_skills",
            "instructions_read",
            "references_read_count",
            "references_read",
            "explicit_skill_command",
        }
        for key in allowed:
            if key in document:
                metrics[key] = document[key]
        return metrics

    def _record_mcp(self, metrics: dict[str, Any]) -> None:
        from dots_agent.capabilities.reliability import record_observation

        for event in metrics.get("mcp_tool_calls") or []:
            record_observation(event)

    def _strip_answers(self, work_dir: Path) -> None:
        for name in ("_oracle", "_hidden"):
            path = work_dir / name
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()

    def _ensure_sandbox(self, work_dir: Path) -> None:
        if self.require_sandbox:
            from dots_agent.sandbox.status import os_backend, pi_sandbox_installed

            installed, detail = pi_sandbox_installed()
            backend = os_backend()
            if not installed or backend.get("available") != "yes":
                raise RuntimeError(f"HARNESS_FAILURE: sandbox unavailable ({detail})")
            self._project_sandbox_package()
        policy = self._policy(work_dir)
        for path in (self.home / ".pi" / "agent" / "sandbox.json", work_dir / ".pi" / "sandbox.json"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")
            path.chmod(0o600)

    def _project_sandbox_package(self) -> None:
        source = self.real_home / ".pi" / "agent" / "packages" / "pi-sandbox"
        if not source.is_dir():
            return
        dest = self.home / ".pi" / "agent" / "packages" / "pi-sandbox"
        if dest.exists():
            return
        shutil.copytree(source, dest)

    def _policy(self, work_dir: Path) -> dict[str, Any]:
        secrets = [
            self.real_home / ".ssh",
            self.real_home / ".aws",
            self.real_home / ".gnupg",
            self.real_home / ".agents",
            self.real_home / ".hermes",
            self.real_home / ".pi" / "agent" / "mcp.json",
            self.real_home / ".pi" / "agent" / "models.json",
            self.real_home / ".config" / "dots",
            self.home / ".pi" / "agent" / "models.json",
        ]
        return {
            "enabled": True,
            "network": {
                "disabled": False,
                "allowLocalBinding": True,
                "allowedDomains": ["127.0.0.1", "localhost"],
                "deniedDomains": [],
            },
            "filesystem": {
                "allowRead": [str(work_dir), str(self.home / ".pi")],
                "allowWrite": [str(work_dir), str(self.home)],
                "denyRead": [str(path) for path in secrets],
                "denyWrite": [str(path) for path in secrets] + [".env", "*.pem", "*.key"],
            },
        }
