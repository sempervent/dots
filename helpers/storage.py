#!/usr/bin/env python3
"""SPATIUM storage auditor. Default is read-only. Cleanup requires --yes."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None


SCHEMA = "dots.storage.v1"
REGENERABLE_NAMES = {
    "target",
    "cargo-target",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "dist",
    "build",
}
CACHE_HINTS = (
    "/.cache/",
    "/Caches/",
    "huggingface",
    "/.ollama",
    "/.npm",
    "/.cargo/registry",
    "/.cache/uv",
    "Homebrew",
)
PROTECTED_NAMES = {".git"}
REFUSE_DEFAULT = {
    Path("/"),
    Path("/Users"),
    Path("/home"),
    Path("/opt"),
    Path("/usr"),
    Path("/var"),
    Path("/System"),
    Path("/Library"),
}


def expand(path: str, home: Path) -> Path:
    if path.startswith("~/"):
        return home / path[2:]
    if path == "~":
        return home
    return Path(path)


def load_policy(repo: Path, home: Path) -> dict:
    data = {
        "thresholds_gib": {
            "normal": 150,
            "watch": 100,
            "warning": 50,
            "critical": 25,
        },
        "scan": {
            "roots": ["~/dev", "~/.cache", "~/.local"],
            "darwin_roots": ["~/Library/Caches", "~/.Trash"],
            "linux_roots": ["~/.local/share/Trash"],
            "known": [],
            "max_depth": 5,
            "min_report_mib": 64,
        },
        "protected": {
            "names": [".git", "src", "docs", "evidence"],
            "refuse_roots": [str(p) for p in REFUSE_DEFAULT],
        },
        "classify": {"active_markers": ["sempervent-baseline-artifacts"]},
    }
    for candidate in (repo / "configs" / "storage.toml", home / ".config" / "dots" / "storage.toml"):
        if tomllib and candidate.is_file():
            loaded = tomllib.loads(candidate.read_text())
            for key, value in loaded.items():
                if isinstance(value, dict) and isinstance(data.get(key), dict):
                    data[key].update(value)
                else:
                    data[key] = value
    scan = data.setdefault("scan", {})
    extra_key = "darwin_roots" if sys.platform == "darwin" else "linux_roots"
    roots = list(scan.get("roots") or [])
    for item in scan.get(extra_key) or []:
        if item not in roots:
            roots.append(item)
    scan["roots"] = roots
    return data


def disk_status(path: Path, thresholds: dict) -> dict:
    usage = shutil.disk_usage(path)
    avail_gib = usage.free / (1024**3)
    if avail_gib >= thresholds["normal"]:
        level = "normal"
    elif avail_gib >= thresholds["watch"]:
        level = "watch"
    elif avail_gib >= thresholds["warning"]:
        level = "warning"
    elif avail_gib >= thresholds["critical"]:
        level = "critical"
    else:
        level = "emergency"
    return {
        "path": str(path),
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "available_bytes": usage.free,
        "available_gib": round(avail_gib, 2),
        "level": level,
        "thresholds_gib": thresholds,
    }


def is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def dir_size(path: Path) -> int:
    if path.is_symlink():
        return 0
    du = shutil.which("du")
    if du and path.exists():
        try:
            proc = subprocess.run(
                [du, "-sk", str(path)],
                check=False,
                capture_output=True,
                text=True,
            )
            out = proc.stdout.split()
            if out:
                return int(out[0]) * 1024
        except (OSError, ValueError, IndexError):
            pass
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not Path(root, d).is_symlink()]
        for name in files:
            fp = Path(root, name)
            try:
                if fp.is_symlink():
                    continue
                total += fp.stat().st_size
            except OSError:
                continue
    return total


def classify(path: Path, policy: dict) -> str:
    name = path.name
    text = str(path)
    markers = policy.get("classify", {}).get("active_markers") or []
    if any(marker.lower() in text.lower() for marker in markers):
        return "active_workload"
    if name in {".git"} or "/.git/" in text + "/":
        return "source_or_vcs"
    if name in REGENERABLE_NAMES:
        return "regenerable_artifact"
    if any(hint.lower() in text.lower() for hint in CACHE_HINTS):
        return "regenerable_artifact"
    if name in {".Trash", "Trash"} or text.endswith("/.Trash"):
        return "archive_candidate"
    if (
        "Application Support" in text
        or name in {".cursor", ".config"}
        or "/.local/state/dots" in text
        or "/.local/share/dots" in text
    ):
        return "persistent_application_state"
    return "unknown_or_operator_review"


def active_workload(path: Path, policy: dict) -> bool:
    if classify(path, policy) == "active_workload":
        return True
    for marker in (".dots-active", "DOTS_ACTIVE"):
        if (path / marker).exists():
            return True
    return False


def interesting_dir(path: Path) -> bool:
    name = path.name
    return name in REGENERABLE_NAMES or name in {
        ".Trash",
        "Trash",
        ".git",
        "sempervent-baseline-artifacts",
        ".ollama",
        ".cursor",
        ".npm",
        ".cargo",
    }


def record_finding(findings: list[dict], seen: set[Path], path: Path, policy: dict, min_bytes: int) -> None:
    resolved = path.resolve() if path.exists() and not path.is_symlink() else path
    if resolved in seen:
        return
    seen.add(resolved)
    size = dir_size(path)
    klass = classify(path, policy)
    if size < min_bytes and klass not in {"active_workload"} and path.name not in {
        "sempervent-baseline-artifacts",
        ".Trash",
        "Trash",
    }:
        if not interesting_dir(path) and klass != "source_or_vcs":
            return
        if size < min_bytes and klass != "active_workload":
            return
    findings.append(
        {
            "path": str(path),
            "bytes": size,
            "class": klass,
            "active": active_workload(path, policy),
        }
    )


def scan(policy: dict, home: Path, extra_roots: list[Path]) -> list[dict]:
    max_depth = int(policy["scan"].get("max_depth", 5))
    min_bytes = int(policy["scan"].get("min_report_mib", 64)) * 1024 * 1024
    roots = [expand(r, home) for r in policy["scan"].get("roots", [])] + extra_roots
    findings: list[dict] = []
    seen: set[Path] = set()
    for known in policy["scan"].get("known") or []:
        candidate = expand(known, home)
        if candidate.exists() and not candidate.is_symlink():
            record_finding(findings, seen, candidate, policy, min_bytes)
    for root in roots:
        if not root.exists() or root.is_symlink():
            continue
        root_resolved = root.resolve()
        record_finding(findings, seen, root, policy, min_bytes)
        for dirpath, dirnames, _filenames in os.walk(root, followlinks=False):
            current = Path(dirpath)
            try:
                depth = len(current.relative_to(root).parts)
            except ValueError:
                dirnames[:] = []
                continue
            kept = []
            for name in list(dirnames):
                child = current / name
                if child.is_symlink():
                    continue
                kept.append(name)
            dirnames[:] = kept
            if depth > max_depth:
                dirnames[:] = []
                continue
            if current != root and (interesting_dir(current) or classify(current, policy) == "active_workload"):
                record_finding(findings, seen, current, policy, min_bytes)
                if current.name in REGENERABLE_NAMES or current.name == ".git":
                    dirnames[:] = []
                    continue
            if not is_relative_to(current, home) and not is_relative_to(current, root_resolved):
                dirnames[:] = []
    findings.sort(key=lambda item: item["bytes"], reverse=True)
    return findings


def refuse_path(path: Path, home: Path, policy: dict) -> str | None:
    if path.is_symlink():
        return "refusing symlink path"
    try:
        resolved = path.resolve()
    except OSError:
        return "path could not be resolved"
    refuse = {Path(p) for p in policy.get("protected", {}).get("refuse_roots", [])}
    refuse.update({home.resolve(), (home / "dev").resolve()})
    if resolved in refuse or resolved in REFUSE_DEFAULT:
        return "refusing dangerous root"
    if not is_relative_to(resolved, home):
        return "path is outside HOME"
    if ".git" in resolved.parts:
        return "refusing Git metadata"
    protected = set(policy.get("protected", {}).get("names") or []) | PROTECTED_NAMES
    if resolved.name in protected:
        return "refusing protected name"
    klass = classify(resolved, policy)
    if klass == "active_workload" or active_workload(resolved, policy):
        return "refusing active workload"
    if klass not in {"regenerable_artifact", "archive_candidate"}:
        return "path is not classified as regenerable"
    return None


def cleanup(paths: list[Path], home: Path, policy: dict, apply: bool) -> dict:
    planned = []
    refused = []
    recovered = 0
    for path in paths:
        reason = refuse_path(path, home, policy)
        size = dir_size(path) if path.exists() else 0
        entry = {"path": str(path), "bytes": size, "reason": reason}
        if reason:
            refused.append(entry)
            continue
        planned.append(entry)
        if apply:
            before = shutil.disk_usage(home).free
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            elif path.is_file() and not path.is_symlink():
                path.unlink()
            after = shutil.disk_usage(home).free
            recovered += max(0, after - before)
    return {
        "schema": SCHEMA,
        "dry_run": not apply,
        "planned": planned,
        "refused": refused,
        "recovered_bytes": recovered if apply else 0,
    }


def render_human(report: dict) -> str:
    lines = [
        f"Storage level: {report['disk']['level']} ({report['disk']['available_gib']} GiB available)",
        f"Findings: {len(report['findings'])}",
    ]
    for item in report["findings"][:40]:
        gib = item["bytes"] / (1024**3)
        lines.append(f"  {item['class']:28} {gib:8.2f} GiB  {item['path']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="dots storage")
    parser.add_argument("action", nargs="?", default="audit", choices=["audit", "cleanup", "preflight"])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--root", action="append", default=[])
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--require-gib", type=float, default=None)
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--min-mib", type=int, default=None)
    args = parser.parse_args(argv)

    home = Path(os.environ.get("HOME", str(Path.home())))
    repo = Path(args.repo)
    policy = load_policy(repo, home)
    if args.min_mib is not None:
        policy["scan"]["min_report_mib"] = args.min_mib
    disk = disk_status(home, policy["thresholds_gib"])

    if args.action == "preflight":
        need = args.require_gib if args.require_gib is not None else policy["thresholds_gib"]["warning"]
        ok = disk["available_gib"] >= need
        report = {"schema": SCHEMA, "disk": disk, "required_gib": need, "ok": ok}
        if args.json:
            json.dump(report, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            state = "OK" if ok else "BLOCKED"
            print(f"{state}: {disk['available_gib']} GiB available; preflight requires {need} GiB")
        return 0 if ok else 2

    extra = [expand(r, home) if r.startswith("~") else Path(r).expanduser() for r in args.root]
    findings = scan(policy, home, extra)
    report = {
        "schema": SCHEMA,
        "generated_unix": int(time.time()),
        "disk": disk,
        "findings": findings,
        "read_only": True,
    }

    if args.action == "audit":
        if args.json:
            json.dump(report, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            sys.stdout.write(render_human(report))
        return 0

    if not args.path:
        print("Error: cleanup requires --path", file=sys.stderr)
        return 2
    apply = bool(args.yes) and not args.dry_run
    if args.yes and args.dry_run:
        apply = False
    if not args.yes and not args.dry_run:
        print("Error: cleanup defaults to dry-run; pass --dry-run or --yes", file=sys.stderr)
        args.dry_run = True
        apply = False
    result = cleanup([expand(p, home) if p.startswith("~") else Path(p).expanduser() for p in args.path], home, policy, apply)
    result["disk"] = disk
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        mode = "APPLY" if apply else "DRY-RUN"
        print(f"Cleanup {mode}")
        for item in result["planned"]:
            print(f"  PLAN {item['bytes']} {item['path']}")
        for item in result["refused"]:
            print(f"  REFUSE {item['reason']}: {item['path']}")
        if apply:
            print(f"Recovered bytes: {result['recovered_bytes']}")
    return 1 if result["refused"] and not result["planned"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
