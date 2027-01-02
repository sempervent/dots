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

Use this when a terminal **won’t start**, **exits immediately**, **`sudo` fails**, or **completion/tab broke** after linking DOTS shell config. Work in a **clean disposable user** or VM when possible. On your daily machine, keep a fallback that launches `/bin/sh` or `bash --noprofile --norc` so a broken rc file cannot lock you out.

The DOTS CLI is **`./dots` from the clone** (usually `~/dots`). It is not installed as a `dots` command on `PATH`.

## Before you change anything

From a working shell, or from `sh`:

```bash
# Read-only diagnosis
cd ~/dots && ./dots --help
cd ~/dots && ./dots status
cd ~/dots && ./dots check
cd ~/dots && ./dots backups
```

Then take a named snapshot **before** restoring or re-linking:

```bash
cd ~/dots
./dots backup --name "pre-recovery-$(date +%Y%m%d)"
./dots backups
```

DOTS apply **aborts** if it cannot back up unmanaged collisions — that is intentional ([Backup](../concepts/backup.md)).

## Decision guide

| Symptom | First checks | Safe next step |
|---------|--------------|----------------|
| Window flashes and closes | Syntax error in rc file | Start `sh`, then `zsh -xv` or `bash -xv` to see the failing line |
| `command not found: dots` | Expected: the CLI is `./dots` | `cd ~/dots && ./dots --help` (see [CLI](../reference/cli.md)) |
| `dots-help` missing after setup | `~/.local/bin` not on `PATH` | From `sh`: `. "${HOME}/dots/shell/paths.sh"` then open a new terminal |
| `sudo: command not found` or broken `sudo` | Minimal `PATH` | Use a root-capable console; restore `/usr/bin:/bin:/usr/sbin:/sbin` on `PATH` before editing rc |
| Prompt errors (Starship) | Prompt config is `~/.config/starship.toml` | Start a no-rc shell; run `./dots check`; restore a snapshot if the prompt file is corrupt |
| Completions missing | compinit / bash-completion | `./dots completion status` · `./dots shell status` |
| Wrong profile packages | Profile mismatch | `./bootstrap.sh --profile <name> --show` then `./setup.sh --dry-run` |

`shell/paths.sh` rebuilds an active project environment, the uv CPython 3.14 shims, Homebrew, and `~/.local/bin` on `PATH`. It does **not** create a `dots` executable.

## Minimal recovery shell

From **macOS Terminal** or a **Linux VT**, start a shell that skips your profile:

```bash
/bin/sh
# or
bash --noprofile --norc
```

Preview before mutating:

```bash
cd ~/dots
./bootstrap.sh --profile current --show
./setup.sh --dry-run
```

Re-link only after the preview looks right:

```bash
cd ~/dots
./setup.sh
```

Open a **new** terminal; do not trust a broken session.

`./dots setup --dry-run` is interactive when a profile is already recorded. Prefer `./setup.sh --dry-run` or `./bootstrap.sh --profile current --show` from a recovery shell.

## When rc files are corrupt

1. List recoverable snapshots: `./dots backups`
2. Inspect what DOTS manages: [generated links](../reference/generated/links.md) and `configs/links.toml`
3. Preview a restore: `./dots restore <snapshot-id> --dry-run`
4. Restore only after the preview looks right: `./dots restore <snapshot-id>`
5. Move aside a broken symlink target only if you understand the blast radius; prefer restoring from a named snapshot instead of deleting

Restore creates a safety snapshot first. See [Backup](../concepts/backup.md).

## Agent / automation paths

Human recovery belongs here. Autonomous agent ladders and replay are documented for operators in [Autonomous recovery](../agents/autonomy.md) — do not enable elevated autonomy on a machine you have not backed up.

## Verify recovery

```bash
cd ~/dots
./dots check
./dots shell status
./dots completion status
```

If checks pass and a new shell behaves normally, recovery is complete. If not, capture `./dots status` and `./dots check` output for an issue **after redacting** home-directory paths, usernames, hostnames, and custom profile file locations. Those commands print local machine state.
