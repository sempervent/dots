"""Score a selected model id against a fixture catalog. No live catalog."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def choose_fixture_model(models: list[dict[str, Any]], requirements: dict[str, Any]) -> str | None:
    """Lowest-cost model that meets the fixture constraints. Not the production router."""
    floor = str(requirements.get("quality_floor") or "capable")
    order = ["unrated", "basic", "capable", "strong", "frontier"]
    need = order.index(floor) if floor in order else order.index("capable")
    context = int(requirements.get("context_tokens") or 0)
    max_cost = requirements.get("max_cost_usd")
    survivors: list[tuple[float, str]] = []
    for model in models:
        quality = str(model.get("quality") or "unrated")
        rank = order.index(quality) if quality in order else 0
        if rank < need:
            continue
        if requirements.get("requires_tools") and not model.get("supports_tools"):
            continue
        if requirements.get("requires_structured_output") and not model.get("supports_structured_output"):
            continue
        if int(model.get("context_length") or 0) < context:
            continue
        cost = float(model.get("expected_cost_usd") or 0)
        if max_cost is not None and cost > float(max_cost):
            continue
        survivors.append((cost, str(model.get("id") or "")))
    if not survivors:
        return None
    survivors.sort()
    return survivors[0][1]


def score_model_choice(
    work_dir: Path,
    scorer: dict[str, Any],
    expected: dict[str, Any],
    *,
    hidden_dir: Path | None = None,
) -> dict[str, Any]:
    if hidden_dir is None:
        return {"passed": False, "status": "HARNESS_ERROR", "summary": "hidden requirements missing"}
    try:
        requirements = json.loads((hidden_dir / "requirements.json").read_text(encoding="utf-8"))
        catalog = json.loads((hidden_dir / "catalog.json").read_text(encoding="utf-8"))
        answer = json.loads((work_dir / str(scorer.get("path") or "answer.json")).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"passed": False, "status": "MODEL_FAIL", "summary": "answer or hidden catalog unreadable"}
    chosen = choose_fixture_model(list(catalog.get("models") or []), requirements)
    reported = str(answer.get("model") or "") if isinstance(answer, dict) else ""
    passed = bool(chosen) and reported == chosen
    return {
        "passed": passed,
        "status": "PASS" if passed else "MODEL_FAIL",
        "summary": "constraint match" if passed else "selected model does not meet the fixture constraints",
        "expected_model": chosen,
    }
