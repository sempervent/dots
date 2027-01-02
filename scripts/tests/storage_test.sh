#!/usr/bin/env bash
# scripts/tests/storage_test.sh — SPATIUM auditor contracts
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
pass=0
fail=0
ok() { echo "OK: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

TMP="$(mktemp -d)"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT
HOME_FIX="${TMP}/home"
mkdir -p "${HOME_FIX}/dev/demo/target" "${HOME_FIX}/dev/demo/.git" \
	"${HOME_FIX}/dev/sempervent-baseline-artifacts/colonia" \
	"${TMP}/outside" "${HOME_FIX}/.Trash"
echo 'fn main(){}' >"${HOME_FIX}/dev/demo/src.rs"
dd if=/dev/zero of="${HOME_FIX}/dev/demo/target/blob" bs=1024 count=128 >/dev/null 2>&1
dd if=/dev/zero of="${HOME_FIX}/dev/sempervent-baseline-artifacts/colonia/blob" bs=1024 count=128 >/dev/null 2>&1
ln -s "${TMP}/outside" "${HOME_FIX}/dev/demo/target/escape"
echo secret >"${TMP}/outside/keep"

export HOME="${HOME_FIX}"
PY=python3
if "${ROOT}/helpers/python_runtime.sh" >/dev/null 2>&1; then
	:
fi
# Prefer a tomllib interpreter when available.
if command -v python3.14 >/dev/null 2>&1; then
	PY=python3.14
elif [[ -x /opt/homebrew/bin/python3 ]]; then
	PY=/opt/homebrew/bin/python3
fi

audit_json="$("${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" audit --json --root "${HOME_FIX}/dev" --min-mib 0)"
if printf '%s\n' "${audit_json}" | "${PY}" -c 'import json,sys; d=json.load(sys.stdin); assert d["schema"]=="dots.storage.v1"; assert "disk" in d and "findings" in d'; then
	ok "JSON schema dots.storage.v1"
else
	bad "JSON schema invalid"
fi
if printf '%s\n' "${audit_json}" | grep -q 'sempervent-baseline-artifacts'; then
	ok "auditor reports baseline artifact tree"
else
	bad "auditor missed baseline artifact fixture"
fi
if printf '%s\n' "${audit_json}" | grep -q '"class": "active_workload"'; then
	ok "baseline artifacts classified as active workload"
else
	bad "baseline artifacts not classified active"
fi
if printf '%s\n' "${audit_json}" | grep -q "${TMP}/outside/keep"; then
	bad "auditor followed a symlink outside the fixture"
else
	ok "auditor does not follow symlink escapes"
fi

dry="$("${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/demo/target" --dry-run --json)"
if [[ -d ${HOME_FIX}/dev/demo/target ]] && printf '%s\n' "${dry}" | grep -q '"dry_run": true'; then
	ok "cleanup dry-run leaves target in place"
else
	bad "cleanup dry-run mutated or lacked dry_run"
fi

if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}" --dry-run >/dev/null 2>&1; then
	bad "cleanup of HOME should refuse"
else
	ok "cleanup refuses HOME"
fi
if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/demo/.git" --yes >/dev/null 2>&1; then
	bad "cleanup of .git should refuse"
else
	ok "cleanup refuses Git metadata"
fi
if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/sempervent-baseline-artifacts" --yes >/dev/null 2>&1; then
	bad "cleanup of active artifacts should refuse"
else
	[[ -d ${HOME_FIX}/dev/sempervent-baseline-artifacts ]] && ok "cleanup refuses active evaluation artifacts" || bad "active artifacts were removed"
fi
if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/demo/target/escape" --yes >/dev/null 2>&1; then
	bad "cleanup of a symlink path should refuse"
else
	[[ -f ${TMP}/outside/keep ]] && ok "cleanup refuses symlink paths" || bad "symlink cleanup removed outside data"
fi
if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/demo" --yes >/dev/null 2>&1; then
	bad "cleanup of a source tree should refuse"
else
	[[ -f ${HOME_FIX}/dev/demo/src.rs ]] && ok "cleanup refuses source trees" || bad "source tree was removed"
fi

# Apply cleanup only on the regenerable fixture target.
if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" cleanup --path "${HOME_FIX}/dev/demo/target" --yes >/dev/null; then
	if [[ ! -d ${HOME_FIX}/dev/demo/target && -f ${TMP}/outside/keep && -f ${HOME_FIX}/dev/demo/src.rs ]]; then
		ok "cleanup removes regenerable target and does not follow symlink"
	else
		bad "cleanup escaped fixture boundaries"
	fi
else
	bad "cleanup --yes failed on regenerable fixture"
fi

if "${PY}" "${ROOT}/helpers/storage.py" --repo "${ROOT}" preflight --require-gib 0 >/dev/null; then
	ok "preflight succeeds when requirement is zero"
else
	bad "preflight failed unexpectedly"
fi

echo "passed=${pass} failed=${fail}"
[[ ${fail} -eq 0 ]]
