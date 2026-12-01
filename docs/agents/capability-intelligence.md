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
./dots agent capabilities eval skill:systematic-debugging --simulate
./dots agent capabilities results skill:systematic-debugging
./dots agent capabilities compare skill:systematic-debugging
./dots agent capabilities explain skill:systematic-debugging
./dots agent capabilities recommend --profile home
```

`recommend` is read only. Changing desired state is still `dots profile mutate`,
`dots skills`, or `dots mcp`.

Default evaluation does not call a remote model. `--remote` is refused by
this command. `--simulate` is the offline path used in CI: pairing, storage,
aggregation, recommendation, and freshness, with deterministic outcomes and
no model call. A local model run is unavailable until an executor is
configured; the command says so instead of spending money.

## Skill updates

```bash
./dots skills update NAME --candidate PATH --evaluate
```

The candidate is validated and statically reviewed before any trial. A
structure or review failure is `SECURITY_BLOCKED` and does not run the
comparison. A clean candidate is compared with the installed skill in two
ephemeral homes. That is current versus candidate, not absent versus present.
`--evaluate` does not apply the candidate, including when `--yes` is also
present. Apply remains a separate invocation.

Update states: `UPDATE_RECOMMENDED`, `UPDATE_NEUTRAL`, `UPDATE_HELD`,
`EVALUATION_REQUIRED`, `SECURITY_BLOCKED`.

## MCP reliability

Passive observations can be written to the existing telemetry database when
the caller supplies that database. Rows are metadata: server, event, status,
latency, failure class. Prompts, tool arguments, and secrets are not stored.

`observation_level` is `probe`, `server`, or `tool_call`. A doctor probe does
not become a tool-call success rate. If telemetry is not addressed, tool-call
reliability is unavailable.

## Skill use and footprint

Installed is not used. Unless the runtime reports that a skill was read or
invoked, `usage_observation` is `unavailable`.

The static footprint is the installed `SKILL.md` size and a `bytes/4` token
estimate. Files under `references/`, `scripts/`, and `assets/` are not counted
as always loaded. Observed reference tokens stay unavailable when the runtime
does not report them.

## Bundles

`configs/agents/bundles.toml` lists relationships only. It does not copy skill
or MCP definitions, and a bundle cannot contain a bundle. v1.15 ships no
production bundle: no curated set currently has two constituents, a verified
source, a pinned reviewed ref, and a permission model that is not already a
single registry row. Test fixtures cover the audit.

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
