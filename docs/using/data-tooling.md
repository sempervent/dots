# Data tooling (PostgreSQL + tabular / analytical)

Package group **`data`** installs inspection and exploration CLIs. DOTS does
**not** open database connections, store credentials, or process user datasets
during setup or `./dots check data`.

## Install

```bash
./setup.sh --packages data
# or profiles that already include data: work, home, all
```

## PostgreSQL

| Tool | Role |
|------|------|
| `psql` | Native PostgreSQL client (authoritative when present; not replaced) |
| `pgcli` | Enhanced interactive client |
| `pg_activity` | Live session / query activity viewer |

DOTS never creates `~/.pgpass`, connection profiles, or `alias psql=pgcli`.

```bash
# User-directed only — never run by DOTS setup/check
pgcli "postgresql://user@localhost/dbname"
pg_activity -U user -d dbname
```

## SQLite CLI defaults

DOTS links `syms/sqliterc` to `~/.sqliterc`. The `sqlite3` shell reads that
file at startup for interactive and batch sessions.

The managed file keeps conservative presentation defaults only: headers,
column layout, and a 5000 ms busy timeout. SQLite therefore keeps its own
durability, journal mode, locking mode, and cache size when it opens a
database, including an existing file opened read-only.

A disposable performance profile is available at `syms/sqliterc.disposable`.
It is never linked to `~/.sqliterc`. Invoke it explicitly:

```bash
sqlite3 -init "$HOME/dots/syms/sqliterc.disposable" scratch.db
```

Performance tuning belongs to individual applications or to a session you
start explicitly. Set `PRAGMA` values in application code, or pass them to
one `sqlite3` invocation:

```bash
sqlite3 -cmd "PRAGMA journal_mode=WAL;" app.db
sqlite3 -noinit app.db
# Older sqlite3 builds without -noinit:
sqlite3 -init /dev/null app.db
```

`-noinit` skips `~/.sqliterc` for that process. Builds that lack `-noinit`
can pass an empty `-init` file instead. Setup and `./dots check` never open
user SQLite databases.

## Analytical / tabular

| Binary | Package id | Notes |
|--------|------------|-------|
| `duckdb` | `duckdb` | DuckDB **CLI** (distinct from any Python `duckdb` package) |
| `qsv` | `qsv` | CSV toolkit |
| `mlr` | `miller` | Name-indexed CSV/TSV/JSON |
| `vd` | `visidata` | Terminal spreadsheet |
| `jless` | `jless` | JSON pager |

Pre-existing ownership in `data` is preserved; Phase 5 only adds PostgreSQL
tools and diagnostics.

## Diagnostics

```bash
./dots check data              # binary presence / versions
./dots check data examples     # print examples (does not execute against files)
```

Checks may run `--version` / `--help` style probes only. They do **not** read
CSV, Parquet, JSON, or database contents.

## Platforms

Homebrew formulae on Darwin (and Homebrew-on-Linux when available). Linux native
maps may be empty for some ids → SKIP with a note (same pattern as other brew-
first CLIs).
