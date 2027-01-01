"""CLI for skills, MCP, runtime, and the capability inventory."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dots_agent.capabilities.inventory import build_inventory, doctor_lines, render_human
from dots_agent.capabilities.profile_state import load_profile_state
from dots_agent.capabilities.load import dots_root, known_mcp_ids, known_skill_ids, mcp_rows, skill_rows
from dots_agent.capabilities.mcp_plane import audit_registry, doctor_row, permissions, search_registry
from dots_agent.capabilities.runtime import resolve_node, satisfies_constraint
from dots_agent.capabilities.skills import (
    apply_update,
    audit_skill,
    installed_skill_dir,
    manifest_errors,
    source_for,
    update_plan,
)


def _print_secret_safe(text: str) -> None:
    for name in ("OPENROUTER_API_KEY", "GITHUB_TOKEN"):
        value = os.environ.get(name)
        if value and value in text:
            text = text.replace(value, "SET")
    print(text, end="" if text.endswith("\n") else "\n")


def cmd_capabilities(json_out: bool, profile: str | None = None) -> int:
    doc = build_inventory(profile=profile or None)
    if json_out:
        _print_secret_safe(json.dumps(doc, indent=2) + "\n")
    else:
        _print_secret_safe(render_human(doc))
    return 0


def cmd_runtimes(profile: str | None = None) -> int:
    if "DOTS_CAPABILITY_COMPONENTS" in os.environ:
        consumers = {part.strip() for part in os.environ.get("DOTS_CAPABILITY_COMPONENTS", "").split(",") if part.strip()}
    else:
        consumers = set(load_profile_state(profile=profile).get("components") or [])
    from dots_agent.capabilities.inventory import current_node_version

    result = resolve_node(consumers or {"skills", "pi", "openrig"}, current=current_node_version())
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def cmd_skills(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="dots skills")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    status = sub.add_parser("status")
    status.add_argument("--profile", default="")
    show = sub.add_parser("show")
    show.add_argument("name")
    find = sub.add_parser("find")
    find.add_argument("query")
    sub.add_parser("check")
    audit = sub.add_parser("audit")
    audit.add_argument("name", nargs="?")
    audit.add_argument("--strict", action="store_true")
    update = sub.add_parser("update")
    update.add_argument("name", nargs="?")
    update.add_argument("--plan", action="store_true")
    update.add_argument("--yes", action="store_true")
    update.add_argument("--evaluate", action="store_true")
    update.add_argument("--candidate", default="")
    update.add_argument("--reviewed", action="store_true")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("--plan", action="store_true")
    reconcile.add_argument("--yes", action="store_true")
    reconcile.add_argument("--profile", default="")
    update.add_argument("--local", action="store_true")
    update.add_argument("--simulate", action="store_true")
    update.add_argument("--remote", action="store_true")
    update.add_argument("--model", default="")
    update.add_argument("--budget", type=float, default=None)
    known = sub.add_parser("known")
    known.add_argument("name")
    args = parser.parse_args(argv)
    rows = skill_rows()
    if args.action == "known":
        return 0 if args.name in known_skill_ids() else 1
    if args.action == "list":
        for row in rows:
            print(f"{row['name']}\t{row.get('group')}\t{row.get('source') or row.get('source_id')}")
        return 0
    if args.action == "status":
        doc = build_inventory(profile=args.profile or None)
        for row in doc["skills"]:
            if row["desired"] and row["installed"]:
                label = "DESIRED / INSTALLED"
            elif row["desired"]:
                label = "DESIRED / MISSING"
            elif row["installed"]:
                label = "INSTALLED / INACTIVE"
            else:
                label = "NOT DESIRED / MISSING"
            via = ",".join(row.get("desired_via") or [])
            print(f"{row['name']}\t{label}\t{via}")
        return 0
    if args.action == "show":
        row = next((r for r in rows if r.get("name") == args.name), None)
        if row is None:
            print(f"unknown skill: {args.name}", file=sys.stderr)
            return 1
        src = source_for(row)
        print(args.name)
        print(f"  source   {src.get('repo') or row.get('source')}")
        print(f"  ref      {src.get('ref') or '(unpinned)'}")
        print(f"  license  {src.get('license') or '(see source)'}")
        print(f"  group    {row.get('group')}")
        return 0
    if args.action == "find":
        for row in rows:
            blob = json.dumps(row).lower()
            if args.query.lower() in blob:
                print(row["name"])
        return 0
    if args.action == "check":
        errors = manifest_errors()
        for err in errors:
            print(err)
        return 1 if errors else 0
    if args.action == "audit":
        names = [args.name] if args.name else [str(r["name"]) for r in rows]
        errors = manifest_errors()
        warnings: list[str] = []
        for name in names:
            report = audit_skill(name)
            errors.extend(f"{name}: {item}" for item in report["errors"])
            warnings.extend(f"{name}: {item}" for item in report["warnings"])
        for item in errors:
            print(f"ERROR {item}")
        for item in warnings:
            print(f"WARN {item}")
        print(f"errors={len(errors)} warnings={len(warnings)}")
        if errors or (args.strict and warnings):
            return 1
        return 0
    if args.action == "reconcile":
        from dots_agent.capabilities.skills import reconcile_skills

        reports = reconcile_skills(profile=args.profile or None, apply=bool(args.yes) and not args.plan)
        for report in reports:
            print(f"{report['name']}\t{report['status']}")
            if report.get("error"):
                print(f"  error {report['error']}")
        if not args.yes or args.plan:
            print("No skill was replaced.")
        return 0 if all(not report.get("error") or report["status"] == "CURRENT" for report in reports) else 1
    if args.action == "update":
        if args.reviewed:
            if not args.name:
                print("update --reviewed requires NAME", file=sys.stderr)
                return 2
            from dots_agent.capabilities.skills import stage_reviewed

            try:
                candidate = stage_reviewed(args.name)
            except (OSError, RuntimeError, ValueError) as exc:
                print(str(exc).splitlines()[0], file=sys.stderr)
                print("Current skill was not replaced.", file=sys.stderr)
                return 1
        else:
            candidate = Path(args.candidate or os.environ.get("DOTS_SKILL_CANDIDATE", ""))
        if not args.name or not candidate.is_dir():
            print("update requires NAME and --candidate DIR (staged; not a blind npx update)", file=sys.stderr)
            return 2
        if args.evaluate:
            from dots_agent.capabilities.experiments import evaluate_skill_update
            from dots_agent.evals.storage import EvalStore

            store_root = os.environ.get("DOTS_EVAL_STORE", "").strip()
            store = EvalStore(Path(store_root)) if store_root else None
            if args.simulate and args.local:
                print("choose either --local or --simulate", file=sys.stderr)
                return 2
            mode = "simulate" if args.simulate else "remote" if args.remote else "local"
            result = evaluate_skill_update(
                args.name,
                candidate,
                store=store,
                mode=mode,
                model=args.model or None,
                budget=args.budget,
                approved=bool(args.yes),
            )
            print(f"Skill: {result.get('name')}")
            print(f"Recommendation: {result.get('recommendation')}")
            if result.get("evidence_source") == "simulation":
                print("SIMULATION ONLY")
                print("Not eligible for production recommendation.")
            print("Security:")
            print(f"  {result.get('security') or 'FINDINGS'}")
            print("No update was applied.")
            print("Use --yes separately to apply.")
            return 0 if result.get("recommendation") != "SECURITY_BLOCKED" else 1
        if args.yes and not args.plan:
            result = apply_update(args.name, candidate)
        else:
            result = update_plan(args.name, candidate)
            result["apply"] = False
        print(f"Skill: {result['name']}")
        print("Current:")
        print(f"  source ref: {result.get('current_ref')}")
        print(f"  hash: {result.get('current_hash')}")
        print("Candidate:")
        print(f"  source ref: {result.get('candidate_ref')}")
        print(f"  hash: {result.get('candidate_hash')}")
        print("Changed:")
        for rel in result.get("changed") or []:
            print(f"  {rel}")
        review = result.get("review") or []
        print("Security review:")
        print("  CLEAN" if not review else "  FINDINGS")
        for item in review:
            print(f"  {item}")
        if result.get("errors"):
            print("Validation failed. Current skill was not replaced.")
            return 1
        if not args.yes:
            print("[update only after --yes]")
        return 0 if result.get("applied") or not args.yes else 1
    return 2


def cmd_mcp(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="dots mcp")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    sub.add_parser("status")
    sub.add_parser("doctor")
    show = sub.add_parser("show")
    show.add_argument("server")
    search = sub.add_parser("search")
    search.add_argument("query")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("server")
    for name in ("enable", "disable"):
        cmd = sub.add_parser(name)
        cmd.add_argument("server")
        cmd.add_argument("--profile", default="")
        cmd.add_argument("--dry-run", action="store_true")
        cmd.add_argument("--yes", action="store_true")
    plan = sub.add_parser("plan")
    plan.add_argument("--profile", default="")
    plan.add_argument("--dry-run", action="store_true")
    sync = sub.add_parser("sync")
    sync.add_argument("--profile", default="")
    sync.add_argument("--dry-run", action="store_true")
    audit_p = sub.add_parser("audit")
    audit_p.add_argument("--strict", action="store_true")
    known = sub.add_parser("known")
    known.add_argument("server")
    # The first audit parser was not added. audit_p is the real one.
    args = parser.parse_args(argv)
    rows = mcp_rows()
    if args.action == "known":
        return 0 if args.server in known_mcp_ids() else 1
    if args.action == "list":
        for row in rows:
            print(f"{row['id']}\t{row.get('transport') or 'stdio'}\t{row.get('trust')}")
        return 0
    if args.action == "show":
        row = next((r for r in rows if r.get("id") == args.server), None)
        if row is None:
            print(f"unknown mcp: {args.server}", file=sys.stderr)
            print("Discovery does not make a server curated. Review it into configs/agents/mcp-trust.toml.")
            return 1
        _print_mcp(row)
        return 0
    if args.action == "status":
        for row in rows:
            doc = doctor_row(row)
            auth = "AUTH REQUIRED" if doc["auth_required"] else "auth ok"
            print(f"{row['id']}\t{row.get('trust')}\t{auth}")
            for name, state in doc["auth"]["env"].items():
                print(f"  {name} {state}")
        return 0
    if args.action == "doctor":
        from dots_agent.capabilities.reliability import record_observation

        for row in rows:
            doc = doctor_row(row)
            print(row["id"])
            for check in doc["checks"]:
                print(f"  {check['check']}: {check['status']}")
            record_observation(
                {
                    "server_id": row.get("id"),
                    "event": "probe",
                    "status": "success" if doc.get("healthy") else "error",
                    "observation_level": "probe",
                    "failure_class": None if doc.get("healthy") else "probe",
                }
            )
        return 0
    if args.action == "search":
        result = search_registry(args.query)
        if result.get("error"):
            print(result["error"], file=sys.stderr)
            return 1
        print("Discovered servers are not trusted and were not installed.")
        for row in result["servers"]:
            print(f"{row['state']}\t{row['id']}\t{row.get('description')}")
        return 0
    if args.action == "inspect":
        result = search_registry(args.server)
        matches = [row for row in result.get("servers") or [] if row["id"] == args.server]
        curated = next((r for r in rows if r.get("id") == args.server), None)
        if curated:
            print("CURATED")
            _print_mcp(curated)
            return 0
        if not matches:
            print(f"not found: {args.server}", file=sys.stderr)
            return 1
        print("DISCOVERED")
        print(json.dumps(matches[0], indent=2))
        print("Inspect does not enable this server.")
        return 0
    if args.action in {"enable", "disable"}:
        if args.server not in known_mcp_ids():
            print(f"unknown mcp: {args.server}", file=sys.stderr)
            print("Only curated registry ids can be enabled.")
            return 1
        flag = "--add-mcp" if args.action == "enable" else "--remove-mcp"
        cmd = [str(dots_root() / "dots"), "profile", "mutate", flag, args.server]
        if args.profile:
            cmd.extend(["--profile", args.profile])
        if args.dry_run:
            cmd.append("--dry-run")
        if args.yes or args.dry_run:
            cmd.append("--yes")
        if os.environ.get("DOTS_MCP_MUTATE_ECHO") == "1":
            print(" ".join(cmd))
            return 0
        import subprocess

        proc = subprocess.run(cmd, check=False)
        return proc.returncode
    if args.action in {"plan", "sync"}:
        from dots_agent.capabilities.clients import sync_clients

        if "DOTS_CAPABILITY_MCP" in os.environ or "DOTS_CAPABILITY_MCP_EXPLICIT" in os.environ:
            wanted = {part.strip() for part in os.environ.get("DOTS_CAPABILITY_MCP", "").split(",") if part.strip()}
            profile_name = args.profile or "override"
            profile_active = False
        else:
            state = load_profile_state(profile=args.profile or None)
            wanted = set(state["mcp_include"]) - set(state["mcp_exclude"])
            profile_name = (state.get("profile") or {}).get("name") or args.profile
            profile_active = bool((state.get("profile") or {}).get("active"))
        desired = [row for row in rows if str(row.get("id")) in wanted]
        result = sync_clients(desired, dry_run=args.dry_run or args.action == "plan")
        result["profile"] = {"name": profile_name, "active": profile_active}
        result["desired"] = [str(row.get("id")) for row in desired]
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok") else 1
    if args.action == "audit":
        report = audit_registry(rows)
        for item in report["errors"]:
            print(f"ERROR {item}")
        for item in report["warnings"]:
            print(f"WARN {item}")
        print(f"errors={len(report['errors'])} warnings={len(report['warnings'])}")
        if report["errors"] or (args.strict and report["warnings"]):
            return 1
        return 0
    return 2


def _print_mcp(row: dict) -> None:
    perms = permissions(row)
    print(row.get("label") or row["id"])
    print(f"  transport        {row.get('transport') or 'stdio'}")
    print(f"  trust            {row.get('trust')}")
    print("Trust")
    print(f"  network          {'yes' if perms['network'] else 'no'}")
    print(f"  filesystem read  {'yes' if perms['filesystem_read'] else 'no'}")
    print(f"  filesystem write {'yes' if perms['filesystem_write'] else 'no'}")
    print(f"  shell            {'yes' if perms['shell'] else 'no'}")
    print(f"  remote writes    {'yes' if perms['remote_write'] else 'no'}")
    print(f"  billable         {'yes' if perms['billable'] else 'no'}")
    print(f"  credentials      {row.get('auth_mode') or 'none'}")
    for name, state in doctor_row(row)["auth"]["env"].items():
        print(f"  {name} {state}")


def _store_from_env():
    from dots_agent.evals.storage import EvalStore

    raw = os.environ.get("DOTS_EVAL_STORE", "").strip()
    if not raw:
        raw = str(Path.home() / ".local" / "state" / "dots" / "agents" / "evals")
    return EvalStore(Path(raw))


def cmd_intelligence(argv: list[str]) -> int:
    from dots_agent.capabilities.evidence import evidence_is_stale, explain, recommend, select_evidence, summarize_records
    from dots_agent.capabilities.experiments import (
        experiment_path,
        file_sha256,
        find_experiment,
        fingerprint_for,
        fingerprint_id,
        load_policy,
        run_observed,
        run_simulated,
        validate_registry,
    )
    from dots_agent.capabilities.load import mcp_rows
    from dots_agent.capabilities.mcp_plane import safe_decision
    from dots_agent.evals.registry import registry_path

    parser = argparse.ArgumentParser(prog="dots agent capabilities")
    sub = parser.add_subparsers(dest="action", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--task-class", default="")
    common.add_argument("--json", action="store_true")
    common.add_argument("--profile", default="")
    ev = sub.add_parser("eval", parents=[common])
    ev.add_argument("capability")
    ev.add_argument("--suite", default="standard")
    ev.add_argument("--runs", type=int, default=None)
    ev.add_argument("--simulate", action="store_true")
    ev.add_argument("--local", action="store_true")
    ev.add_argument("--remote", action="store_true")
    ev.add_argument("--model", default="")
    ev.add_argument("--budget", type=float, default=None)
    ev.add_argument("--yes", action="store_true")
    ev.add_argument("--resume", action="store_true")
    ev.add_argument("--scenario", default="")
    for name in ("results", "compare", "explain"):
        cmd = sub.add_parser(name, parents=[common])
        cmd.add_argument("capability")
        cmd.add_argument("--history", action="store_true")
        cmd.add_argument("--source", default="observed", choices=["observed", "simulation", "synthetic", "all"])
    rec = sub.add_parser("recommend", parents=[common])
    rec.add_argument("--history", action="store_true")
    rec.add_argument("--source", default="observed", choices=["observed", "simulation", "synthetic", "all"])
    cal = sub.add_parser("calibrate", parents=[common])
    cal.add_argument("capability")
    cal.add_argument("--local", action="store_true")
    cal.add_argument("--model", default="")
    models = sub.add_parser("models", parents=[common])
    models.add_argument("--local", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "models":
        from dots_agent.config import load_config
        from dots_agent.providers import detect_local, list_local_models, ollama_model_details

        local = detect_local(load_config())
        if local is None or not local.healthy:
            print("Local capability models unavailable.")
            print(f"provider {getattr(local, 'name', None)}")
            print(f"endpoint {getattr(local, 'base_url', None)}")
            return 2
        rows = list_local_models(local)
        print(f"provider {local.name}")
        print(f"endpoint {local.base_url}")
        for row in rows:
            tool_use = row.get("tool_use")
            structured = row.get("structured_output")
            if local.name == "ollama":
                details = ollama_model_details(local.base_url, row["id"])
                caps = {str(item).lower() for item in (details.get("capabilities") or [])}
                if caps:
                    tool_use = "tools" in caps
                    structured = "structured_output" in caps or "json" in caps
            print(f"{row['id']}\ttools={tool_use}\tstructured={structured}\tevidence=see capabilities results")
        return 0
    if args.action == "calibrate":
        from dots_agent.capabilities.experiments import calibrate_capability

        result = calibrate_capability(args.capability, model=args.model or None, store=_store_from_env())
        if result.get("status") == "MODEL_INELIGIBLE":
            print(f"MODEL_INELIGIBLE: {result.get('reason')}", file=sys.stderr)
            return 2
        if result.get("status") == "LOCAL_EVALUATION_UNAVAILABLE":
            print("Local capability evaluation unavailable.", file=sys.stderr)
            print(result.get("reason"), file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result, indent=2, default=str))
        else:
            print(f"Capability:\n{result.get('capability')}")
            print(f"Model:\n{result.get('model')}")
            print(f"Tasks:\n{result.get('tasks')}")
            print(f"Baseline calibration:\n{result.get('baseline_successes')}/{result.get('baseline_attempts')} successful")
            print(f"Sensitivity:\n{result.get('sensitivity')}")
            print(f"Recommendation:\n{result.get('recommendation')}")
            print("Calibration is not capability-effect evidence.")
            print("No profile was changed.")
        return 0 if result.get("ok") else 1
    if args.action == "eval":
        if args.simulate and (args.local or args.remote):
            print("choose one of --simulate, --local, or --remote", file=sys.stderr)
            return 2
        if args.remote and args.local:
            print("choose either --local or --remote", file=sys.stderr)
            return 2
        try:
            if args.simulate:
                result = run_simulated(
                    args.capability,
                    task_class=args.task_class or None,
                    runs=args.runs,
                    scenario=args.scenario or None,
                    store=_store_from_env(),
                    resume=args.resume,
                )
            else:
                approved = bool(args.yes)
                if args.remote and not approved:
                    from dots_agent.capabilities.experiments import plan_remote_evaluation

                    try:
                        plan = plan_remote_evaluation(
                            args.capability,
                            model=args.model or None,
                            runs=args.runs,
                            budget=args.budget,
                            task_class=args.task_class or None,
                        )
                    except KeyError as exc:
                        print(str(exc), file=sys.stderr)
                        return 1
                    print(
                        "\n".join(
                            [
                                f"model {plan.get('model')}",
                                f"pairs {plan.get('pairs')}",
                                f"attempts {plan.get('attempts')}",
                                f"budget {plan.get('budget')}",
                                f"capability {plan.get('capability')}",
                                f"task class {plan.get('task_class')}",
                                f"gateway {plan.get('gateway')}",
                            ]
                        )
                    )
                    if sys.stdin.isatty():
                        answer = input("Proceed with paid evaluation? [y/N] ").strip().lower()
                        approved = answer in {"y", "yes"}
                    if not approved:
                        print("Refusing remote capability evaluation without confirmation. No paid call was made.", file=sys.stderr)
                        return 2
                    if not plan.get("ok"):
                        print(f"REFUSED: {plan.get('reason')}", file=sys.stderr)
                        print("No paid call was made.", file=sys.stderr)
                        return 2
                result = run_observed(
                    args.capability,
                    mode="remote" if args.remote else "local",
                    runs=args.runs,
                    store=_store_from_env(),
                    model=args.model or None,
                    budget=args.budget,
                    approved=approved,
                    task_class=args.task_class or None,
                )
        except (KeyError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if result.get("status") == "LOCAL_EVALUATION_UNAVAILABLE":
            print("Local capability evaluation unavailable.", file=sys.stderr)
            print(file=sys.stderr)
            print("Configured:", file=sys.stderr)
            print(f"  provider: {result.get('provider')}", file=sys.stderr)
            print(f"  endpoint: {result.get('endpoint')}", file=sys.stderr)
            print(file=sys.stderr)
            print("Reason:", file=sys.stderr)
            print(f"  {result.get('reason')}", file=sys.stderr)
            print(file=sys.stderr)
            print("No remote call was attempted.", file=sys.stderr)
            return 2
        if result.get("status") in {"REFUSED", "REMOTE_CREDENTIAL_UNAVAILABLE", "MODEL_INELIGIBLE"}:
            print(f"{result.get('status')}: {result.get('reason')}", file=sys.stderr)
            if result.get("status") == "REMOTE_CREDENTIAL_UNAVAILABLE":
                print("Remote evaluation unavailable: could not create scoped LiteLLM credential.", file=sys.stderr)
            print("No paid call was made.", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result, indent=2, default=str))
        else:
            print(result.get("status") or result.get("recommendation"))
            print(f"capability {result.get('capability')}")
            if args.simulate:
                print("SIMULATION ONLY")
                print("Not eligible for production recommendation.")
            print("No profile was changed.")
        return 0 if result.get("ok", True) else 1
    policy = load_policy()
    store = _store_from_env()
    registry_hash = file_sha256(registry_path(dots_root()))
    experiment_hash = file_sha256(experiment_path())

    def _eligible(capability: str) -> bool:
        kind, name = capability.split(":", 1)
        if kind != "mcp":
            return True
        row = next((item for item in mcp_rows() if item.get("id") == name), None)
        if row is None:
            return False
        ok, _reason = safe_decision(row)
        modes = [str(item) for item in (row.get("allowed_modes") or [])]
        return ok and "safe" in modes

    def _current(capability: str, rows: list[dict]) -> tuple[list[dict], list[dict]]:
        try:
            current_id = fingerprint_id(fingerprint_for(capability))
        except ValueError:
            current_id = ""
        current: list[dict] = []
        historical: list[dict] = []
        for row in rows:
            stale = evidence_is_stale(
                row,
                current_fingerprint=current_id,
                registry_hash=registry_hash,
                policy_version=int(policy["policy_version"]),
                max_age_days=int(policy["max_age_days"]),
                experiment_hash=experiment_hash,
            )
            (historical if stale else current).append(row)
        return current, historical

    if args.action == "recommend":
        registry = validate_registry()
        lines = [f"Profile: {args.profile or 'active'}", "", "Advisory only. No profile was changed.", ""]
        for row in registry["experiments"]:
            capability = str(row.get("capability") or "")
            stored = store.capability_attempts(experiment_id=str(row.get("id")))
            stored = [item for item in stored if item.get("comparison") != "update"]
            current, historical = _current(capability, stored)
            chosen = stored if args.history else current
            chosen = select_evidence(chosen, getattr(args, "source", "observed"))
            if not _eligible(capability):
                state = "INELIGIBLE"
            else:
                stats = summarize_records(chosen, policy=policy)
                state = recommend(stats, policy, stale=bool(historical) and not current and not args.history)
            lines.append(f"{capability}  {row.get('task_class')}  {state}")
        text = "\n".join(lines)
        print(text)
        return 0
    rows = store.capability_attempts()
    rows = [row for row in rows if row.get("capability_id") == args.capability]
    if not args.history:
        rows = [row for row in rows if row.get("comparison") != "update"]
    if args.task_class:
        rows = [row for row in rows if row.get("task_class") == args.task_class]
    current_rows, historical_rows = _current(args.capability, rows)
    chosen = rows if args.history else current_rows
    chosen = select_evidence(chosen, getattr(args, "source", "observed"))
    stats = summarize_records(chosen, policy=policy)
    try:
        experiment = find_experiment(args.capability, task_class=args.task_class or None)
        task_class = str(experiment.get("task_class"))
    except KeyError:
        task_class = args.task_class or "unknown"
    if not _eligible(args.capability):
        state = "INELIGIBLE"
    else:
        state = recommend(stats, policy, stale=bool(historical_rows) and not current_rows and not args.history)
    if args.action == "explain":
        text = "\n".join(explain(args.capability, task_class, stats, policy, state))
        if args.history:
            text += f"\nHistorical rows included: {len(historical_rows)}"
        else:
            text += f"\nExcluded stale rows: {len(historical_rows)}"
    elif args.action == "compare":
        text = "\n".join(
            [
                args.capability,
                f"task class {task_class}",
                f"success delta {stats.get('success_delta')}",
                f"token delta {stats.get('median_input_token_delta')}",
                f"latency delta {stats.get('median_duration_delta')}",
                f"confidence {stats.get('confidence')}",
                f"recommendation {state}",
            ]
        )
    else:
        text = "\n".join(explain(args.capability, task_class, stats, policy, state))
    if args.json:
        print(json.dumps({"recommendation": state, "stats": stats, "task_class": task_class, "excluded_stale": len(historical_rows)}, indent=2, default=str))
    else:
        print(text)
    return 0


def cmd_bundles(argv: list[str]) -> int:
    from dots_agent.capabilities.bundles import audit_bundles, load_bundles, permission_union, plan_bundle

    parser = argparse.ArgumentParser(prog="dots agent bundles")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    sub.add_parser("status")
    sub.add_parser("audit")
    show = sub.add_parser("show")
    show.add_argument("bundle_id")
    plan = sub.add_parser("plan")
    plan.add_argument("bundle_id")
    plan.add_argument("--profile", default="")
    args = parser.parse_args(argv)
    if args.action == "audit":
        report = audit_bundles()
        for item in report["errors"]:
            print(f"ERROR {item}")
        print(f"errors={len(report['errors'])} warnings={len(report['warnings'])}")
        return 1 if report["errors"] else 0
    rows = load_bundles()
    if args.action == "list":
        if not rows:
            print("No production bundles are curated.")
        for row in rows:
            print(row.get("id"))
        return 0
    if args.action == "status":
        report = audit_bundles(rows)
        print(f"bundles {len(rows)}")
        print(f"errors {len(report['errors'])}")
        print("No changes made.")
        return 0
    if args.action == "show":
        row = next((item for item in rows if item.get("id") == args.bundle_id), None)
        if row is None:
            print(f"unknown bundle: {args.bundle_id}", file=sys.stderr)
            return 1
        print(json.dumps({"bundle": row, "permissions": permission_union(row)}, indent=2))
        return 0
    planned = plan_bundle(args.bundle_id, desired_skills=set(), desired_mcp=set())
    print(json.dumps(planned, indent=2))
    print("No changes made.")
    return 0 if planned.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return cmd_capabilities(False)
    head = argv[0]
    if head in {"-h", "--help"}:
        print("usage: dots agent capabilities | dots skills | dots mcp | dots check runtimes")
        return 0
    if head == "capabilities":
        rest = argv[1:]
        if rest and rest[0] in {"eval", "results", "compare", "explain", "recommend", "calibrate", "models"}:
            return cmd_intelligence(rest)
        parser = argparse.ArgumentParser(prog="dots agent capabilities")
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--profile", default="")
        parsed = parser.parse_args(rest)
        return cmd_capabilities(parsed.json, parsed.profile or None)
    if head == "bundles":
        return cmd_bundles(argv[1:])
    if head == "runtimes":
        parser = argparse.ArgumentParser(prog="dots check runtimes")
        parser.add_argument("--profile", default="")
        parsed = parser.parse_args(argv[1:])
        return cmd_runtimes(parsed.profile or None)
    if head == "doctor":
        for key, value in doctor_lines():
            print(f"{key:28} {value}")
        return 0
    if head == "skills":
        return cmd_skills(argv[1:])
    if head == "mcp":
        return cmd_mcp(argv[1:])
    if head == "satisfies":
        return 0 if satisfies_constraint(argv[1], argv[2]) else 1
    print(f"unknown capabilities command: {head}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
