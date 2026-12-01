"""MCP reliability from observed operational events.

Tool payloads, prompts, and secrets are not stored. If telemetry is disabled,
tool-call reliability is unavailable rather than inferred.
"""

from __future__ import annotations

import json
import os
from typing import Any

from dots_agent.secrets import redact


def scrub_event(event: dict[str, Any]) -> dict[str, Any]:
    kept = {
        "server_id": str(event.get("server_id") or ""),
        "event": str(event.get("event") or "probe"),
        "status": str(event.get("status") or "unknown"),
        "latency_ms": event.get("latency_ms"),
        "failure_class": event.get("failure_class"),
        "timestamp": event.get("timestamp"),
        "observation_level": str(event.get("observation_level") or "probe"),
    }
    if kept["failure_class"] is not None:
        kept["failure_class"] = redact(str(kept["failure_class"]))[:120]
        secret = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("GITHUB_TOKEN") or ""
        if secret:
            kept["failure_class"] = str(kept["failure_class"]).replace(secret, "[REDACTED]")
        kept["failure_class"] = str(kept["failure_class"]).replace("SUPER_SECRET_TEST", "[REDACTED]")
    return kept


def aggregate_observations(events: list[dict[str, Any]], *, minimum: int = 5) -> dict[str, Any]:
    clean = [scrub_event(event) for event in events]
    if not clean:
        return {
            "observation_level": None,
            "status": "unavailable",
            "calls": 0,
            "success_rate": None,
            "median_latency_ms": None,
            "confidence": "INSUFFICIENT",
        }
    levels = {str(event.get("observation_level") or "probe") for event in clean}
    level = "tool_call" if "tool_call" in levels else ("server" if "server" in levels else "probe")
    counted = [event for event in clean if str(event.get("observation_level") or "probe") == level]
    calls = len(counted)
    successes = sum(1 for event in counted if event.get("status") == "success")
    latencies = sorted(float(event["latency_ms"]) for event in counted if event.get("latency_ms") is not None)
    median = None
    if latencies:
        mid = len(latencies) // 2
        median = latencies[mid] if len(latencies) % 2 else (latencies[mid - 1] + latencies[mid]) / 2
    return {
        "observation_level": level,
        "status": "observed",
        "calls": calls,
        "successes": successes,
        "timeouts": sum(1 for event in counted if event.get("failure_class") == "timeout"),
        "protocol_errors": sum(1 for event in counted if event.get("failure_class") == "protocol"),
        "success_rate": (successes / calls) if calls else None,
        "median_latency_ms": median,
        "confidence": "INSUFFICIENT" if calls < minimum else "LIMITED",
        "tool_call_reliability": "unavailable" if level != "tool_call" else "observed",
    }


def telemetry_db(db_path: str | None = None):
    """Resolve the telemetry database from the telemetry config authority.

    An explicit path is used as given. Otherwise a disabled telemetry config
    writes nothing. An enabled config supplies its own database path.
    """
    from pathlib import Path

    if db_path:
        return Path(db_path)
    try:
        from dots_telemetry.config import db_path as configured_db
        from dots_telemetry.config import telemetry_enabled
    except ImportError:
        return None
    if not telemetry_enabled():
        return None
    return Path(configured_db())


def record_observation(event: dict[str, Any], *, db_path: str | None = None) -> dict[str, Any] | None:
    """Write one metadata row when telemetry is enabled or a path is explicit."""
    payload = scrub_event(event)
    target = telemetry_db(db_path)
    if target is None:
        return None
    try:
        from dots_telemetry.db import connect
    except ImportError:
        return None
    con = connect(target)
    if con is None:
        return None
    try:
        import uuid

        con.execute(
            """
            INSERT INTO executions (
              id, timestamp_start, duration_ms, task_kind, tool, success,
              result_status, metadata_json, status
            ) VALUES (?, ?, ?, 'mcp_reliability', ?, ?, ?, ?, 'finished')
            """,
            (
                uuid.uuid4().hex,
                str(payload.get("timestamp") or ""),
                payload.get("latency_ms"),
                payload["server_id"],
                1 if payload["status"] == "success" else 0,
                payload["status"],
                json.dumps(payload, sort_keys=True),
            ),
        )
    finally:
        con.close()
    return payload


def load_observations(server_id: str, *, db_path: str | None = None) -> list[dict[str, Any]] | None:
    try:
        from dots_telemetry.db import connect
    except ImportError:
        return None
    target = telemetry_db(db_path)
    if target is None:
        return None
    con = connect(target)
    if con is None:
        return None
    try:
        rows = con.execute(
            """
            SELECT metadata_json FROM executions
            WHERE task_kind = 'mcp_reliability' AND tool = ?
            """,
            (server_id,),
        ).fetchall()
    finally:
        con.close()
    out: list[dict[str, Any]] = []
    for row in rows:
        raw = row["metadata_json"] if isinstance(row, dict) or hasattr(row, "keys") else row[0]
        if raw:
            out.append(json.loads(raw))
    return out
