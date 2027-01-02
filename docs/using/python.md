# Python

DOTS uses **uv** as the primary Python runtime, environment, and CLI tool
manager. Interactive `python` / `python3` resolve to **CPython 3.14**.

## What DOTS manages

| Layer | Owner | Notes |
|-------|--------|------|
| Interactive interpreter | uv CPython 3.14 | Shims in `~/.local/share/dots/python/bin` |
| Project environments | uv | `uv sync`, `uv run`, `uv venv` |
| DOTS internals | Any interpreter ≥3.11 with `tomllib` | Prefers 3.14 when present |
| Apple `/usr/bin/python3` | macOS | Left in place |
| Homebrew `python@*` | Homebrew | Left in place for formula dependencies |
| Pixi | `--with pixi` | Optional, for complex scientific stacks |
| Legacy / incompatible stacks | containers | Prefer a project container over a global retired manager |

Conda, Mamba, Micromamba, pyenv, and Pipenv are absent from default
installation manifests and from DOTS shell initialization. Historical
environment directories are never deleted automatically.

EOL interpreters such as Python 3.9 and 3.10 are not provisioned by default.

On macOS, the `modern` group installs Homebrew `uv`. On Linux, `uv` is mapped
for pacman. apt, dnf, and xbps currently have an empty `uv` mapping, so a
Linux host without Homebrew skips the 3.14 shims until `uv` is present.

## PATH

DOTS shell init rebuilds PATH in this order:

1. Active `VIRTUAL_ENV/bin`, when a project environment is already active
2. uv CPython 3.14 shims
3. `~/.local/bin` (uv tools and other user-managed executables)
4. Homebrew
5. Remaining entries, with tilde expansion, stale fnm multishell removal,
   and missing MacTeX paths dropped

Activate a project environment, or use direnv, after shell start. Those
tools prepend their own `bin` directory and keep project interpreters ahead
of the DOTS 3.14 shims. After PATH rebuild, fnm inserts the current Node
`bin` directory after the venv, 3.14 shims, and `~/.local/bin`. That Node
directory does not replace `python3`. Repeated sourcing rebuilds PATH
instead of appending another copy. Homebrew and fnm initialize once per
shell process.

Setup runs `uv python install 3.14 --default` when the installed uv supports
`--default`. DOTS does not set `UV_PYTHON`.

## Setup

```bash
./setup.sh --dry-run
./setup.sh
python3 --version    # CPython 3.14 in a new interactive shell
uv --version
```

Optional scientific manager:

```bash
./setup.sh --with pixi --dry-run
./setup.sh --with pixi
```

## Verification

```bash
command -v uv python3
python3 --version
ls -l ~/.local/share/dots/python/bin
./scripts/tests/puritas_test.sh
```

See [PURITAS migration](../migration/puritas.md).
