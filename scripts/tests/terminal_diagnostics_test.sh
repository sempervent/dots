#!/usr/bin/env bash
# scripts/tests/terminal_diagnostics_test.sh — read-only dots terminal contract
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
pass=0
fail=0
ok() {
	echo "OK: $1"
	pass=$((pass + 1))
}
bad() {
	echo "FAIL: $1" >&2
	fail=$((fail + 1))
}

TMP="$(mktemp -d "${TMPDIR:-/tmp}/dots-term-diag.XXXXXX")"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT
export HOME="${TMP}/home"
mkdir -p "${HOME}"

echo "=== dots terminal read-only diagnostics ==="

if "${ROOT}/dots" terminal --help >/tmp/dots-term-help.$$ 2>&1; then
	ok "help exit 0"
else
	bad "help failed"
fi
grep -qi 'read-only' /tmp/dots-term-help.$$ && ok "help says read-only" || bad "help missing read-only"
rm -f /tmp/dots-term-help.$$

out="$("${ROOT}/dots" terminal 2>&1)" || true
echo "${out}" | grep -q 'DOTS terminal diagnostics' && ok "human header" || bad "human header missing"
echo "${out}" | grep -q 'capture-pane cannot prove' && ok "documents capture-pane limitation" || bad "limitation missing"

json="$("${ROOT}/dots" terminal --json 2>/dev/null)" || true
echo "${json}" | grep -q '"inside_tmux"' && ok "json inside_tmux" || bad "json missing inside_tmux"
echo "${json}" | grep -q '"capture_pane_limitation"' && ok "json limitation" || bad "json limitation missing"

if "${ROOT}/dots" terminal --nope >/dev/null 2>&1; then
	bad "unknown arg succeeded"
else
	ok "unknown arg rejected"
fi

# Diagnostics must not create tmux state in HOME.
[[ ! -d ${HOME}/.tmux ]] && ok "no plugin dir created" || bad "diagnostics created ~/.tmux"

echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
