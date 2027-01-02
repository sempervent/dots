# Storage governance (SPATIUM)

DOTS can audit development storage without deleting anything. Cleanup is
opt-in, dry-run by default, and never scheduled.

## Commands

```bash
./dots storage audit
./dots storage audit --json
./dots check storage
./dots storage preflight --require-gib 50
./dots storage cleanup --path ~/dev/project/target --dry-run
./dots storage cleanup --path ~/dev/project/target --yes
```

Default audit is read-only. Cleanup without `--yes` prints a plan and does
not delete. `--yes` still refuses dangerous roots, Git metadata, active
evaluation trees, and paths classified as source or application state.

## Thresholds

Policy defaults live in `configs/storage.toml` and can be overlaid in
`~/.config/dots/storage.toml`:

| Level | Available space |
|-------|-----------------|
| normal | at least 150 GiB |
| watch | 100–150 GiB |
| warning | 50–100 GiB |
| critical | 25–50 GiB |
| emergency | below 25 GiB |

These values are workstation policy defaults, not universal requirements.

## Classification

Findings are labeled as active workload, regenerable artifact, persistent
application state, source or version-control metadata, archive candidate,
or unknown / operator review. A directory name alone is never treated as
proof that deletion is safe.

`~/dev/sempervent-baseline-artifacts` is treated as an active evaluation
workload. The auditor reports it and refuses cleanup.

## Build caches

DOTS does not set a global `CARGO_TARGET_DIR`. Independent verification
may need isolated `target` directories. `~/dev/sempervent-baseline-artifacts`
is an evaluation incident tree and stays in place.

Optional strategies, none of which are enabled automatically:

- Per-project Cargo caches for compatible non-independent workloads
- Explicit isolation for independent verification
- `sccache` with bounded retention
- Reduced debug info for ordinary local builds
- Incremental compilation policy
- Post-milestone cleanup after evidence is archived
- Offloading heavy builds to designated compute hosts
- Keeping compact evidence manifests instead of whole compilation trees

## Preflight

Before an expensive build or evaluation:

```bash
./dots storage preflight --require-gib 50
```

A non-zero exit means the workload should wait or be moved. DOTS does not
install recurring cleanup jobs.
