# PURITAS workstation migration

PURITAS modernizes the DOTS-managed workstation so a fresh install
reproduces a uv + CPython 3.14 Python stack, Homebrew TeX Live, Cursor CLI,
and presentation-only SQLite defaults. Retired ecosystems stay out of
default manifests.

Target example host: Apple Silicon macOS. Linux keeps distro `python3` for
the OS and uses the same uv 3.14 interactive shims when uv is available.

## Before and after

| Area | Before | After |
|------|--------|--------|
| SQLite CLI | Global durability / journal / lock / cache PRAGMAs | Presentation-only `~/.sqliterc` |
| Interactive Python | Host `python3` (often Homebrew current) | uv CPython 3.14 (`uv python install 3.14 --default`) |
| Python managers | Host leftovers may still init conda/mamba/pyenv | DOTS manifests and shell init omit them |
| TeX | Homebrew `texlive` component | Unchanged; MacTeX stays out of manifests. No trusted Homebrew cask depends on MacTeX. MacTeX depends on the `ghostscript` formula; installing `ghostscript` does not install MacTeX |
| Cursor | CLI via `--with cursor`; home profile opened Cursor Desktop | CLI retained; home profile opens iTerm and Draw Things |
| Edge / VS Code / Ableton | Not installed by DOTS | Unchanged; existing apps and libraries stay |

Capture a local inventory:

```bash
command -v python3 uv conda micromamba pyenv pipenv pdflatex latexmk
python3 --version
brew list --formula | grep -Ei 'python|uv|pyenv|pipenv|texlive|pixi' || true
brew list --cask | grep -Ei 'cursor|edge|mactex|ableton' || true
ls -d /Applications/{Cursor,Microsoft\ Edge,Visual\ Studio\ Code}.app 2>/dev/null || true
```

## What setup changes

```bash
./setup.sh --dry-run
./setup.sh
```

Setup installs group packages, then runs `uv python install 3.14` and writes
the interactive shims. `--dry-run` prints those actions and does not mutate
the machine.

## Retired leftovers

DOTS does not rewrite unmanaged operator files such as `~/.bash_profile`.
Use the migration helper:

```bash
./scripts/puritas_migrate.sh --dry-run
./scripts/puritas_migrate.sh --apply
# optional Homebrew uninstall of pyenv/pipenv; env directories stay:
./scripts/puritas_migrate.sh --apply --uninstall-retired-tools
```

`--apply` backs up each edited rc file, then removes confirmed
`conda` / `mamba` initialize blocks. It does not delete `~/micromamba`,
`~/.pyenv`, conda envs, Cursor CLI auth, `~/.cursor`, Ableton libraries,
VS Code state, repositories, or documents.

## RegScale audit

The DOTS repository contains no RegScale filenames or configuration. Host
audits should report matching filenames only and leave unrelated credentials
untouched.

## Operator approval

These stay manual:

- Uninstalling Homebrew `pyenv` / leftover `pipenv`
- Removing Micromamba / Conda prefixes
- Removing MacTeX packages or `/Library/TeX`
- Uninstalling Homebrew `python@3.15` or other formula Pythons
- Removing a leftover `/opt/homebrew/bin/pipenv` script that is not owned by a Homebrew keg
- Replacing leftover `/opt/homebrew/bin/f2py` and `/opt/homebrew/bin/pre-commit` scripts that still point at retired `python@3.10`. `brew link numpy` and `brew link pre-commit` refuse to overwrite those files. Do not pass `--overwrite` until the leftovers are inspected and backed up.
- Changing a custom profile such as `~/.config/dots/profiles/poster_nutbag.toml`
- Linux `uv` installation on apt, dnf, or xbps, where the package map is empty

## Verification

```bash
./scripts/tests/sqliterc_test.sh
./scripts/tests/puritas_test.sh
sqlite3 -readonly app.db "SELECT 1;"
python3 --version
pdflatex --version
xelatex --version
lualatex --version
latexmk -v
```

## PATH and login shells

Login Zsh reads `~/.zshenv` and `~/.zprofile`, then interactive `~/.zshrc`.
Login Bash reads `~/.bash_profile`, which DOTS does not manage. If a login
Bash session skips `~/.bashrc`, source it from the operator-owned profile.

## Homebrew ownership

Homebrew remains the canonical macOS system package manager. DOTS manifests
own formula and cask membership. Keep Homebrew Python formulae that other
formulae require. Keep NumPy when GDAL or similar formulae need it. Keep
Homebrew TeX Live. Do not reintroduce MacTeX, conda, pyenv, or pipenv
through package manifests. Evaluate formula upgrades individually. Do not
run a global `brew upgrade` from DOTS, and do not document `brew bundle cleanup`
as a DOTS action.

## Storage

See [Storage governance](../using/storage.md). Audits are read-only.

## Rollback

1. Check out the previous DOTS revision and re-run `./setup.sh`.
2. Restore any `*.puritas-<stamp>` rc backups created by `--apply`.
3. Leave uv CPython 3.14 installed unless you choose to remove it with uv.
4. Restore `~/.sqliterc` from git history if you need the previous SQLite file.

DOTS never runs `brew bundle cleanup`.
