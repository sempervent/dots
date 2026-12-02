# Agent capabilities

DOTS answers one question from the registries it already has: what this profile wants, where it came from, what it can touch, which clients can use it, whether the runtime fits, and whether it is safe for the current mode.

There is no second inventory. The view is computed:

| Question | Authority |
| --- | --- |
| Which skills exist | `configs/skills/manifest.toml` |
| Which MCP servers are curated | `configs/agents/mcp-trust.toml` |
| Which clients and packs can be selected | `configs/components.toml` |
| Which Node each capability needs | `configs/runtime-requirements.toml` |
| What this machine wants | the resolved profile (`./dots profile show --json`) |

```bash
./dots agent capabilities
./dots agent capabilities --profile work
./dots agent capabilities --json
```

The default target is the active profile. `--profile` reads that profile's effective components, skills, and MCP servers and reports `active: false` when it is not the active profile. `safe_default` on an MCP record is review metadata; it does not make the server desired. JSON is `schema_version` 2. It still includes `profile`, `skills`, `mcp`, `clients`, `models`, `runtime`, and `summary`, and it adds `bundles` and `evidence_summary` plus per-row evidence, recommendation, and freshness. Recommendations use observed evidence. Simulation is reported separately and is not treated as effectiveness. The Agent Capabilities tab edits the profile currently open in the TUI. Evidence and recommendations are advisory. See [Capability intelligence](capability-intelligence.md).

## States

These words are not interchangeable:

| State | Meaning |
| --- | --- |
| DISCOVERED | Returned by MCP registry search. Not trusted. |
| CURATED | Present in `configs/agents/mcp-trust.toml` after review. |
| DESIRED | Selected by the profile or by a skill pack. |
| CONFIGURED | Projected into a client by `dots mcp sync`. |
| HEALTHY | Declaration, transport, and required auth state check out. |
| REVIEWED | Skill source has a pinned reviewed ref. |
| UNREVIEWED | Known skill without a pinned ref. |
| DRIFTED | Recorded ref or hash does not match the reviewed tree. |
| UNVERIFIED | Installed, but no ref was recorded. Bytes alone do not prove the ref. |
| MISSING | Desired, and not installed. |
| CURRENT | Installed ref and content hash match the reviewed tree. |
| UPDATE_AVAILABLE | The reviewed tree differs and a plan can apply it. |
| INVALID | Agent Skills structure failed validation. |

Installed does not mean trusted. Listed in the public registry does not mean curated. Configured does not mean healthy.

## Runtime

`./dots check runtimes` resolves one Node for the selected capabilities. An existing Node that already satisfies the set is kept. Conflicting constraints fail before install. Node is managed with fnm only.

## Profiles

```toml
[skills]
include = ["hf-cli"]
exclude = []

[mcp]
include = ["dots-model-scout"]
exclude = []
```

```bash
./dots profile plan --profile home --add-skill hf-cli --add-mcp dots-model-scout --json
./dots profile mutate --profile home --add-skill hf-cli --add-mcp dots-model-scout --dry-run --yes
```

Unknown skill or MCP ids are errors. A profile cannot select an arbitrary URL.

## Diagram

```text
profiles
   │
   ├── software desired state
   ├── skill desired state
   └── MCP desired state
          │
          ▼
capability resolver
   │
   ├── trust
   ├── runtime requirements
   ├── client support
   └── sandbox policy
          │
          ▼
client projection
   ├── Pi
   ├── Hermes
   ├── Codex
   ├── OpenCode
   └── Cursor
```

Source: `docs/diagrams/src/dots-capability-plane.architecture.json`.
