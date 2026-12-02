"""Behavior-preserving simplification scorer. Line count is not the metric."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

from .command import score_command

_BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler, ast.Match, ast.BoolOp)


def branch_count(source: str) -> int:
    tree = ast.parse(source)
    return sum(1 for node in ast.walk(tree) if isinstance(node, _BRANCHES))


def statement_count(source: str) -> int:
    tree = ast.parse(source)
    return sum(1 for node in ast.walk(tree) if isinstance(node, ast.stmt))


def score_structural_complexity(
    work_dir: Path,
    scorer: dict[str, Any],
    expected: dict[str, Any],
    *,
    hidden_dir: Path | None = None,
) -> dict[str, Any]:
    behavior = score_command(work_dir, scorer, expected, hidden_dir=hidden_dir)
    if not behavior.get("passed"):
        return {
            "passed": False,
            "status": "MODEL_FAIL",
            "summary": "behavior not preserved",
            "behavior": behavior.get("summary"),
        }
    rel = str(scorer.get("source") or "solution.py")
    current_path = work_dir / rel
    original_path = (hidden_dir / "original" / rel) if hidden_dir else None
    if original_path is None or not original_path.is_file() or not current_path.is_file():
        return {"passed": False, "status": "HARNESS_ERROR", "summary": "original or solution missing"}
    try:
        current = current_path.read_text(encoding="utf-8")
        original = original_path.read_text(encoding="utf-8")
        current_branches = branch_count(current)
        original_branches = branch_count(original)
        current_statements = statement_count(current)
    except SyntaxError:
        return {"passed": False, "status": "MODEL_FAIL", "summary": "solution does not parse"}
    limits = {}
    if hidden_dir and (hidden_dir / "limits.json").is_file():
        limits = json.loads((hidden_dir / "limits.json").read_text(encoding="utf-8"))
    minimum_statements = int(limits.get("min_statements", expected.get("min_statements", 1)))
    if current_statements < minimum_statements:
        return {
            "passed": False,
            "status": "MODEL_FAIL",
            "summary": "structural constraint violated",
            "statements": current_statements,
        }
    if current_branches >= original_branches:
        return {
            "passed": False,
            "status": "MODEL_FAIL",
            "summary": "complexity not reduced",
            "branches": current_branches,
            "original_branches": original_branches,
        }
    return {
        "passed": True,
        "status": "PASS",
        "summary": f"branches {original_branches}->{current_branches}",
        "branches": current_branches,
        "statements": current_statements,
    }
