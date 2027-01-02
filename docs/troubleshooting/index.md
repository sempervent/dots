# Troubleshooting

Symptom-driven. Prefer read-only diagnosis (`--show`, `--dry-run`, `./dots status`,
`./dots check`) before mutating.

**Shell won’t start or prompt/completion broke?** → [Recover broken shell](recover-broken-shell.md)

**Agent CLI or tmux redraw is wrong?** → [Terminal and tmux rendering](terminal.md)

## Bootstrap / setup fails immediately

| Symptom | Checks |
|---------|--------|
| Missing Bash / unsupported OS | Confirm Darwin or Linux; `/bin/bash` present |
| Network / TLS errors during Stage 0 | Official Homebrew installer needs network |
| Python / tomllib errors | Need Python ≥3.11; Stage 0 can provision — re-run without `--dry-run` |
| `sudo` prompts fail | OS package installs need elevation |

## `--with` rejected

| Symptom | Likely cause |
|---------|--------------|
| Unknown component id | Must exist in `configs/components.toml` |
| Platform error for `mactools` / `cursor` / `codex` / `fluidvoice` | Darwin-only (FluidVoice also needs macOS 15+) |
| Supergroup member skipped | Unsupported on this platform — reported and omitted |

```bash
./setup.sh --dry-run --with ai
./bootstrap.sh --profile home --show
```

## Dry-run looked fine; apply aborted on backup

Backup of unmanaged collisions failed → apply **aborts** by design.

```bash
./dots backup --name manual
./dots backups
```

See [Backup](../concepts/backup.md).

## Interactive `python3` is not 3.14

DOTS interactive shells prefer uv CPython 3.14 from
`~/.local/share/dots/python/bin`. An activated project environment still wins.

```bash
./setup.sh --dry-run
command -v python3
python3 --version
```

See [Python](../using/python.md) and [PURITAS migration](../migration/puritas.md).

## sqlite3 errors on an existing database

| Symptom | Checks |
|---------|--------|
| `disk I/O error` while opening a WAL database read-only | Confirm `~/.sqliterc` is the DOTS presentation file (`syms/sqliterc`) and contains no `PRAGMA journal_mode` line |
| Unexpected journal, lock, or cache behavior in `sqlite3` | Application `PRAGMA` settings and one-off `sqlite3 -cmd` sessions own performance tuning; see [Data tooling](../using/data-tooling.md) |

```bash
sqlite3 -noinit -readonly app.db "SELECT 1;"
# Older sqlite3 builds without -noinit:
sqlite3 -init /dev/null -readonly app.db "SELECT 1;"
```

## Neovim exits or doctor fails

| Symptom | Checks |
|---------|--------|
| Lua error mentioning `vim.lsp` | Host Neovim is below 0.12. Run `./dots nvim doctor`. Setup installs the pinned official release under `~/.local` |
| `tree-sitter CLI` missing | `brew install tree-sitter-cli`, or re-run setup so DOTS fetches the official binary into `~/.local/bin` |
| Plugin sync failed | Read `~/.local/state/dots/nvim-lazy-sync.log`. The failure is not deferred |

```bash
./dots nvim doctor
nvim --headless '+qa'
```

## Links / shell config wrong after setup

```bash
./dots check
./scripts/check.sh --profile <active>
```

Open a new shell. Confirm target is listed in `configs/links.toml`
([generated links](../reference/generated/links.md)). Dormant `syms/` files are
**not** linked until promoted.

## Package shows EXTERNAL

Declared cask present but Homebrew does not own it. DOTS warned and may have
tried `--adopt`. It will not `--force` or delete the app.

```bash
./dots packages status
```

## Undeclared Homebrew packages

Expected if you installed tools outside DOTS. Never cleaned by `brew bundle
cleanup` (DOTS does not run that).

```bash
./dots packages upgrade          # managed only
./dots packages upgrade --all    # opt-in undeclared too
```

## Health check fails; warnings only

Required failures fail bootstrap. Warnings alone should not.

```bash
./dots check
./dots status
```

## Skills missing after `--with skills`

```bash
ls ~/.agents/skills
# Hermes co-selected:
ls ~/.hermes/skills
./scripts/update-skills.sh
```

Strict advisory: `DOTS_SKILLS_STRICT_REVIEW=1`.

## Models not present

Runtimes install without weights.

```bash
./scripts/pull_models.sh --list
./dots models
```

FluidVoice models: app UI only.

## Model pull floods the terminal with `>>>>`

Fixed in **v1.4.0**. Wizard used to pipe `pull_models.sh` through `tee` for the
setup log, which stole the TTY so CR progress became permanent scrollback.

- Prefer `./dots models` (direct `exec`) or re-run wizard / models-only on v1.4.0+
- Durable logs should show `MODEL START` / `MODEL RESULT`, not progress bars
- If you still see floods on an older checkout, update past v1.4.0

## Agent routed to wrong backend

Read `skills/agent-router/SKILL.md` and `~/.config/dots/agents/router.toml`.
Cursor is never automatic. Coding requires an explicit/trusted cwd.

## Linux package missing on one distro

Check family map (`apt`/`pacman`/`dnf`/`xbps`). Empty string means intentionally
unavailable — do not invent names.

```bash
./dots status
```

## Raspberry Pi / ARM oddities

Use 64-bit OS when possible. CI ARM64 smoke is Debian-on-ARM proxy — see
[Raspberry Pi](../platforms/raspberry-pi.md).

## Docs site / generator

```bash
./scripts/docs/generate.sh
./scripts/docs/check.sh
```

`--check` fails on drift. Do not hand-edit `docs/reference/generated/*`.

## Still stuck

1. `./bootstrap.sh --profile <name> --show`
2. `./dots status` + `./dots check`
3. Focused test under `scripts/tests/` matching the subsystem
4. Open an issue / PR with the **exact** command and non-secret output
