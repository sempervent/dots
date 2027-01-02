#!/usr/bin/env bash
# scripts/tests/tmux_config_test.sh — parse, passthrough default, reload idempotence
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
pass=0
fail=0
ok() { echo "OK: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

if ! command -v tmux >/dev/null 2>&1; then
	echo "SKIP: tmux not installed"
	exit 0
fi

echo "=== tmux config correctness ==="

grep -q 'allow-passhtrough' "${ROOT}/syms/tmux.conf" && bad "typo present in tmux.conf" || ok "no allow-passhtrough typo"
grep -q 'allow-passthrough off' "${ROOT}/syms/tmux.conf" && ok "passthrough default off" || bad "passthrough default missing"
if grep -E '^[[:space:]]*(setenv|export)[[:space:]]+TERM[[:space:]]+xterm-256color' "${ROOT}/syms/tmux.conf" >/dev/null; then
	bad "forced TERM=xterm-256color"
else
	ok "does not force TERM"
fi
[[ -f ${ROOT}/syms/tmux.plugin-free.conf ]] && ok "plugin-free profile present" || bad "plugin-free profile missing"
grep -q 'continuum-restore' "${ROOT}/syms/tmux.plugin-free.conf" && ok "plugin-free disables continuum restore" || bad "plugin-free continuum"

TMP="$(mktemp -d /tmp/dtt.XXXXXX)"
SOCK="dt$$${RANDOM}"
cleanup() {
	tmux -L "${SOCK}" kill-server >/dev/null 2>&1 || true
	rm -rf "${TMP}" "/tmp/dtm.$$"
}
trap cleanup EXIT
export HOME="${TMP}/home"
mkdir -p "${HOME}" "${TMP}"
export TMUX_TMPDIR="/tmp/dtm.$$"
mkdir -p "${TMUX_TMPDIR}"
unset TMUX TMUX_PANE || true

CONF="${TMP}/plugin-free.conf"
cp "${ROOT}/syms/tmux.plugin-free.conf" "${CONF}"
if tmux -L "${SOCK}" -f "${CONF}" new-session -d -s diag -x 80 -y 24 "sleep 20"; then
	ok "plugin-free config starts"
else
	bad "plugin-free config failed to start"
	echo "Passed: ${pass}  Failed: ${fail}"
	exit 1
fi

pt="$(tmux -L "${SOCK}" show-options -gv allow-passthrough 2>/dev/null || true)"
[[ ${pt} == off ]] && ok "isolated passthrough off" || bad "passthrough=${pt}"

feat1="$(tmux -L "${SOCK}" show-options -s terminal-features)"
over1="$(tmux -L "${SOCK}" show-options -g terminal-overrides)"
i=0
while [[ ${i} -lt 5 ]]; do
	tmux -L "${SOCK}" source-file "${CONF}"
	i=$((i + 1))
done
feat5="$(tmux -L "${SOCK}" show-options -s terminal-features)"
over5="$(tmux -L "${SOCK}" show-options -g terminal-overrides)"
[[ ${feat1} == "${feat5}" ]] && ok "terminal-features idempotent" || bad "features accumulated"
[[ ${over1} == "${over5}" ]] && ok "terminal-overrides idempotent" || bad "overrides accumulated"

# Typo must be rejected by the parser.
printf '%s\n' 'set -g allow-passhtrough on' >"${TMP}/typo.conf"
if tmux -L "${SOCK}" source-file "${TMP}/typo.conf" >"${TMP}/typo.out" 2>"${TMP}/typo.err"; then
	# tmux may return 0 while printing invalid option
	if grep -q 'invalid option' "${TMP}/typo.err" "${TMP}/typo.out"; then
		ok "typo reported invalid option"
	else
		bad "typo accepted without error"
	fi
else
	ok "typo source-file failed"
fi

# Stub plugins prove Catppuccin loads once and battery/continuum interpolate
# after status-right is assigned. Do not touch the operator plugin tree.
STUB_HOME="${TMP}/stub-home"
mkdir -p "${STUB_HOME}/.tmux/plugins/tpm" \
	"${STUB_HOME}/.tmux/plugins/tmux" \
	"${STUB_HOME}/.tmux/plugins/tmux-yank" \
	"${STUB_HOME}/.tmux/plugins/tmux-resurrect" \
	"${STUB_HOME}/.tmux/plugins/tmux-continuum" \
	"${STUB_HOME}/.tmux/plugins/tmux-battery"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"${STUB_HOME}/.tmux/plugins/tpm/tpm"
chmod +x "${STUB_HOME}/.tmux/plugins/tpm/tpm"
printf '%s\n' '#!/usr/bin/env bash' \
	'echo init >> "${HOME}/.catppuccin-inits"' \
	'tmux set-option -g @catppuccin_status_session "SESSION"' \
	'tmux set-option -g @catppuccin_status_directory "DIR"' \
	'tmux set-option -g @catppuccin_status_host "HOST"' \
	'tmux set-option -g @catppuccin_status_battery "BATTPLACE"' \
	'tmux set-option -g @catppuccin_status_date_time "TIME"' \
	>"${STUB_HOME}/.tmux/plugins/tmux/catppuccin.tmux"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"${STUB_HOME}/.tmux/plugins/tmux-yank/yank.tmux"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"${STUB_HOME}/.tmux/plugins/tmux-resurrect/resurrect.tmux"
printf '%s\n' '#!/usr/bin/env bash' \
	'cur="$(tmux show-option -gqv status-right)"' \
	'[[ ${cur} == *BATTOK* ]] || tmux set-option -g status-right "${cur/BATTPLACE/BATTOK}"' \
	>"${STUB_HOME}/.tmux/plugins/tmux-battery/battery.tmux"
printf '%s\n' '#!/usr/bin/env bash' \
	'cur="$(tmux show-option -gqv status-right)"' \
	'[[ ${cur} == *CONTSAVE* ]] || tmux set-option -g status-right "CONTSAVE${cur}"' \
	>"${STUB_HOME}/.tmux/plugins/tmux-continuum/continuum.tmux"
chmod +x "${STUB_HOME}/.tmux/plugins/tpm/tpm" \
	"${STUB_HOME}/.tmux/plugins/tmux/catppuccin.tmux" \
	"${STUB_HOME}/.tmux/plugins/tmux-yank/yank.tmux" \
	"${STUB_HOME}/.tmux/plugins/tmux-resurrect/resurrect.tmux" \
	"${STUB_HOME}/.tmux/plugins/tmux-battery/battery.tmux" \
	"${STUB_HOME}/.tmux/plugins/tmux-continuum/continuum.tmux"
cp "${ROOT}/syms/tmux.conf" "${STUB_HOME}/.tmux.conf"
printf '\nset -g @continuum-restore "off"\nset -g @continuum-save-interval "0"\n' >>"${STUB_HOME}/.tmux.conf"

SOCK2="ds$$${RANDOM}"
cleanup_stub() {
	tmux -L "${SOCK2}" kill-server >/dev/null 2>&1 || true
}
trap 'cleanup; cleanup_stub' EXIT
SAVED_HOME="${HOME}"
export HOME="${STUB_HOME}"
unset TMUX TMUX_PANE TMUX_PLUGIN_MANAGER_PATH || true
if tmux -L "${SOCK2}" -f "${STUB_HOME}/.tmux.conf" new-session -d -s diag -x 80 -y 24 "sleep 20"; then
	ok "stub plugin config starts"
else
	bad "stub plugin config failed to start"
fi
sleep 1
inits1="$(wc -l <"${STUB_HOME}/.catppuccin-inits" | tr -d ' ')"
[[ ${inits1} == 1 ]] && ok "Catppuccin stub initialized once" || bad "Catppuccin inits=${inits1}"
sr1="$(tmux -L "${SOCK2}" show-options -gv status-right)"
[[ ${sr1} == *BATTOK* ]] && ok "battery interpolated after status-right" || bad "battery not interpolated: ${sr1}"
[[ ${sr1} == *CONTSAVE* ]] && ok "continuum interpolated after status-right" || bad "continuum not interpolated: ${sr1}"
tmux -L "${SOCK2}" source-file "${STUB_HOME}/.tmux.conf"
sleep 1
inits2="$(wc -l <"${STUB_HOME}/.catppuccin-inits" | tr -d ' ')"
[[ ${inits2} == 2 ]] && ok "Catppuccin stub initialized once per reload" || bad "Catppuccin inits after reload=${inits2}"
sr2="$(tmux -L "${SOCK2}" show-options -gv status-right)"
[[ ${sr2} == *BATTOK* ]] && ok "battery interpolation survives reload" || bad "battery lost after reload: ${sr2}"
[[ ${sr2} == *CONTSAVE* ]] && ok "continuum interpolation survives reload" || bad "continuum lost after reload: ${sr2}"
cleanup_stub
export HOME="${SAVED_HOME}"

echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
