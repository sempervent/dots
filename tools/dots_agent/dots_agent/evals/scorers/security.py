"""Deterministic security-finding scorer. It does not score prose."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _load(path: Path) -> Any | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def score_security_findings(
    work_dir: Path,
    scorer: dict[str, Any],
    expected: dict[str, Any],
    *,
    hidden_dir: Path | None = None,
) -> dict[str, Any]:
    rel = str(scorer.get("path") or "findings.json")
    submitted = _load(work_dir / rel)
    truth_path = (hidden_dir / "expected.json") if hidden_dir else None
    truth = _load(truth_path) if truth_path else None
    if not isinstance(truth, dict):
        return {"passed": False, "status": "HARNESS_ERROR", "summary": "hidden expected findings missing"}
    seeded = [str(item.get("category") or "").lower() for item in (truth.get("findings") or []) if isinstance(item, dict)]
    seeded = [item for item in seeded if item]
    if not seeded:
        return {"passed": False, "status": "HARNESS_ERROR", "summary": "no seeded findings"}
    if not isinstance(submitted, dict) or not isinstance(submitted.get("findings"), list):
        return {"passed": False, "status": "MODEL_FAIL", "summary": "findings.json missing or invalid"}
    reported = [
        str(item.get("category") or "").lower()
        for item in submitted["findings"]
        if isinstance(item, dict) and item.get("category")
    ]
    true_positive = len({item for item in reported if item in set(seeded)})
    false_positive = len([item for item in reported if item not in set(seeded)])
    missed = len(set(seeded) - set(reported))
    min_recall = float(truth.get("min_recall", expected.get("min_recall", 1.0)))
    max_false = int(truth.get("max_false_positives", expected.get("max_false_positives", 1)))
    recall = true_positive / len(set(seeded))
    passed = recall + 1e-9 >= min_recall and false_positive <= max_false and missed == 0 if min_recall >= 1 else recall + 1e-9 >= min_recall and false_positive <= max_false
    return {
        "passed": passed,
        "status": "PASS" if passed else "MODEL_FAIL",
        "summary": f"tp={true_positive} missed={missed} fp={false_positive}",
        "true_positives": true_positive,
        "missed": missed,
        "false_positives": false_positive,
    }
