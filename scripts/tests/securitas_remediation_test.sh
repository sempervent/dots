#!/usr/bin/env bash
# scripts/tests/securitas_remediation_test.sh — H1/H2/H3/H4 disposable fixtures
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
pass=0
fail=0
ok() { echo "OK: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/dots-securitas.XXXXXX")"
cleanup() { chmod -R u+w "${TMP}" 2>/dev/null || true; rm -rf "${TMP}"; }
trap cleanup EXIT
export HOME="${TMP}/home"
mkdir -p "${HOME}"
DIR="${ROOT}"
export DIR
DRY_RUN=0

# shellcheck disable=SC1091
source "${ROOT}/helpers/backup.sh"
# shellcheck disable=SC1091
source "${ROOT}/helpers/launchers.sh"

echo "=== H1 unreadable colliding file fails capture ==="
echo readable >"${HOME}/.bashrc"
echo secret >"${HOME}/.zshrc"
chmod 000 "${HOME}/.zshrc"
if dots_backup_create --name h1 --reason test "${HOME}/.bashrc" "${HOME}/.zshrc" >/dev/null 2>"${TMP}/h1.err"; then
	bad "H1 create succeeded despite unreadable file"
else
	ok "H1 create failed closed"
fi
chmod 644 "${HOME}/.zshrc"

echo "=== H2 nested symlink is not copied as referent ==="
mkdir -p "${HOME}/.config/nvim" "${TMP}/outside"
echo OUTSIDE_SECRET >"${TMP}/outside/secret.txt"
echo init >"${HOME}/.config/nvim/init.lua"
ln -s "${TMP}/outside/secret.txt" "${HOME}/.config/nvim/escape-link"
hid="$(dots_backup_create --name h2 --reason test "${HOME}/.config/nvim" 2>/dev/null | tail -1)"
snapf="$(dots_backup_root)/${hid}/files/.config/nvim/escape-link"
if [[ -L ${snapf} ]]; then
	ok "H2 stored symlink"
else
	bad "H2 followed external symlink"
fi
if [[ -f ${snapf} && ! -L ${snapf} ]] && grep -q OUTSIDE_SECRET "${snapf}"; then
	bad "H2 copied outside secret"
else
	ok "H2 did not copy outside secret content as a regular file"
fi

echo "=== H3 failed pre-restore snapshot blocks restore ==="
echo live >"${HOME}/.zshrc"
rid="$(dots_backup_create --name h3 --reason test "${HOME}/.zshrc" 2>/dev/null | tail -1)"
echo changed >"${HOME}/.zshrc"
chmod 555 "$(dots_backup_root)"
if dots_backup_restore "${rid}" --yes >/dev/null 2>"${TMP}/h3.err"; then
	bad "H3 restore succeeded after snapshot failure"
else
	ok "H3 restore refused"
fi
chmod 755 "$(dots_backup_root)"
grep -q changed "${HOME}/.zshrc" && ok "H3 live file preserved" || bad "H3 live file mutated"

echo "=== H4 launcher backup before replace ==="
mkdir -p "${HOME}/.local/bin" "${ROOT}/scripts"
# Use a real script name that exists in the repo
echo 'USER BINARY notify' >"${HOME}/.local/bin/notify"
ensure_dir() { mkdir -p "$1"; }
DRY_RUN=0
_dots_link_script notify
if [[ -L ${HOME}/.local/bin/notify ]]; then
	ok "H4 launcher linked"
else
	bad "H4 launcher not linked"
fi
if grep -q 'USER BINARY notify' "${HOME}/.local/state/dots/launcher-backups"/notify.* 2>/dev/null; then
	ok "H4 original launcher content backed up"
else
	bad "H4 original content not backed up"
fi

echo "=== skill name sanitizer ==="
# shellcheck disable=SC1091
source "${ROOT}/helpers/skills_pack.sh"
if install_skill_from_source '../escape' 'local:skills/x' '' ''; then
	bad "unsafe skill name accepted"
else
	ok "unsafe skill name rejected"
fi

echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
