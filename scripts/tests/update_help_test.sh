#!/usr/bin/env bash
# scripts/tests/update_help_test.sh — update.sh --help must not mutate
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

TMP="$(mktemp -d "${TMPDIR:-/tmp}/dots-update-help.XXXXXX")"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT

missing="${TMP}/not-a-checkout"
out="${TMP}/help.out"
err="${TMP}/help.err"

if DOTS_DIR="${missing}" bash "${ROOT}/scripts/update.sh" --help >"${out}" 2>"${err}"; then
	ok "help exit 0"
else
	bad "help exit $?"
fi
grep -q 'Usage: scripts/update.sh' "${out}" && ok "help prints usage" || bad "help usage missing"
[[ ! -e ${missing} ]] && ok "help did not create DOTS_DIR" || bad "help created DOTS_DIR"

if DOTS_DIR="${missing}" bash "${ROOT}/scripts/update.sh" -h >"${out}" 2>"${err}"; then
	ok "-h exit 0"
else
	bad "-h exit $?"
fi

if DOTS_DIR="${missing}" bash "${ROOT}/scripts/update.sh" --nope >"${out}" 2>"${err}"; then
	bad "unknown arg succeeded"
else
	ok "unknown arg rejected"
fi
[[ ! -e ${missing} ]] && ok "unknown arg did not create DOTS_DIR" || bad "unknown arg created DOTS_DIR"

echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
