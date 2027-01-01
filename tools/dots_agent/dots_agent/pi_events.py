"""Summarize Pi RPC events. Unknown events are ignored.

Pi 1.5.0 (`@earendil-works/pi-coding-agent`) emits session events on RPC
stdout. This module reads only the fields that protocol actually carries.
It does not infer skill invocation from assistant text, and it does not
keep tool arguments, tool results, or prompts.
"""

from __future__ import annotations

from typing import Any


def _usage_numbers(usage: Any) -> dict[str, int | float | None]:
    if not isinstance(usage, dict):
        return {}
    out: dict[str, int | float | None] = {}
    input_tokens = usage.get("input", usage.get("inputTokens", usage.get("prompt_tokens")))
    output_tokens = usage.get("output", usage.get("outputTokens", usage.get("completion_tokens")))
    total = usage.get("totalTokens", usage.get("total_tokens", usage.get("total")))
    if input_tokens is not None:
        out["input"] = int(input_tokens)
    if output_tokens is not None:
        out["output"] = int(output_tokens)
    if total is not None:
        out["total"] = int(total)
    cost = usage.get("cost")
    if isinstance(cost, dict):
        total_cost = cost.get("total", cost.get("usd"))
        if total_cost is not None:
            out["cost"] = float(total_cost)
    elif isinstance(cost, (int, float)):
        out["cost"] = float(cost)
    return out


def _message_usage(event: dict[str, Any]) -> dict[str, int | float | None]:
    direct = _usage_numbers(event.get("usage"))
    if direct:
        return direct
    message = event.get("message")
    if isinstance(message, dict):
        return _usage_numbers(message.get("usage"))
    return {}


def classify_skill_path(path: str) -> dict[str, str] | None:
    """Classify a read path. Returns skill name or a references-relative name, never contents."""
    parts = [part for part in str(path).replace("\\", "/").split("/") if part and part != "."]
    if not parts:
        return None
    if parts[-1] == "SKILL.md" and len(parts) >= 2:
        return {"kind": "instructions", "skill": parts[-2]}
    if "references" in parts:
        index = parts.index("references")
        if index + 1 >= len(parts):
            return None
        return {"kind": "reference", "relative": "/".join(parts[index:])}
    return None


def _read_path(event: dict[str, Any]) -> str | None:
    args = event.get("args")
    if not isinstance(args, dict):
        return None
    for key in ("path", "file", "filePath", "file_path"):
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def attribute_mcp_tool(tool_name: str, known_servers: set[str] | None = None) -> dict[str, str] | None:
    """Attribute an MCP tool name without guessing an ambiguous server."""
    name = str(tool_name or "")
    if not name.startswith("mcp__"):
        return None
    rest = name[len("mcp__") :]
    known = {server.replace("-", "_"): server for server in (known_servers or set())}
    matches = [original for token, original in known.items() if rest == token or rest.startswith(token + "__")]
    if len(matches) == 1:
        server = matches[0]
        token = server.replace("-", "_")
        tool = rest[len(token) + 2 :] if rest.startswith(token + "__") else ""
        return {"server_id": server, "tool": tool, "observation_level": "tool_call"}
    parts = rest.split("__")
    if len(parts) == 2 and parts[0] and parts[1] and "_" not in parts[0]:
        return {"server_id": parts[0], "tool": parts[1], "observation_level": "tool_call"}
    return {"server_id": "unknown", "tool": rest, "observation_level": "tool"}


def summarize_pi_events(
    events: list[Any],
    *,
    known_servers: set[str] | None = None,
) -> dict[str, Any]:
    """Return metrics that Pi actually exposed. Missing metrics stay null."""
    diagnostics: list[str] = []
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    saw_usage = False
    cost: float | None = None
    tool_ends = 0
    saw_tool = False
    turns = 0
    saw_turn = False
    settled = False
    provider = None
    model = None
    skills_available: set[str] = set()
    skills_loaded: set[str] | None = None
    skills_invoked: set[str] | None = None
    mcp_servers: set[str] = set()
    mcp_calls: list[dict[str, Any]] = []
    last_snapshot: dict[str, int | float | None] = {}
    instructions: set[str] | None = None
    references: list[str] = []
    advertised: list[str] | None = None
    system_prompt_chars: int | None = None
    explicit_skill_command = False

    for event in events:
        if not isinstance(event, dict):
            diagnostics.append("malformed event")
            continue
        kind = str(event.get("type") or "")
        if kind in {"message_end"}:
            numbers = _message_usage(event)
            if numbers:
                saw_usage = True
                input_tokens += int(numbers.get("input") or 0)
                output_tokens += int(numbers.get("output") or 0)
                if numbers.get("total") is not None:
                    total_tokens += int(numbers["total"])
                if numbers.get("cost") is not None:
                    cost = float(cost or 0) + float(numbers["cost"])
        elif kind == "message_update":
            numbers = _message_usage(event)
            if numbers:
                last_snapshot = numbers
        elif kind == "tool_execution_end":
            saw_tool = True
            tool_ends += 1
            tool_name = str(event.get("toolName") or "")
            if tool_name in {"read", "Read"}:
                classified = classify_skill_path(_read_path(event) or "")
                instructions = set() if instructions is None else instructions
                if classified and classified["kind"] == "instructions":
                    instructions.add(classified["skill"])
                elif classified and classified["kind"] == "reference" and classified["relative"] not in references:
                    references.append(classified["relative"])
            attributed = attribute_mcp_tool(tool_name, known_servers)
            if attributed is not None:
                if attributed["server_id"] != "unknown":
                    mcp_servers.add(attributed["server_id"])
                mcp_calls.append(
                    {
                        "server_id": attributed["server_id"],
                        "tool": attributed["tool"],
                        "event": "tool_call",
                        "status": "error" if event.get("isError") else "success",
                        "latency_ms": event.get("durationMs"),
                        "failure_class": "tool_error" if event.get("isError") else None,
                        "observation_level": attributed["observation_level"],
                    }
                )
        elif kind == "tool_execution_start":
            saw_tool = True
            instructions = set() if instructions is None else instructions
            tool_name = str(event.get("toolName") or "")
            if tool_name in {"read", "Read"}:
                classified = classify_skill_path(_read_path(event) or "")
                instructions = set() if instructions is None else instructions
                if classified and classified["kind"] == "instructions":
                    instructions.add(classified["skill"])
                elif classified and classified["kind"] == "reference" and classified["relative"] not in references:
                    references.append(classified["relative"])
        elif kind == "before_agent_start":
            prompt = event.get("systemPrompt")
            if isinstance(prompt, str):
                system_prompt_chars = len(prompt)
            options = event.get("systemPromptOptions") if isinstance(event.get("systemPromptOptions"), dict) else {}
            names = [
                str(item.get("name"))
                for item in (options.get("skills") or [])
                if isinstance(item, dict) and item.get("name")
            ]
            advertised = names
            user_prompt = event.get("prompt")
            if isinstance(user_prompt, str) and "/skill:" in user_prompt:
                explicit_skill_command = True
        elif kind == "input":
            text = event.get("text")
            if isinstance(text, str) and "/skill:" in text:
                explicit_skill_command = True
        elif kind in {"turn_end", "turn_start"}:
            saw_turn = True
            if kind == "turn_end":
                turns += 1
        elif kind == "agent_settled":
            settled = True
        elif kind == "model_select":
            selected = event.get("model")
            if isinstance(selected, dict):
                provider = selected.get("provider") or provider
                model = selected.get("id") or selected.get("name") or model
        elif kind == "response" and event.get("command") == "get_commands":
            data = event.get("data") if isinstance(event.get("data"), dict) else {}
            for command in data.get("commands") or []:
                if isinstance(command, dict) and command.get("source") == "skill":
                    skill_name = str(command.get("name") or "")
                    if skill_name:
                        skills_available.add(skill_name)
        elif kind in {"skill_load", "skill_loaded"}:
            skill_name = str(event.get("name") or event.get("skill") or "")
            if skill_name:
                skills_loaded = set() if skills_loaded is None else skills_loaded
                skills_loaded.add(skill_name)
        elif kind in {"skill_invoke", "skill_invoked"}:
            skill_name = str(event.get("name") or event.get("skill") or "")
            if skill_name:
                skills_invoked = set() if skills_invoked is None else skills_invoked
                skills_invoked.add(skill_name)
        elif kind:
            continue

    if not saw_usage and last_snapshot:
        saw_usage = True
        input_tokens = int(last_snapshot.get("input") or 0)
        output_tokens = int(last_snapshot.get("output") or 0)
        if last_snapshot.get("total") is not None:
            total_tokens = int(last_snapshot["total"])
        if last_snapshot.get("cost") is not None:
            cost = float(last_snapshot["cost"])

    observed_stream = settled or saw_usage or saw_tool or saw_turn
    return {
        "input_tokens": input_tokens if saw_usage else None,
        "output_tokens": output_tokens if saw_usage else None,
        "total_tokens": (input_tokens + output_tokens) if saw_usage and not total_tokens else (total_tokens if saw_usage else None),
        "tool_calls": tool_ends if saw_tool or observed_stream else None,
        "iterations": turns if saw_turn or settled else None,
        "estimated_cost_usd": None,
        "actual_cost_usd": cost,
        "provider": provider,
        "model": model,
        "skills_available": sorted(skills_available),
        "skills_loaded": None if skills_loaded is None else sorted(skills_loaded),
        "skills_invoked": None if skills_invoked is None else sorted(skills_invoked),
        "mcp_servers": sorted(mcp_servers),
        "mcp_tool_calls": mcp_calls,
        "diagnostics": diagnostics,
        "settled": settled,
        "instructions_read": None if instructions is None else sorted(instructions),
        "references_read": list(references),
        "references_read_count": len(references) if instructions is not None or references else None,
        "advertised_skills": advertised,
        "advertised_skill_count": None if advertised is None else len(advertised),
        "system_prompt_chars": system_prompt_chars,
        "explicit_skill_command": explicit_skill_command,
    }
