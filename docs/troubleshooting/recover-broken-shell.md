---
title: Recover a broken shell or prompt
description: Recover broken shell startup — when .zshrc or .bashrc fails, sudo breaks, or completions stop after DOTS setup.
tags:
  - recover broken shell
  - troubleshooting
  - shell
search:
  boost: 10
---

# Recover a broken shell or prompt

Use this when a terminal **won’t start**, **exits immediately**, **`sudo` fails**, or **completion/tab broke** after linking DOTS shell config. Work in a **clean disposable user** or VM when possible; on your daily machine, keep a **Terminal › Settings › Shells** fallback that launches `/bin/sh` or `bash --noprofile --norc`.

## Before you change anything

```bash
# Read-only (from a working shell or sh)
cd ~/dots && ./dots status
cd ~/dots && ./dots check
./dots backup --name pre-recovery-$(date +%Y%m%d)
./dots backups
```

DOTS apply **aborts** if it cannot back up unmanaged collisions — that is intentional ([Backup](../concepts/backup.md)).

## Decision guide

| Symptom | First checks | Safe next step |
|---------|--------------|----------------|
| Window flashes and closes | Syntax error in rc file | Start `sh`, then `zsh -xv` or `bash -xv` to see failing line |
| `command not found: dots` | PATH not wired | `source ~/dots/shell/path.sh` (see [CLI](../reference/cli.md)) from `sh` |
| `sudo: command not found` or broken `sudo` | Minimal PATH | Use root-capable console; restore `/usr/bin` on PATH before editing rc |
| Prompt/theme errors (starship, p10k) | Optional component | Temporarily comment theme hook in linked rc; re-run `./dots check` |
| Completions missing | compinit / bash-completion | `./dots completion status` · `./dots shell status` |
| Wrong profile packages | Profile mismatch | `./bootstrap.sh --profile <name> --show` then `./dots setup --dry-run` |

## Minimal recovery shell

From **macOS Terminal** or **Linux VT**, open a login that skips your profile:

```bash
/bin/sh
# or
bash --noprofile --norc
```

Restore linkage only after preview:

```bash
cd ~/dots
./dots setup --dry-run
./dots setup    # when the diff looks right
```

Open a **new** terminal; do not trust a broken session.

## When rc files are corrupt

1. List recoverable snapshots: `./dots backups`
2. Inspect what DOTS manages: [generated links](../reference/generated/links.md) ↔ `configs/links.toml`
3. Move aside the broken symlink target only if you understand the blast radius; prefer restoring from a named `./dots backup` snapshot instead of deleting.

## Agent / automation paths

Human recovery belongs here. Autonomous agent ladders and replay are documented for operators in [Autonomous recovery](../agents/autonomy.md) — do not enable elevated autonomy on a machine you have not backed up.

## Verify recovery

```bash
./dots check
./dots shell status
./dots completion status
```

If checks pass and a new shell behaves normally, recovery is complete. If not, capture `./dots status` and `./dots check` output (no secrets) in an issue.