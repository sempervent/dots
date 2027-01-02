#!/usr/bin/env bash
# scripts/tests/sqliterc_test.sh — presentation-only SQLite CLI defaults
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
RC="${ROOT}/syms/sqliterc"
pass=0
fail=0
ok() { echo "OK: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

echo "=== sqliterc presentation defaults ==="

if [[ -f ${RC} ]]; then
	ok "canonical syms/sqliterc exists"
else
	bad "canonical syms/sqliterc missing"
	echo "FAILED: ${fail}" >&2
	exit 1
fi

if grep -Eiq '^[[:space:]]*source[[:space:]]*=[[:space:]]*"syms/sqliterc"' "${ROOT}/configs/links.toml" &&
	grep -Eiq '^[[:space:]]*target[[:space:]]*=[[:space:]]*"~/.sqliterc"' "${ROOT}/configs/links.toml"; then
	ok "links.toml deploys syms/sqliterc to ~/.sqliterc"
else
	bad "links.toml missing sqliterc mapping"
fi

if grep -Eiq '^[[:space:]]*\.headers[[:space:]]+on[[:space:]]*$' "${RC}"; then
	ok "headers enabled"
else
	bad "headers setting missing"
fi
if grep -Eiq '^[[:space:]]*\.mode[[:space:]]+column[[:space:]]*$' "${RC}"; then
	ok "column mode enabled"
else
	bad "column mode missing"
fi
if grep -Eiq '^[[:space:]]*\.timeout[[:space:]]+5000[[:space:]]*$' "${RC}"; then
	ok "busy timeout is 5000 ms"
else
	bad "timeout setting missing"
fi

if grep -Eiq '^[[:space:]]*\.output\b' "${RC}"; then
	bad "sqliterc still redirects output"
else
	ok "no output redirection"
fi

unsafe=0
for pragma in synchronous journal_mode locking_mode cache_size; do
	if grep -Eiq "^[[:space:]]*PRAGMA[[:space:]]+${pragma}\\b" "${RC}"; then
		bad "sqliterc sets global PRAGMA ${pragma}"
		unsafe=1
	fi
done
if [[ ${unsafe} -eq 0 ]]; then
	ok "no global durability, journal, lock, or cache PRAGMA"
fi

if grep -Eiq '^[[:space:]]*PRAGMA\b' "${RC}"; then
	bad "sqliterc contains a PRAGMA statement"
else
	ok "sqliterc contains presentation commands only"
fi

if ! command -v sqlite3 >/dev/null 2>&1; then
	bad "sqlite3 CLI is required for session tests"
	echo "FAILED: ${fail}" >&2
	exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
	bad "python3 is required for sqlite fixtures"
	echo "FAILED: ${fail}" >&2
	exit 1
fi

TMP="$(mktemp -d)"
holder_pid=""
cleanup() {
	if [[ -n ${holder_pid} ]]; then
		kill "${holder_pid}" >/dev/null 2>&1 || true
		wait "${holder_pid}" >/dev/null 2>&1 || true
	fi
	rm -rf "${TMP}"
}
trap cleanup EXIT

EMPTY_INIT="${TMP}/empty.sqliterc"
: >"${EMPTY_INIT}"

# SQLite 3.46+ supports -noinit. Older distro builds skip ~/.sqliterc with
# an empty -init file instead.
sqlite_without_rc() {
	local help
	help="$(sqlite3 -help 2>&1 || true)"
	if printf '%s\n' "${help}" | grep -q -- '-noinit'; then
		sqlite3 -noinit "$@"
	else
		sqlite3 -init "${EMPTY_INIT}" "$@"
	fi
}

DB="${TMP}/writable.db"
RO_DB="${TMP}/readonly.db"
WAL_DB="${TMP}/wal.db"

python3 - "${DB}" "${RO_DB}" "${WAL_DB}" <<'PY'
import sqlite3
import sys

writable, readonly, wal = sys.argv[1:4]

con = sqlite3.connect(writable)
con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, note TEXT)")
con.execute("INSERT INTO t(note) VALUES (NULL)")
con.commit()
con.close()

con = sqlite3.connect(readonly)
con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, note TEXT)")
con.execute("INSERT INTO t(note) VALUES ('keep')")
con.commit()
con.close()

con = sqlite3.connect(wal)
con.execute("PRAGMA journal_mode=WAL")
con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, note TEXT)")
con.execute("INSERT INTO t(note) VALUES ('wal')")
con.commit()
con.close()
PY

# Python checkpoints WAL sidecars on close. A read-only WAL open needs those
# files present, so keep a holder connection for the duration of that check.
python3 - "${WAL_DB}" <<'PY' &
import sqlite3
import sys
import time

con = sqlite3.connect(sys.argv[1])
con.execute("SELECT note FROM t").fetchone()
time.sleep(30)
con.close()
PY
holder_pid=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do
	[[ -f ${WAL_DB}-shm && -f ${WAL_DB}-wal ]] && break
	sleep 0.1
done
if [[ ! -f ${WAL_DB}-shm || ! -f ${WAL_DB}-wal ]]; then
	bad "WAL sidecar files were not created"
	kill "${holder_pid}" >/dev/null 2>&1 || true
	wait "${holder_pid}" >/dev/null 2>&1 || true
	echo "FAILED: ${fail}" >&2
	exit 1
fi
ok "WAL sidecar files present for read-only open"

pragma_query='PRAGMA synchronous; PRAGMA journal_mode; PRAGMA locking_mode; PRAGMA cache_size;'

baseline="$(sqlite_without_rc -batch -noheader -list "${DB}" "${pragma_query}")"
with_rc="$(sqlite3 -init "${RC}" -batch -noheader -list "${DB}" "${pragma_query}")"
if [[ ${baseline} == "${with_rc}" ]]; then
	ok "writable session keeps SQLite durability, journal, lock, and cache defaults"
else
	bad "writable session changed SQLite pragmas (baseline=${baseline//$'\n'/,} rc=${with_rc//$'\n'/,})"
fi

write_out="$(sqlite3 -init "${RC}" -batch "${DB}" "INSERT INTO t(note) VALUES ('written'); SELECT id, note FROM t ORDER BY id;")"
if printf '%s\n' "${write_out}" | grep -q 'written'; then
	ok "writable session can insert and display rows"
else
	bad "writable session output unexpected: ${write_out}"
fi

before_hash="$(cksum "${RO_DB}")"
sqlite3 -init "${RC}" -batch -readonly "${RO_DB}" "SELECT id, note FROM t;" >/dev/null
after_hash="$(cksum "${RO_DB}")"
if [[ ${before_hash} == "${after_hash}" ]]; then
	ok "read-only inspection does not modify the database file"
else
	bad "read-only inspection changed the database file"
fi

chmod a-w "${RO_DB}"
set +e
ro_out="$(sqlite3 -init "${RC}" -batch -readonly "${RO_DB}" "SELECT id, note FROM t;" 2>&1)"
ro_rc=$?
set -e
chmod u+w "${RO_DB}"
if [[ ${ro_rc} -eq 0 ]] && printf '%s\n' "${ro_out}" | grep -q 'keep'; then
	ok "read-only delete-mode database opens without initialization errors"
else
	bad "read-only delete-mode session failed (rc=${ro_rc}): ${ro_out}"
fi

set +e
wal_out="$(sqlite3 -init "${RC}" -batch -readonly "${WAL_DB}" "SELECT id, note FROM t;" 2>&1)"
wal_rc=$?
set -e
kill "${holder_pid}" >/dev/null 2>&1 || true
wait "${holder_pid}" >/dev/null 2>&1 || true
if [[ ${wal_rc} -eq 0 ]] && printf '%s\n' "${wal_out}" | grep -q 'wal' &&
	! printf '%s\n' "${wal_out}" | grep -Eiq 'disk I/O error|readonly|attempt to write'; then
	ok "read-only WAL database opens without initialization errors"
else
	bad "read-only WAL session failed (rc=${wal_rc}): ${wal_out}"
fi

ro_pragmas="$(sqlite3 -init "${RC}" -batch -noheader -list -readonly "${RO_DB}" "${pragma_query}")"
ro_base="$(sqlite_without_rc -batch -noheader -list -readonly "${RO_DB}" "${pragma_query}")"
if [[ ${ro_pragmas} == "${ro_base}" ]]; then
	ok "read-only session keeps SQLite defaults"
else
	bad "read-only session changed SQLite pragmas"
fi

if grep -qi 'performance tuning belongs' "${ROOT}/docs/using/data-tooling.md"; then
	ok "docs assign performance tuning to applications or explicit sessions"
else
	bad "docs missing performance-tuning guidance"
fi
if grep -q 'sqliterc.disposable' "${ROOT}/configs/links.toml"; then
	bad "disposable SQLite profile is linked automatically"
else
	ok "disposable SQLite profile is not installed automatically"
fi
if grep -Eiq 'PRAGMA' "${ROOT}/syms/sqliterc.disposable"; then
	ok "disposable profile exists as an explicit opt-in file"
else
	bad "disposable profile missing"
fi

install_a="${TMP}/sqliterc.a"
install_b="${TMP}/sqliterc.b"
cp "${RC}" "${install_a}"
cp "${RC}" "${install_b}"
if cmp -s "${install_a}" "${install_b}" &&
	cmp -s "${install_a}" "${RC}"; then
	ok "SQLite configuration installation is idempotent"
else
	bad "SQLite configuration copy drifted"
fi

echo "passed=${pass} failed=${fail}"
if [[ ${fail} -ne 0 ]]; then
	exit 1
fi
