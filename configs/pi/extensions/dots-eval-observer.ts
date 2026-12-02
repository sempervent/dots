/**
 * Eval-only observer. Records skill and tool metadata.
 * It does not record prompts, file contents, tool arguments, or tool results.
 */
import { writeFileSync } from "node:fs";

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

type Observation = {
  system_prompt_chars: number | null;
  advertised_skills: string[];
  advertised_skill_count: number | null;
  instructions_read: string[];
  references_read: string[];
  explicit_skill_command: boolean;
};

function pathFromArgs(args: unknown): string | null {
  if (!args || typeof args !== "object") return null;
  const record = args as Record<string, unknown>;
  for (const key of ["path", "file", "filePath", "file_path"]) {
    const value = record[key];
    if (typeof value === "string" && value) return value;
  }
  return null;
}

function classify(raw: string, obs: Observation): void {
  const parts = raw.replace(/\\/g, "/").split("/").filter((part) => part && part !== ".");
  if (parts.length >= 2 && parts[parts.length - 1] === "SKILL.md") {
    const name = parts[parts.length - 2];
    if (name && !obs.instructions_read.includes(name)) obs.instructions_read.push(name);
  }
  const index = parts.indexOf("references");
  if (index >= 0 && index + 1 < parts.length) {
    const relative = parts.slice(index).join("/");
    if (!obs.references_read.includes(relative)) obs.references_read.push(relative);
  }
}

function persist(obs: Observation): void {
  const out = process.env.DOTS_EVAL_OBSERVER_OUT;
  if (!out) return;
  const payload = {
    system_prompt_chars: obs.system_prompt_chars,
    advertised_skills: obs.advertised_skills,
    advertised_skill_count: obs.advertised_skill_count,
    instructions_read: obs.instructions_read,
    references_read: obs.references_read,
    references_read_count: obs.references_read.length,
    explicit_skill_command: obs.explicit_skill_command,
  };
  writeFileSync(out, JSON.stringify(payload));
}

export default function (pi: ExtensionAPI) {
  const obs: Observation = {
    system_prompt_chars: null,
    advertised_skills: [],
    advertised_skill_count: null,
    instructions_read: [],
    references_read: [],
    explicit_skill_command: false,
  };

  pi.on("before_agent_start", (event) => {
    obs.system_prompt_chars = typeof event.systemPrompt === "string" ? event.systemPrompt.length : null;
    const skills = event.systemPromptOptions?.skills ?? [];
    obs.advertised_skills = skills.map((skill) => skill.name).filter((name) => Boolean(name));
    obs.advertised_skill_count = obs.advertised_skills.length;
    const userPrompt = "prompt" in event && typeof event.prompt === "string" ? event.prompt : "";
    if (userPrompt.includes("/skill:")) obs.explicit_skill_command = true;
    persist(obs);
  });

  pi.on("tool_execution_start", (event) => {
    if (event.toolName === "read" || event.toolName === "Read") {
      const target = pathFromArgs(event.args);
      if (target) classify(target, obs);
    }
    persist(obs);
  });

  pi.on("agent_end", () => persist(obs));
}
