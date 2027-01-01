"""Agent capability browser. Reads the structured capability API; it does not scan registries itself."""

from __future__ import annotations

import json
import os
import subprocess

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Static

from dots_help.registry import dots_root


def intelligence_banner(schema_version: int) -> str | None:
    if schema_version == 2:
        return None
    return "Capability intelligence unavailable. Capability inventory remains usable."


def evaluation_preview(
    capability: str,
    *,
    task_class: str = "debugging",
    runs: int = 5,
    mode: str = "local",
    provider: str = "local",
    model: str = "configured local model",
    budget: float | None = None,
) -> str:
    if mode == "simulation":
        return "\n".join(
            [
                "Developer Simulation",
                f"Capability {capability}",
                f"Task class {task_class}",
                f"Pairs {runs}",
                "SIMULATION ONLY",
                "Not eligible for production recommendation.",
                "This view does not treat simulation as effectiveness evidence.",
            ]
        )
    if mode == "remote":
        return "\n".join(
            [
                "Remote Evaluation",
                f"Capability {capability}",
                f"Task class {task_class}",
                f"Model {model}",
                f"Pairs {runs}",
                f"Maximum attempts {runs * 2}",
                f"Maximum budget {budget if budget is not None else 'required'}",
                "Remote provider/gateway litellm",
                "This preview does not start a paid run.",
                "Confirm with Run paid evaluation.",
            ]
        )
    return "\n".join(
        [
            "Run Local Evaluation",
            f"Capability {capability}",
            f"Task class {task_class}",
            f"Provider {provider}",
            f"Model {model}",
            f"Pairs {runs}",
            "Local compute will be used. No remote spend.",
            "Confirm to start a sandboxed local evaluation.",
        ]
    )


def capability_mutate_args(profile: str, *, active: bool, staged: list[tuple[str, str, str]]) -> list[str]:
    """Build one profile mutate for the profile being edited.

    A non-active editing target keeps the machine's active profile pointer.
    """
    args = ["profile", "mutate", "--yes", "--profile", profile]
    if not active:
        args.append("--preserve-active")
    for kind, ident, action in staged:
        if kind == "skill" and action == "add":
            flag = "--add-skill"
        elif kind == "skill" and action == "remove":
            flag = "--remove-skill"
        elif kind == "mcp" and action == "add":
            flag = "--add-mcp"
        elif kind == "mcp" and action == "remove":
            flag = "--remove-mcp"
        else:
            continue
        args.extend([flag, ident])
    return args


def _any_evidence(inventory: dict) -> bool:
    for row in list(inventory.get("skills") or []) + list(inventory.get("mcp") or []):
        if row.get("evidence"):
            return True
    return False


def _evidence_lines(inventory: dict) -> list[str]:
    lines: list[str] = []
    for row in list(inventory.get("skills") or []) + list(inventory.get("mcp") or []):
        evidence = row.get("evidence") or {}
        recommendation = row.get("recommendation") or {}
        if not evidence and not recommendation:
            continue
        name = row.get("name") or row.get("id")
        freshness = row.get("freshness") or "none"
        lines.append(f"{name}  freshness {freshness}")
        lines.append("Observed evidence:")
        lines.append(f"Simulation: {row.get('simulation') or 'not considered'}")
        for task_class, stats in evidence.items():
            state = recommendation.get(task_class) or "INSUFFICIENT_EVIDENCE"
            if not stats:
                lines.append(f"  {task_class}  {state}")
                continue
            lines.append(
                f"  {task_class}  {state}  pairs {stats.get('valid_pairs')}  "
                f"delta {stats.get('success_delta')}"
            )
            models = stats.get("models") or []
            model_label = ", ".join(models) if isinstance(models, list) else str(models or "unknown")
            lines.append(f"  model {model_label or 'unknown'}")
            lines.append(f"  sensitivity {stats.get('sensitivity') or 'unknown'}")
            if stats.get("exercise_rate") is not None:
                lines.append(
                    f"  instructions or tools {stats.get('treatment_exercised')}/{stats.get('treatment_exercise_known')} treatment arms"
                )
            if stats.get("sensitivity") == "FLOOR_EFFECT":
                lines.extend(
                    [
                        "  Evidence is not discriminating.",
                        "  Both baseline and treatment rarely succeeded.",
                        "  Try:",
                        "    - a stronger local model",
                        "    - calibration",
                        "    - a different task suite",
                    ]
                )
            elif stats.get("sensitivity") == "CEILING_EFFECT":
                lines.append("  Both arms almost always succeed, so this suite cannot show a capability effect.")
        reliability = row.get("reliability") or {}
        if reliability:
            lines.append(f"  reliability {reliability.get('status')}  level {reliability.get('observation_level')}")
    return lines


def _recommended_lines(inventory: dict) -> list[str]:
    lines: list[str] = []
    for row in list(inventory.get("skills") or []) + list(inventory.get("mcp") or []):
        for task_class, state in (row.get("recommendation") or {}).items():
            if state == "RECOMMENDED":
                lines.append(f"{row.get('name') or row.get('id')}  {task_class}  RECOMMENDED")
    return lines


class CapabilitiesPane(Vertical):
    """Stage skill and MCP desired-state edits, then save them in one profile mutate."""

    DEFAULT_CSS = """
    #cap-summary { max-height: 16; }
    #cap-detail { height: 1fr; overflow-y: auto; }
    #cap-remote-fields { height: 3; }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.inventory: dict = {}
        self.view = "all"
        self.staged: list[tuple[str, str, str]] = []
        self.preview = ""

    def compose(self) -> ComposeResult:
        yield Static("Agent Capabilities", id="cap-title")
        with Horizontal(id="cap-filters"):
            yield Button("Skills", id="cap-view-skills")
            yield Button("MCP", id="cap-view-mcp")
            yield Button("Clients", id="cap-view-clients")
            yield Button("All", id="cap-view-all")
            yield Button("Problems", id="cap-view-problems")
            yield Button("Updates", id="cap-view-updates")
        with Horizontal(id="cap-intel"):
            yield Button("Bundles", id="cap-view-bundles")
            yield Button("Recommended", id="cap-view-recommended")
            yield Button("Evidence", id="cap-view-evidence")
        yield Input(placeholder="skill or mcp id", id="cap-id")
        with Horizontal(id="cap-actions"):
            yield Button("Enable", id="cap-enable")
            yield Button("Disable", id="cap-disable")
            yield Button("Preview", id="cap-preview")
            yield Button("Save", id="cap-save")
            yield Button("Cancel", id="cap-cancel")
        with Horizontal(id="cap-eval-actions"):
            yield Button("Run Local Evaluation", id="cap-eval")
            yield Button("Confirm local", id="cap-eval-confirm")
            yield Button("Calibrate", id="cap-calibrate")
            yield Button("Remote Evaluation", id="cap-remote")
            yield Button("Run paid evaluation", id="cap-remote-confirm")
        with Horizontal(id="cap-remote-fields"):
            yield Input(placeholder="remote model", id="cap-remote-model")
            yield Input(placeholder="pairs", id="cap-remote-pairs")
            yield Input(placeholder="budget USD", id="cap-remote-budget")
        yield Static("Loading capability registry…", id="cap-summary")
        yield Static("", id="cap-detail")

    def on_mount(self) -> None:
        self.reload()

    def reload(self) -> None:
        root = dots_root()
        env = os.environ.copy()
        env["DOTS_DIR"] = str(root)
        env["PYTHONPATH"] = str(root / "tools" / "dots_agent")
        cmd = ["python3", "-m", "dots_agent.capabilities", "capabilities", "--json"]
        editing = self._editing_profile()
        if editing:
            cmd.extend(["--profile", editing])
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.query_one("#cap-summary", Static).update(proc.stderr.strip() or "capability inventory failed")
            return
        self.inventory = json.loads(proc.stdout)
        self._paint()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button = event.button.id or ""
        if button.startswith("cap-view-"):
            self.view = button.removeprefix("cap-view-")
            self._paint()
            return
        if button == "cap-enable":
            self._stage("add")
        elif button == "cap-disable":
            self._stage("remove")
        elif button == "cap-preview":
            self.preview = self._preview_text()
            self._paint()
        elif button == "cap-cancel":
            self.staged.clear()
            self.preview = ""
            self._paint()
        elif button == "cap-eval":
            kind, ident = self._selected()
            capability = f"{kind}:{ident}" if ident else "skill:systematic-debugging"
            self.preview = evaluation_preview(capability)
            self._paint()
        elif button == "cap-eval-confirm":
            if self.preview.startswith("Run Local Evaluation"):
                self.preview = self.preview + "\n\nConfirmed local evaluation. No profile was changed. No remote call was made."
            self._paint()
        elif button == "cap-calibrate":
            kind, ident = self._selected()
            capability = f"{kind}:{ident}" if ident else "skill:systematic-debugging"
            self.preview = "\n".join(
                [
                    "Calibrate",
                    f"Capability {capability}",
                    "Baseline tasks only. This does not create capability-effect evidence.",
                    "No profile was changed.",
                ]
            )
            self._paint()
        elif button == "cap-remote":
            self.preview = self._remote_preview()
            self._paint()
        elif button == "cap-remote-confirm":
            if self.preview.startswith("Remote Evaluation"):
                plan = self._remote_plan()
                if not plan.get("ok"):
                    reason = plan.get("reason") or "could not create scoped LiteLLM credential."
                    if "credential" in str(reason).lower() or plan.get("status") == "REMOTE_CREDENTIAL_UNAVAILABLE":
                        self.preview = "Remote evaluation unavailable:\ncould not create scoped LiteLLM credential."
                    else:
                        self.preview = f"Remote evaluation refused.\n{reason}\nNo paid call was made."
                else:
                    self.preview = self.preview + "\n\nRun paid evaluation confirmed.\nNo profile was changed."
            self._paint()
        elif button == "cap-save":
            self._save()

    def _remote_fields(self) -> tuple[str, str, int | None, float | None]:
        kind, ident = self._selected()
        capability = f"{kind}:{ident}" if ident else "skill:systematic-debugging"
        model = self.query_one("#cap-remote-model", Input).value.strip()
        pairs_raw = self.query_one("#cap-remote-pairs", Input).value.strip()
        budget_raw = self.query_one("#cap-remote-budget", Input).value.strip()
        try:
            pairs = int(pairs_raw)
        except ValueError:
            pairs = None
        try:
            budget = float(budget_raw)
        except ValueError:
            budget = None
        return capability, model, pairs, budget

    def _remote_plan(self) -> dict:
        capability, model, pairs, budget = self._remote_fields()
        if not model or pairs is None or budget is None:
            return {"ok": False, "status": "REFUSED", "reason": "remote evaluation requires model, pairs, and budget"}
        try:
            from dots_agent.capabilities.experiments import plan_remote_evaluation

            return plan_remote_evaluation(capability, model=model, runs=pairs, budget=budget)
        except Exception as exc:  # noqa: BLE001 — preview must not start a paid run
            return {"ok": False, "status": "REFUSED", "reason": str(exc)}

    def _remote_preview(self) -> str:
        plan = self._remote_plan()
        if not plan.get("task_class"):
            return "\n".join(
                [
                    "Remote Evaluation",
                    str(plan.get("reason") or "remote plan unavailable"),
                    "This preview does not start a paid run.",
                ]
            )
        return evaluation_preview(
            str(plan.get("capability") or ""),
            task_class=str(plan.get("task_class") or ""),
            runs=int(plan.get("pairs") or 0),
            mode="remote",
            model=str(plan.get("model") or "required"),
            budget=plan.get("maximum_budget"),
        )

    def _selected(self) -> tuple[str, str]:
        raw = self.query_one("#cap-id", Input).value.strip()
        if not raw:
            return "", ""
        if self.view == "mcp" or raw.startswith("mcp:"):
            return "mcp", raw.removeprefix("mcp:")
        return "skill", raw.removeprefix("skill:")

    def _stage(self, action: str) -> None:
        kind, ident = self._selected()
        if not ident:
            return
        self.staged = [row for row in self.staged if not (row[0] == kind and row[1] == ident)]
        self.staged.append((kind, ident, action))
        self.preview = ""
        self._paint()

    def _preview_text(self) -> str:
        lines = ["Profile change preview", ""]
        for kind, ident, action in self.staged:
            mark = "+" if action == "add" else "-"
            lines.append(f"{kind.title()}:")
            lines.append(f"  {mark} {ident}")
            if kind == "mcp":
                row = next((item for item in self.inventory.get("mcp") or [] if item.get("id") == ident), None)
                perms = (row or {}).get("permissions") or {}
                if perms.get("remote_write") or perms.get("filesystem_write") or perms.get("shell"):
                    lines.append("Warnings:")
                    lines.append(f"  {ident} can write or run outside a read-only boundary.")
                auth = ((row or {}).get("auth") or {}).get("mode")
                if auth and auth != "none":
                    lines.append(f"  {ident} authentication required. DOTS will not start a login.")
        runtime = (self.inventory.get("runtime") or [{}])[0]
        lines.append("")
        lines.append(f"Runtime: Node {runtime.get('resolved') or 'unresolved'}")
        return "\n".join(lines)

    def _save(self) -> None:
        if not self.staged:
            return
        app = self.app
        dry = bool(getattr(app, "dry_run", True))
        if dry:
            self.preview = self._preview_text() + "\n\nSave stays staged in dry-run. No profile was written."
            self._paint()
            return
        model = getattr(app, "model", None)
        profile = str(getattr(model, "profile_name", "") or "")
        active = bool(getattr(model, "active", False))
        args = capability_mutate_args(profile, active=active, staged=list(self.staged))
        result = app.backend.run_args(args)  # type: ignore[attr-defined]
        self.preview = result.combined or "saved"
        if result.ok:
            self.staged.clear()
        self._paint()

    def _paint(self) -> None:
        summary = self.inventory.get("summary") or {}
        skills = summary.get("skills") or {}
        mcp = summary.get("mcp") or {}
        trust = summary.get("trust") or {}
        profile = self.inventory.get("profile") or {}
        editing = str(profile.get("name") or self._editing_profile() or "(unresolved)")
        active_name = editing if profile.get("active") else self._active_profile_name() or "(other)"
        header = [
            "Agent Capabilities",
            "",
            f"Editing profile: {editing}",
            f"Active profile: {active_name}",
            "",
            "Skills",
            f"  {skills.get('desired', 0)} desired",
            f"  {skills.get('installed', 0)} installed",
            f"  {skills.get('updates', 0)} updates",
            "",
            "MCP",
            f"  {mcp.get('desired', 0)} desired",
            f"  {mcp.get('healthy', 0)} healthy",
            f"  {mcp.get('auth_needed', 0)} auth required",
            "",
            "Clients",
        ]
        for client in self.inventory.get("clients") or []:
            label = "ready" if client.get("installed") else "available"
            header.append(f"  {client.get('id')}  {label}")
        header.extend(["", "Trust", f"  {trust.get('errors', 0)} errors", f"  {trust.get('advisories', 0)} advisories"])
        banner = intelligence_banner(int(self.inventory.get("schema_version") or 0))
        if banner:
            header.extend(["", banner])
        else:
            intel = self.inventory.get("evidence_summary") or {}
            header.extend(
                [
                    "",
                    "Evidence",
                    f"  {intel.get('evaluated', 0)} evaluated",
                    f"  {intel.get('recommended', 0)} recommended",
                    f"  {intel.get('insufficient', 0)} insufficient",
                ]
            )
        self.query_one("#cap-summary", Static).update("\n".join(header))
        self.query_one("#cap-detail", Static).update(self._detail())

    def _editing_profile(self) -> str:
        model = getattr(self.app, "model", None)
        name = str(getattr(model, "profile_name", "") or "")
        return "" if name == "(none)" else name

    def _active_profile_name(self) -> str:
        model = getattr(self.app, "model", None)
        if model is None or not hasattr(model, "current_active_profile"):
            return ""
        row = model.current_active_profile() or {}
        return str(row.get("name") or row.get("profile") or "")

    def _detail(self) -> str:
        if self.preview:
            return self.preview
        view = self.view
        lines: list[str] = []
        if view in {"skills", "all", "problems", "updates"}:
            for row in self.inventory.get("skills") or []:
                if view == "problems" and row.get("status") in {"REVIEWED", "UNREVIEWED"} and row.get("healthy", True):
                    continue
                if view == "updates" and row.get("status") != "UPDATE_AVAILABLE":
                    continue
                if view == "skills" or view == "all" or view in {"problems", "updates"}:
                    lines.append(f"{row.get('name')}  {row.get('status')}  desired={row.get('desired')}")
                    if row.get("freshness") == "STALE":
                        lines.append("  stale evidence")
                    for task_class, state in (row.get("recommendation") or {}).items():
                        lines.append(f"  {task_class} {state}")
        if view == "updates":
            lines.append("Candidate comparison does not replace the installed skill.")
        if view in {"mcp", "all", "problems"}:
            for row in self.inventory.get("mcp") or []:
                perms = row.get("permissions") or {}
                if view == "problems" and row.get("safe_mode"):
                    continue
                lines.append(
                    f"{row.get('id')}  network={perms.get('network')} remote_write={perms.get('remote_write')} "
                    f"shell={perms.get('shell')} auth={((row.get('auth') or {}).get('mode'))}"
                )
        if view == "evidence":
            lines.append("No reliable effectiveness evidence yet." if not _any_evidence(self.inventory) else "Evidence")
            lines.extend(_evidence_lines(self.inventory))
        if view == "recommended":
            lines.extend(_recommended_lines(self.inventory) or ["No recommendation is backed by current evidence."])
        if view == "bundles":
            bundles = self.inventory.get("bundles") or []
            if not bundles:
                lines.append("No production bundles are curated.")
            for bundle in bundles:
                lines.append(f"Bundle: {bundle.get('id')}")
                lines.append(f"  skills {len(bundle.get('skills') or [])}")
                lines.append(f"  mcp {len(bundle.get('mcp') or [])}")
        if view == "clients":
            for row in self.inventory.get("clients") or []:
                lines.append(f"{row.get('id')}  mcp={row.get('mcp_mode')} skills={row.get('skills_mode')}")
        if self.staged:
            lines.append("")
            lines.append("Staged (not saved):")
            for kind, ident, action in self.staged:
                lines.append(f"  {action} {kind}:{ident}")
        return "\n".join(lines) or "No rows for this view."
