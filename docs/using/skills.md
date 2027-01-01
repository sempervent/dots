# Skills

DOTS installs agent skills via the upstream `skills` CLI into a global store.
This document is the authority for *how* skills are declared. Do not confuse it
with per-skill `SKILL.md` files inside a skill directory.

Generated inventory: [skills reference](../reference/generated/skills.md)
(from `configs/skills/manifest.toml`).

## Concepts

### Skill pack

Selectable via:

```bash
./setup.sh --with skills      # engineering pack (includes Archify)
./setup.sh --with ai-skills   # AI/agent harness pack
./setup.sh --with skills,ai-skills   # union (set semantics, deduped)
```

Declared in **`configs/skills/manifest.toml`**:

```text
[packs.skills] / [packs.ai-skills]
  → groups[]
    → [[skills]] with matching group
```

Pack install does **not** normally require a new optional component.

### Standalone selectable skill

Example: `--with archify`.

Unusual — only when the skill must be selectable alone. Requires:

1. A `[[components]]` entry in `configs/components.toml` (platforms, optional
   `brewfile`, `omit_from_all` as needed).
2. A mapping in `helpers/agent_skills.sh` → `agent_skill_package` (owner/repo).
3. Homebrew deps only if needed (`brewfile = "brew/Brewfile.<id>"` on the
   component; Archify/skills/ai-skills share `brew/Brewfile.archify`).

`SUPPORTED_WITH` in `setup.sh` is **loaded from** `configs/components.toml` —
do not edit a hard-coded list in `setup.sh`.

### Installed skill (runtime)

| Location | Role |
|----------|------|
| `~/.agents/skills/<name>` | Canonical global store |
| `~/.hermes/skills/<name>` | Hermes discovery (often a symlink created by the skills CLI) |

DOTS verifies a valid `SKILL.md` at either path. It does **not** require a
duplicate tree under both. When Hermes is co-selected, landing only under
`~/.hermes/skills` can still satisfy verification.

Provenance lock: `~/.agents/.skill-lock.json` (copied under
`~/.config/dots/skills/` after pack install). Content-hash via skills CLI — not
git SHA pinning.

In-repo skill sources (e.g. `skills/agent-router/`) are separate from pack
install; packs pull remote `owner/repo` specs from the manifest.

## Packs (summary)

| Pack | Groups (from manifest) |
|------|------------------------|
| `skills` | security, core, engineering, infrastructure, testing, visualization |
| `ai-skills` | security, ai |

Do **not** install the entire magnus919 catalog — only rows listed in the
manifest with `enabled = true`.

## How to add

### Skill to an existing pack

1. Add `[[skills]]` to `configs/skills/manifest.toml` (`name`, `source`, `group`,
   `enabled = true`).
2. Ensure `group` is listed under the pack’s `groups`.
3. Run skill tests + `./scripts/ci/test.sh`.

No new component.

### New skill group

1. Add the group name to the relevant `[packs.*] groups = [...]`.
2. Add `[[skills]]` rows with that `group`.

### Standalone selectable skill

1. Register component in `configs/components.toml`.
2. Map `agent_skill_package` in `helpers/agent_skills.sh`.
3. Optional `brewfile` if Homebrew deps are required.
4. Document in [TOOLS](tools.md) if notable.

### Skill with Homebrew dependencies

Prefer `brewfile =` on the component (shared file allowed, e.g. Archify). Apply
path is resolved by `dots_component_brewfile` — see [Extending](extending.md).

## Lifecycle

```bash
./dots skills list
./dots skills status
./dots skills show NAME
./dots skills find QUERY
./dots skills audit
./dots skills update NAME --plan
./dots skills update NAME --yes
./dots skills update NAME --reviewed --plan
./dots skills update NAME --reviewed --yes
./dots skills reconcile
./dots skills reconcile --yes
```

`./scripts/update-skills.sh` remains a compatibility wrapper. Setup does not update installed skills.

`--reviewed` checks out the pinned source ref into `~/.cache/dots/skill-sources`
(or `DOTS_SKILL_CACHE`). One checkout is reused for every skill from that
repo and ref. `--plan` shows the diff and does not replace the install.
`--yes` applies only after validation and static review. A failed fetch,
checkout, or review leaves the existing skill in place. `reconcile` reports
`CURRENT`, `DRIFTED`, `UNVERIFIED`, `MISSING`, and `UPDATE_AVAILABLE` for
desired skills. `reconcile --yes` updates those desired skills. It does not
touch inactive installs. After a successful apply, state records
`installed_ref` and the content hash of the bytes that were copied.

Reviewed sources live in `[[skill_sources]]` with a pinned `ref`. Enabled remote
skills must name one of those records. `magnus919/agent-skills` is pinned at
`88e8841c278b24a3070773c76ea4d591b5e034ed` (MIT). `dkleptsov/skill-security-review`
and `tt-a1i/archify` are pinned the same way. A reviewed ref is the desired
revision. It is not a claim that the bytes already installed came from that
commit. `installed_ref` stays empty unless the install recorded a ref. Drift
is reported by `dots skills audit` and reconciled with
`dots skills update NAME --plan`. The command does not replace installed
skills while pinning the manifest.

Profiles can add individual curated skills:

```toml
[skills]
include = ["hf-cli"]
exclude = []
```

Effective skills are the selected packs plus `include`, minus `exclude`. A skill selected by both a pack and `include` is desired once. Removing it from desired state leaves the installed files in place.

The skills CLI requires Node `>=22.20.0` (`configs/runtime-requirements.toml`). DOTS checks that with fnm and does not install nvm.

## Updates

```bash
./scripts/update-skills.sh   # opt-in; not every setup
./dots skills update NAME --candidate PATH --evaluate
```

`--evaluate` reviews the staged candidate and, when the review is clean,
compares it with the installed skill through the local model (`--local`, the
default) or an explicit `--simulate` run. Simulation is labeled and is not a
production update decision. A missing local model returns
`EVALUATION_UNAVAILABLE`. The command does not replace the installed skill.
`--yes` on the same command does not apply it either. Apply is a separate
explicit update. See [Capability intelligence](../agents/capability-intelligence.md).

Security review of installed skills is **advisory by default**. Set
`DOTS_SKILLS_STRICT_REVIEW=1` to fail on findings (does not delete skills).

## Validation

Focused tests: `scripts/tests/skills_location_test.sh`,
`scripts/tests/skills_desired_state_test.sh`, plus
`scripts/tests/repository_contract_test.sh` (manifest integrity).

## Related

- Maintainer operating manual: root `SKILL.md` (dots-maintainer)
- Routing policy skill: `skills/agent-router/SKILL.md` (distinct)
- [Agent harness](../agents/harness.md)
