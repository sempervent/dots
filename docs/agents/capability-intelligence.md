# Capability intelligence

v1.14 records which capabilities exist, where they came from, what they can
touch, and which profiles want them. v1.15 asks a different question from
recorded trials:

```text
Does enabling this capability improve task outcomes enough
to justify its token, latency, cost, reliability, and security burden?
```

DOTS does not invent a quality score. Installed, popular, and newly published
are not recommendations. A recommendation names the evidence and the policy
that produced it.

## Experiments

Definitions live in `configs/agents/evals/capabilities.toml`. Each experiment
names a `skill:<id>` or `mcp:<id>` and task ids from
`configs/agents/evals/registry.toml`. It does not copy prompts or scorers.
Unknown capabilities and unknown tasks are errors.

```text
                  task/eval registry
                        │
                        ▼
               capability experiment
                   │          │
               baseline    treatment
                   │          │
                   └────┬─────┘
                        ▼
                  paired evidence
                        │
              ┌─────────┼─────────┐
              ▼         ▼         ▼
           success   efficiency reliability
              │         │         │
              └─────────┼─────────┘
                        ▼
                 recommendation
                   │          │
                   ▼          ▼
             profile advice update advice
```

Source: `docs/diagrams/src/dots-capability-intelligence.architecture.json`.

A pair is one baseline attempt and one treatment attempt of the same task.
Order alternates by pair index so the first arm is not always the same.
Both arms share model, provider, executor, fixture, prompt budget, timeout,
sandbox, and network policy. A pair whose conditions differ, or whose harness
failed, is invalid and stays out of the recommendation.

## Isolation

An experiment builds a run-local home. It does not edit the active profile or
a client's saved MCP config.

For a skill, baseline is the allowed set without that skill. Treatment is the
same set plus the skill. The projection is the only skill tree that home can
see. A skill left in `~/.agents/skills` on a different home is not visible.

For MCP, baseline omits the server from the run-local config. Treatment adds
it only when trust policy and the execution mode allow it. Safe mode does not
gain filesystem write, shell, or remote write. An ineligible server is
`EXPERIMENT_INELIGIBLE`. The runner does not switch to `--unsafe-host`.

## Evidence

Attempts are appended to the existing eval store:

```text
$XDG_STATE_HOME/dots/agents/evals/capability/attempts.jsonl
```

Model-eval runs already in that store are left in place. Missing metrics stay
null. They are not stored as zero.

Aggregation reports baseline and treatment success, the absolute success
delta, treatment wins, baseline wins, and ties. Success intervals reuse
`summarize_binomial` (Wilson). Token, latency, cost, and tool deltas are
medians of paired differences. Expected cost to success is reported only when
a cost exists and the pair count meets policy. A zero or missing success
probability does not divide.

Confidence labels describe how many valid pairs the policy asked for. They
are not a claim of statistical certainty.

| Pairs | Label |
| --- | --- |
| below `minimum_pairs` | INSUFFICIENT |
| up to `moderate_pairs` | LIMITED |
| up to `strong_pairs` | MODERATE |
| at or above `strong_pairs` | STRONG |

Policy defaults live in `configs/agents/capability-intelligence.toml`.

Evidence is stale when the capability fingerprint, eval registry, experiment
registry, task fixture, policy version, or age no longer matches. Old rows
stay queryable. The default view uses the current fingerprint.

## Recommendations

States: `RECOMMENDED`, `NEUTRAL`, `NOT_RECOMMENDED`, `REGRESSION`,
`INSUFFICIENT_EVIDENCE`, `INELIGIBLE`, `STALE`.

Order of decision: validity, security eligibility, freshness, pair count,
success, tokens, latency, cost, reliability. A capability that violates trust
policy cannot become `RECOMMENDED` because its trials looked good.

A recommendation is for one capability, one task class, and one fingerprint.
A debugging result is not reused as a documentation result.

```bash
./dots agent capabilities eval skill:systematic-debugging --local --runs 5
./dots agent capabilities eval skill:systematic-debugging --simulate
./dots agent capabilities eval skill:systematic-debugging \
  --remote --model openrouter/provider/model --budget 0.25 --runs 2
./dots agent capabilities results skill:systematic-debugging --source observed
./dots agent capabilities compare skill:systematic-debugging
./dots agent capabilities explain skill:systematic-debugging
./dots agent capabilities recommend --profile home
```

`recommend` is read only. Changing desired state is still `dots profile mutate`,
`dots skills`, or `dots mcp`.

`--local` runs the configured Ollama or llama.cpp model through `PiEvalSolver`
and Pi's `--mode rpc` interface. Pass `--model` to choose a served model
instead of the provider default. The model must exist, the provider must be
reachable, and a task that requires tools or a larger context is refused with
`MODEL_INELIGIBLE` before any pair starts. Each arm gets a fresh fixture copy
and an isolated `HOME`. The scorer stays outside the model. If no local
provider is healthy the command returns `LOCAL_EVALUATION_UNAVAILABLE` and
does not fall back to simulation, an oracle, or a remote model.

```bash
./dots agent capabilities models --local
./dots agent capabilities calibrate skill:systematic-debugging --local --model qwen3.5:latest
./dots agent capabilities eval skill:systematic-debugging --local --model qwen3.5:latest --runs 5
```

`calibrate` runs baseline tasks only and stores `record_type = calibration`.
Those rows are not capability-effect evidence. Use it to see whether the
model and suite can produce an informative comparison before spending paired
trials.

`--remote` also requires `--model` and `--budget`. The CLI and the TUI share
`plan_remote_evaluation`. A terminal asks for confirmation unless `--yes` is
set. A non-interactive run without `--yes` is refused. The estimated upper
bound is pairs × 2 arms × the per-attempt estimate. If that bound exceeds the
budget, the command is refused before the first paid request. Later pairs
stop with `INCOMPLETE_BUDGET` when the remaining budget cannot cover the next
pair. Completed pairs are kept. The control process uses `LITELLM_MASTER_KEY`
only to create a virtual key scoped to the selected model, the experiment
budget, a 30 minute lifetime, and LiteLLM `llm_api` routes. Pi receives that
virtual key in an arm-local `models.json` (mode `0600`). The master key is
not written there. The virtual key is revoked when the run finishes or fails,
and the arm file is deleted. If the virtual key cannot be created, the status
is `REMOTE_CREDENTIAL_UNAVAILABLE`. There is no master-key fallback.
`OPENROUTER_API_KEY` is not placed in the experiment environment.

`--simulate` is labeled `evidence_source = simulation`. It prints
`SIMULATION ONLY` and is not eligible for a production recommendation. Real
local and remote runs are `observed`. Mock and oracle evals stay out of the
capability evidence pool (`synthetic` if a record is ever stored that way).
`results`, `explain`, `compare`, and `recommend` default to `--source observed`.

`dots agent eval run --local` uses the same Pi solver. CI does not pass
`--local`, so it keeps `MockSolver`. `--solver oracle`, `--solver fail`, and
`--solver noop` remain available.

## Skill updates

```bash
./dots skills update NAME --candidate PATH --evaluate --local
./dots skills update NAME --candidate PATH --evaluate --simulate
```

The candidate is validated and statically reviewed before any trial. A
structure or review failure is `SECURITY_BLOCKED` and does not run the
comparison. A clean candidate is compared with the installed skill in two
ephemeral homes. That is current versus candidate, not absent versus present.
`--evaluate` defaults to `--local`. If no healthy local model exists the
result is `EVALUATION_UNAVAILABLE`. It does not invent `UPDATE_RECOMMENDED`
from simulation. `--simulate` is explicit and labeled simulation.
`--evaluate` does not apply the candidate, including when `--yes` is also
present. Apply remains a separate invocation.

Update states: `UPDATE_RECOMMENDED`, `UPDATE_NEUTRAL`, `UPDATE_HELD`,
`EVALUATION_REQUIRED`, `SECURITY_BLOCKED`.

## MCP reliability

Passive observations are written to the telemetry database from
`configs/agents/telemetry.toml` (or `DOTS_TELEMETRY_CONFIG`) when telemetry is
enabled. Callers do not pass a database path. Rows are metadata: server,
event, status, latency, failure class, and observation level. Prompts, tool
arguments, tool results, and secrets are not stored. A disabled telemetry
config is not turned on. Reliability is then `unavailable` with reason
`telemetry_disabled`.

`observation_level` is `probe`, `server`, `tool`, or `tool_call`. A doctor
probe does not become a tool-call success rate. A tool event is attributed to
a server only when the server id is unambiguous. Otherwise `server_id` is
`unknown` and the level stays `tool`.

## Skill use and footprint

Installed is not used. Observation records `availability`, `presentation`,
`load`, and `invocation`. Pi 1.5.0 still has no semantic skill-invoke event,
so `invocation` stays `unknown`. Eval runs load
`configs/pi/extensions/dots-eval-observer.ts` into the arm home. It records
whether skills were advertised, whether `SKILL.md` was read
(`instructions_read`), how many `references/` files were read, the system
prompt character count, and an explicit `/skill:name` flag. It does not
record prompt text, file contents, tool arguments, or tool results. A
treatment that succeeds without reading the skill or calling the MCP server
stays valid and is marked `capability_exercised = false`. The explanation
names a low exercise rate when fewer than half of the known treatment arms
used the capability.

Sensitivity is computed from `configs/agents/capability-intelligence.toml`:

| State | Meaning |
| --- | --- |
| `INSUFFICIENT_PAIRS` | Fewer valid pairs than `minimum_pairs`. |
| `FLOOR_EFFECT` | Both arms succeed at or below `floor_success_max` (0.10). |
| `CEILING_EFFECT` | Both arms succeed at or above `ceiling_success_min` (0.90). |
| `SPARSE_DISCORDANCE` | Fewer discordant pairs than `minimum_discordant_pairs` (2). |
| `INFORMATIVE` | The suite can show a capability effect. |

A floor, ceiling, or sparse result is `INSUFFICIENT_EVIDENCE`. It is not
`NOT_RECOMMENDED`. Evidence keeps the provider and model identity. Results
from one local model are not pooled with another.

Token footprint is reported by method and those methods are not compared as
if they were the same number:

1. `paired_model_usage` — median treatment input tokens minus baseline input
   tokens from observed pairs, when Pi reports usage. This is the primary
   footprint.
2. `system_prompt_char_delta` — paired change in system-prompt characters.
   This is diagnostic metadata, not a token count.
3. `bytes_div_4_estimate` — `SKILL.md` size divided by 4, labeled
   `rough static estimate`. It is not an exact tokenizer count. Provider
   tokenizer endpoints were unavailable, and this release does not add one.

Files under `references/`, `scripts/`, and `assets/` are not counted as
always loaded.

## Bundles

`configs/agents/bundles.toml` lists relationships only. It does not copy skill
or MCP definitions, and a bundle cannot contain a bundle. The production
bundle `engineering-discipline` groups four skills from the pinned
`magnus919/agent-skills` revision: systematic-debugging,
verification-methodology, implementation-planning, and spec-driven-development.
Bundle detail can count constituent state. It does not average scores.

```bash
./dots agent bundles list
./dots agent bundles audit
./dots agent bundles plan ID --profile PROFILE
```

`plan` is read only. Effective permissions are the union of the constituent
MCP servers. Adopting a bundle would still mean adding those skills and MCP
servers to desired state. There is no profile `[bundles]` table and no
install-from-URL command.

## Privacy

Stored evidence may contain task ids, capability ids, model ids, success,
timing, token counts, cost, tool counts, and a redacted failure category.
It does not store prompts, source, file contents, tool arguments, tool
results, or credentials. Failure text is passed through the existing redaction
helper and truncated before it is written.

## Inventory

Capability JSON is `schema_version` 2. Skill and MCP rows gain evidence,
recommendation, and freshness. Skills also gain footprint. MCP rows also gain
reliability. The document adds `bundles` and `evidence_summary`. Older
inventory fields keep their meaning. The Agent Capabilities tab says
capability intelligence is unavailable when the schema is not 2, and it still
shows the inventory.
