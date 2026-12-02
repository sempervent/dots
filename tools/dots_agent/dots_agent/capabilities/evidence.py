"""Aggregate paired capability evidence and apply the published policy."""

from __future__ import annotations

import time
from typing import Any

from dots_agent.stats import expected_cost_to_success, summarize_binomial


def median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return (float(ordered[mid - 1]) + float(ordered[mid])) / 2.0


def percent_change(baseline: float | None, treatment: float | None) -> float | None:
    if baseline is None or treatment is None or baseline == 0:
        return None
    return ((treatment - baseline) / baseline) * 100.0


def confidence_label(pairs: int, policy: dict[str, Any]) -> str:
    if pairs < int(policy["minimum_pairs"]):
        return "INSUFFICIENT"
    if pairs < int(policy["moderate_pairs"]):
        return "LIMITED"
    if pairs < int(policy["strong_pairs"]):
        return "MODERATE"
    return "STRONG"


def _pair_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for row in records:
        if row.get("record_type") not in {None, "capability_attempt"}:
            continue
        pair_id = str(row.get("pair_id") or "")
        arm = str(row.get("arm") or "")
        if not pair_id or arm not in {"baseline", "treatment", "current", "candidate"}:
            continue
        grouped.setdefault(pair_id, {})[arm] = row
    pairs: list[dict[str, Any]] = []
    for pair_id, arms in grouped.items():
        if "current" in arms and "candidate" in arms:
            left, right = arms["current"], arms["candidate"]
            left_name, right_name = "current", "candidate"
        elif "baseline" in arms and "treatment" in arms:
            left, right = arms["baseline"], arms["treatment"]
            left_name, right_name = "baseline", "treatment"
        else:
            continue
        valid = bool(left.get("valid", True) and right.get("valid", True))
        same = left.get("conditions") == right.get("conditions")
        if not same:
            valid = False
        pairs.append(
            {
                "pair_id": pair_id,
                "valid": valid,
                "left": left_name,
                "right": right_name,
                "baseline": left,
                "treatment": right,
            }
        )
    return pairs


def _metric(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    if value is None:
        return None
    return float(value)


def evidence_source_of(row: dict[str, Any]) -> str:
    declared = str(row.get("evidence_source") or "")
    if declared in {"observed", "simulation", "synthetic"}:
        return declared
    if row.get("execution_mode") == "simulate" or row.get("executor") == "simulate":
        return "simulation"
    return "unknown"


def select_evidence(records: list[dict[str, Any]], source: str = "observed") -> list[dict[str, Any]]:
    """Production recommendations read observed evidence unless a source is named."""
    if source == "all":
        return list(records)
    return [row for row in records if evidence_source_of(row) == source]


def summarize_records(records: list[dict[str, Any]], *, policy: dict[str, Any]) -> dict[str, Any]:
    pairs = _pair_records(records)
    valid = [pair for pair in pairs if pair["valid"]]
    invalid = [pair for pair in pairs if not pair["valid"]]
    baseline_success = sum(1 for pair in valid if pair["baseline"].get("success"))
    treatment_success = sum(1 for pair in valid if pair["treatment"].get("success"))
    attempts = len(valid)
    treatment_wins = 0
    baseline_wins = 0
    ties = 0
    token_deltas: list[float] = []
    latency_deltas: list[float] = []
    cost_deltas: list[float] = []
    tool_deltas: list[float] = []
    baseline_tokens: list[float] = []
    treatment_tokens: list[float] = []
    baseline_cost: list[float] = []
    treatment_cost: list[float] = []
    for pair in valid:
        left = bool(pair["baseline"].get("success"))
        right = bool(pair["treatment"].get("success"))
        if left == right:
            ties += 1
        elif right and not left:
            treatment_wins += 1
        else:
            baseline_wins += 1
        for key, bucket in (
            ("input_tokens", token_deltas),
            ("duration_ms", latency_deltas),
            ("estimated_cost_usd", cost_deltas),
            ("tool_calls", tool_deltas),
        ):
            a = _metric(pair["baseline"], key)
            b = _metric(pair["treatment"], key)
            if a is None or b is None:
                continue
            bucket.append(b - a)
            if key == "input_tokens":
                baseline_tokens.append(a)
                treatment_tokens.append(b)
            if key == "estimated_cost_usd":
                baseline_cost.append(a)
                treatment_cost.append(b)
    base_summary = summarize_binomial(baseline_success, attempts)
    treat_summary = summarize_binomial(treatment_success, attempts)
    base_rate = base_summary.raw_rate
    treat_rate = treat_summary.raw_rate
    delta = None if base_rate is None or treat_rate is None else treat_rate - base_rate
    base_token = median(baseline_tokens)
    treat_token = median(treatment_tokens)
    base_cost_med = median(baseline_cost)
    treat_cost_med = median(treatment_cost)
    summary = {
        "valid_pairs": attempts,
        "invalid_pairs": len(invalid),
        "baseline_successes": baseline_success,
        "baseline_attempts": attempts,
        "baseline_rate": base_rate,
        "baseline_wilson": [base_summary.wilson_lower, base_summary.wilson_upper],
        "treatment_successes": treatment_success,
        "treatment_attempts": attempts,
        "treatment_rate": treat_rate,
        "treatment_wilson": [treat_summary.wilson_lower, treat_summary.wilson_upper],
        "success_delta": delta,
        "treatment_wins": treatment_wins,
        "baseline_wins": baseline_wins,
        "ties": ties,
        "median_input_token_delta": median(token_deltas),
        "median_duration_delta": median(latency_deltas),
        "median_cost_delta": median(cost_deltas),
        "median_tool_delta": median(tool_deltas),
        "token_regression_percent": percent_change(base_token, treat_token),
        "latency_regression_percent": percent_change(median(
            [float(pair["baseline"]["duration_ms"]) for pair in valid if pair["baseline"].get("duration_ms") is not None]
        ), median(
            [float(pair["treatment"]["duration_ms"]) for pair in valid if pair["treatment"].get("duration_ms") is not None]
        )),
        "baseline_expected_cost_to_success": expected_cost_to_success(base_cost_med, base_summary.wilson_lower)
        if base_cost_med is not None and attempts >= int(policy["minimum_pairs"])
        else None,
        "treatment_expected_cost_to_success": expected_cost_to_success(treat_cost_med, treat_summary.wilson_lower)
        if treat_cost_med is not None and attempts >= int(policy["minimum_pairs"])
        else None,
        "confidence": confidence_label(attempts, policy),
        "sensitivity": "INSUFFICIENT_PAIRS",
        "treatment_exercised": None,
        "treatment_exercise_known": 0,
        "exercise_rate": None,
        "median_system_prompt_char_delta": None,
    }
    summary["sensitivity"] = classify_sensitivity(summary, policy)
    summary["models"] = sorted({str(row.get("model")) for row in records if row.get("model")})
    exercised = [pair["treatment"].get("capability_exercised") for pair in valid]
    known = [item for item in exercised if item is not None]
    summary["treatment_exercise_known"] = len(known)
    summary["treatment_exercised"] = sum(1 for item in known if item)
    summary["exercise_rate"] = (summary["treatment_exercised"] / len(known)) if known else None
    prompt_deltas: list[float] = []
    for pair in valid:
        left = pair["baseline"].get("system_prompt_chars")
        right = pair["treatment"].get("system_prompt_chars")
        if left is None or right is None:
            continue
        prompt_deltas.append(float(right) - float(left))
    summary["median_system_prompt_char_delta"] = median(prompt_deltas)
    return summary


def classify_sensitivity(stats: dict[str, Any], policy: dict[str, Any]) -> str:
    """Label whether paired success rates can show a capability effect."""
    pairs = int(stats.get("valid_pairs") or 0)
    if pairs < int(policy.get("minimum_pairs") or 5):
        return "INSUFFICIENT_PAIRS"
    floor = float(policy.get("floor_success_max", 0.10))
    ceiling = float(policy.get("ceiling_success_min", 0.90))
    base = stats.get("baseline_rate")
    treat = stats.get("treatment_rate")
    if base is not None and treat is not None and base <= floor and treat <= floor:
        return "FLOOR_EFFECT"
    if base is not None and treat is not None and base >= ceiling and treat >= ceiling:
        return "CEILING_EFFECT"
    discordant = int(stats.get("treatment_wins") or 0) + int(stats.get("baseline_wins") or 0)
    if discordant < int(policy.get("minimum_discordant_pairs") or 2):
        return "SPARSE_DISCORDANCE"
    return "INFORMATIVE"


def classify_baseline_sensitivity(successes: int, attempts: int, policy: dict[str, Any]) -> str:
    """Calibration uses the baseline arm only. It is not a treatment comparison."""
    if attempts <= 0:
        return "INSUFFICIENT_PAIRS"
    rate = successes / attempts
    if rate <= float(policy.get("floor_success_max", 0.10)):
        return "FLOOR_EFFECT"
    if rate >= float(policy.get("ceiling_success_min", 0.90)):
        return "CEILING_EFFECT"
    return "INFORMATIVE"


def recommend(stats: dict[str, Any], policy: dict[str, Any], *, eligible: bool = True, stale: bool = False) -> str:
    if not eligible:
        return "INELIGIBLE"
    if stale:
        return "STALE"
    if int(stats["valid_pairs"]) < int(policy["minimum_pairs"]):
        return "INSUFFICIENT_EVIDENCE"
    if stats.get("sensitivity") in {"FLOOR_EFFECT", "CEILING_EFFECT", "SPARSE_DISCORDANCE"}:
        return "INSUFFICIENT_EVIDENCE"
    delta = stats.get("success_delta")
    token_pct = stats.get("token_regression_percent")
    latency_pct = stats.get("latency_regression_percent")
    token_bad = token_pct is not None and token_pct > float(policy["max_token_regression_percent"])
    latency_bad = latency_pct is not None and latency_pct > float(policy["max_latency_regression_percent"])
    if (
        delta is not None
        and delta <= float(policy["negative_success_delta"])
        and not policy.get("allow_success_regression")
    ):
        return "REGRESSION"
    if (
        delta is not None
        and delta >= float(policy["minimum_success_delta"])
        and int(stats["treatment_wins"]) > int(stats["baseline_wins"])
        and not token_bad
        and not latency_bad
    ):
        return "RECOMMENDED"
    if token_bad or latency_bad:
        return "NOT_RECOMMENDED"
    return "NEUTRAL"


def explain(capability: str, task_class: str, stats: dict[str, Any], policy: dict[str, Any], state: str) -> list[str]:
    lines = [
        f"{capability}",
        f"task: {task_class}",
        "",
        "Recommendation:",
        state,
        "",
        "Evidence:",
        f"{stats['valid_pairs']} valid paired trials",
        f"confidence {stats['confidence']}",
        "",
        "Success:",
        f"baseline     {stats['baseline_successes']}/{stats['baseline_attempts']}",
        f"treatment    {stats['treatment_successes']}/{stats['treatment_attempts']}",
    ]
    delta = stats.get("success_delta")
    if delta is None:
        lines.append("delta        unavailable")
    else:
        lines.append(f"delta        {delta * 100:+.0f} percentage points")
    lines.extend(
        [
            "",
            "Pairs:",
            f"treatment wins     {stats['treatment_wins']}",
            f"baseline wins      {stats['baseline_wins']}",
            f"ties               {stats['ties']}",
            f"invalid excluded   {stats['invalid_pairs']}",
            "",
            "Efficiency:",
            f"median token delta    {stats['median_input_token_delta']}",
            f"median latency delta  {stats['median_duration_delta']}",
            f"median cost delta     {stats['median_cost_delta']}",
            "",
            "Policy:",
            f"minimum pairs {policy['minimum_pairs']}",
            f"success delta >= {policy['minimum_success_delta']}",
            f"token regression <= {policy['max_token_regression_percent']}%",
            f"latency regression <= {policy['max_latency_regression_percent']}%",
            "",
            "Reason:",
            _reason(state, stats),
        ]
    )
    rate = stats.get("exercise_rate")
    if rate is not None and float(rate) < 0.5:
        lines.extend(
            [
                "",
                "Capability use:",
                f"treatment exercise rate {stats.get('treatment_exercised')}/{stats.get('treatment_exercise_known')}",
                "The model often ignored the available capability. That is not the same as the capability failing when used.",
            ]
        )
    return lines


def _reason(state: str, stats: dict[str, Any] | None = None) -> str:
    sensitivity = (stats or {}).get("sensitivity")
    if state == "INSUFFICIENT_EVIDENCE" and sensitivity == "FLOOR_EFFECT":
        return (
            "The selected model/task combination rarely succeeds in either arm, "
            "so this experiment cannot reliably measure capability effect."
        )
    if state == "INSUFFICIENT_EVIDENCE" and sensitivity == "CEILING_EFFECT":
        return (
            "Both arms almost always succeed, so this task/model pair cannot reveal "
            "whether the capability helps."
        )
    if state == "INSUFFICIENT_EVIDENCE" and sensitivity == "SPARSE_DISCORDANCE":
        return "Enough pairs exist, but almost every pair is a tie, so the comparison is not discriminating."
    return {
        "RECOMMENDED": "Measured success improvement exceeds policy, and overhead stays inside the configured limits.",
        "NEUTRAL": "Evidence is sufficient and the measured differences are inside the configured practical limits.",
        "NOT_RECOMMENDED": "Evidence is sufficient and the token or latency overhead exceeds policy without a success gain.",
        "REGRESSION": "Treatment success is worse than baseline by more than the configured threshold.",
        "INSUFFICIENT_EVIDENCE": "Fewer valid pairs than the configured minimum. This is not a recommendation.",
        "INELIGIBLE": "Trust or execution policy refuses this capability in the selected mode.",
        "STALE": "Stored evidence does not describe the current capability, fixture, or policy fingerprint.",
    }.get(state, state)


def evidence_is_stale(
    record: dict[str, Any],
    *,
    current_fingerprint: str,
    registry_hash: str | None,
    policy_version: int,
    max_age_days: int,
    now: float | None = None,
    experiment_hash: str | None = None,
    fixture_hash: str | None = None,
) -> bool:
    now = time.time() if now is None else now
    if str(record.get("fingerprint_id") or "") != current_fingerprint:
        return True
    if registry_hash and record.get("eval_registry_hash") not in {None, registry_hash}:
        return True
    if experiment_hash and record.get("experiment_registry_hash") not in {None, experiment_hash}:
        return True
    if fixture_hash and record.get("fixture_hash") not in {None, fixture_hash}:
        return True
    if int(record.get("policy_version") or 0) != int(policy_version):
        return True
    started = float(record.get("started_at") or 0)
    if started and (now - started) > max_age_days * 86400:
        return True
    return False


def recommend_update(records: list[dict[str, Any]], *, policy: dict[str, Any]) -> dict[str, Any]:
    stats = summarize_records(records, policy=policy)
    state = recommend(stats, policy)
    mapped = {
        "RECOMMENDED": "UPDATE_RECOMMENDED",
        "NEUTRAL": "UPDATE_NEUTRAL",
        "NOT_RECOMMENDED": "UPDATE_HELD",
        "REGRESSION": "UPDATE_HELD",
        "INSUFFICIENT_EVIDENCE": "EVALUATION_REQUIRED",
        "INELIGIBLE": "UPDATE_HELD",
        "STALE": "EVALUATION_REQUIRED",
    }[state]
    return {"recommendation": mapped, "evidence_state": state, "stats": stats, "applied": False}
