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

echo "=== dry-run does not mutate ==="
plan_repo="${TMP}/install"
mkdir -p "${plan_repo}"
git -C "${plan_repo}" init -q
git -C "${plan_repo}" config user.email dots@example.test
git -C "${plan_repo}" config user.name dots
echo v >"${plan_repo}/VERSION"
echo '#!/bin/sh' >"${plan_repo}/setup.sh"
git -C "${plan_repo}" add VERSION setup.sh
git -C "${plan_repo}" commit -q -m init
before="$(git -C "${plan_repo}" rev-parse HEAD)"
if DOTS_DIR="${plan_repo}" bash "${ROOT}/scripts/update.sh" --dry-run >"${out}" 2>"${err}"; then
	ok "dry-run exit 0"
else
	bad "dry-run failed"
	cat "${err}"
fi
after="$(git -C "${plan_repo}" rev-parse HEAD)"
[[ ${before} == "${after}" ]] && ok "dry-run left HEAD unchanged" || bad "dry-run changed HEAD"
grep -q 'dry-run' "${out}" && ok "dry-run printed plan" || bad "dry-run plan missing"

echo "=== other checkout refuses mutation ==="
other="${TMP}/dev-checkout"
mkdir -p "${other}"
git -C "${other}" init -q
git -C "${other}" config user.email dots@example.test
git -C "${other}" config user.name dots
echo v >"${other}/VERSION"
echo '#!/bin/sh' >"${other}/setup.sh"
git -C "${other}" add VERSION setup.sh
git -C "${other}" commit -q -m init
if (cd "${other}" && DOTS_DIR="${plan_repo}" bash "${ROOT}/scripts/update.sh" >"${out}" 2>"${err}"); then
	bad "other checkout mutated installation"
else
	ok "other checkout refused"
fi
[[ $(git -C "${plan_repo}" rev-parse HEAD) == "${before}" ]] && ok "installation HEAD unchanged" || bad "installation HEAD changed"

echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
