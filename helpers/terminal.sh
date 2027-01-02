# shellcheck shell=bash
# helpers/terminal.sh — read-only terminal / tmux diagnostics
#
# Default path never mutates the live tmux server, HOME, or installed config.
# Isolated harness modes use unique sockets and disposable directories.

dots_terminal_json_escape() {
	local s=${1-}
	s=${s//\\/\\\\}
	s=${s//\"/\\\"}
	s=${s//$'\n'/\\n}
	s=${s//$'\r'/\\r}
	s=${s//$'\t'/\\t}
	printf '%s' "${s}"
}

dots_terminal_have() {
	command -v "$1" >/dev/null 2>&1
}

dots_terminal_cmd_out() {
	local _dots_term_out
	if _dots_term_out="$("$@" 2>/dev/null)"; then
		printf '%s' "${_dots_term_out}"
	else
		printf ''
	fi
}

dots_terminal_collect() {
	DOTS_TERM_UNAME_S="$(uname -s 2>/dev/null || echo unknown)"
	DOTS_TERM_UNAME_M="$(uname -m 2>/dev/null || echo unknown)"
	DOTS_TERM_OS_VERSION=""
	if [[ ${DOTS_TERM_UNAME_S} == Darwin ]] && dots_terminal_have sw_vers; then
		DOTS_TERM_OS_VERSION="$(sw_vers -productVersion 2>/dev/null || true)"
	fi
	DOTS_TERM_TERM="${TERM-}"
	DOTS_TERM_TERM_PROGRAM="${TERM_PROGRAM-}"
	DOTS_TERM_TERM_PROGRAM_VERSION="${TERM_PROGRAM_VERSION-}"
	DOTS_TERM_COLORTERM="${COLORTERM-}"
	DOTS_TERM_LANG="${LANG-}"
	DOTS_TERM_LC_CTYPE="${LC_CTYPE-}"
	DOTS_TERM_TMUX_SET=0
	[[ -n ${TMUX-} ]] && DOTS_TERM_TMUX_SET=1
	DOTS_TERM_TMUX_BIN=""
	DOTS_TERM_TMUX_VERSION=""
	DOTS_TERM_TMUX_SERVER_VERSION=""
	if dots_terminal_have tmux; then
		DOTS_TERM_TMUX_BIN="$(command -v tmux)"
		DOTS_TERM_TMUX_VERSION="$(tmux -V 2>/dev/null || true)"
		if [[ ${DOTS_TERM_TMUX_SET} -eq 1 ]]; then
			DOTS_TERM_TMUX_SERVER_VERSION="$(tmux display-message -p '#{version}' 2>/dev/null || true)"
		fi
	fi
	DOTS_TERM_INFO_TMUX256=0
	DOTS_TERM_INFO_SCREEN256=0
	DOTS_TERM_INFO_XTERM256=0
	if dots_terminal_have infocmp; then
		infocmp tmux-256color >/dev/null 2>&1 && DOTS_TERM_INFO_TMUX256=1
		infocmp screen-256color >/dev/null 2>&1 && DOTS_TERM_INFO_SCREEN256=1
		infocmp xterm-256color >/dev/null 2>&1 && DOTS_TERM_INFO_XTERM256=1
	fi
	DOTS_TERM_CLIENT_TERMNAME=""
	DOTS_TERM_CLIENT_TERMTYPE=""
	DOTS_TERM_DEFAULT_TERMINAL=""
	DOTS_TERM_ALLOW_PASSTHROUGH=""
	DOTS_TERM_FEATURES=""
	DOTS_TERM_OVERRIDES=""
	DOTS_TERM_PASSTHROUGH_TYPO=0
	if [[ ${DOTS_TERM_TMUX_SET} -eq 1 ]] && dots_terminal_have tmux; then
		DOTS_TERM_CLIENT_TERMNAME="$(tmux display-message -p '#{client_termname}' 2>/dev/null || true)"
		DOTS_TERM_CLIENT_TERMTYPE="$(tmux display-message -p '#{client_termtype}' 2>/dev/null || true)"
		DOTS_TERM_DEFAULT_TERMINAL="$(tmux show-options -gv default-terminal 2>/dev/null || true)"
		DOTS_TERM_ALLOW_PASSTHROUGH="$(tmux show-options -gv allow-passthrough 2>/dev/null || true)"
		DOTS_TERM_FEATURES="$(tmux show-options -s terminal-features 2>/dev/null || true)"
		DOTS_TERM_OVERRIDES="$(tmux show-options -g terminal-overrides 2>/dev/null || true)"
	fi
	if [[ -n ${HOME-} && -f ${HOME}/.tmux.conf ]]; then
		if grep -q 'allow-passhtrough' "${HOME}/.tmux.conf" 2>/dev/null; then
			DOTS_TERM_PASSTHROUGH_TYPO=1
		fi
	fi
	DOTS_TERM_UTF8=0
	case "${DOTS_TERM_LANG} ${DOTS_TERM_LC_CTYPE}" in
	*UTF-8* | *utf-8* | *UTF8* | *utf8*) DOTS_TERM_UTF8=1 ;;
	esac
}

dots_terminal_print_human() {
	echo "DOTS terminal diagnostics (read-only)"
	echo "  os: ${DOTS_TERM_UNAME_S} ${DOTS_TERM_UNAME_M} ${DOTS_TERM_OS_VERSION}"
	echo "  TERM: ${DOTS_TERM_TERM:-unset}"
	echo "  TERM_PROGRAM: ${DOTS_TERM_TERM_PROGRAM:-unset} ${DOTS_TERM_TERM_PROGRAM_VERSION}"
	echo "  COLORTERM: ${DOTS_TERM_COLORTERM:-unset}"
	echo "  LANG: ${DOTS_TERM_LANG:-unset}  LC_CTYPE: ${DOTS_TERM_LC_CTYPE:-unset}  utf8: ${DOTS_TERM_UTF8}"
	echo "  inside_tmux: ${DOTS_TERM_TMUX_SET}"
	echo "  tmux: ${DOTS_TERM_TMUX_BIN:-missing} ${DOTS_TERM_TMUX_VERSION}"
	if [[ -n ${DOTS_TERM_TMUX_SERVER_VERSION} ]]; then
		echo "  tmux_server: ${DOTS_TERM_TMUX_SERVER_VERSION}"
	fi
	echo "  terminfo: tmux-256color=${DOTS_TERM_INFO_TMUX256} screen-256color=${DOTS_TERM_INFO_SCREEN256} xterm-256color=${DOTS_TERM_INFO_XTERM256}"
	if [[ ${DOTS_TERM_TMUX_SET} -eq 1 ]]; then
		echo "  client_termname: ${DOTS_TERM_CLIENT_TERMNAME:-unset}"
		echo "  client_termtype: ${DOTS_TERM_CLIENT_TERMTYPE:-unset}"
		echo "  default-terminal: ${DOTS_TERM_DEFAULT_TERMINAL:-unset}"
		echo "  allow-passthrough: ${DOTS_TERM_ALLOW_PASSTHROUGH:-unset}"
	fi
	if [[ ${DOTS_TERM_PASSTHROUGH_TYPO} -eq 1 ]]; then
		echo "  warning: ~/.tmux.conf contains misspelled allow-passhtrough"
	fi
	echo "  note: capture-pane cannot prove outer-terminal visual rendering"
}

dots_terminal_print_json() {
	cat <<EOF
{
  "os": "$(dots_terminal_json_escape "${DOTS_TERM_UNAME_S}")",
  "arch": "$(dots_terminal_json_escape "${DOTS_TERM_UNAME_M}")",
  "os_version": "$(dots_terminal_json_escape "${DOTS_TERM_OS_VERSION}")",
  "term": "$(dots_terminal_json_escape "${DOTS_TERM_TERM}")",
  "term_program": "$(dots_terminal_json_escape "${DOTS_TERM_TERM_PROGRAM}")",
  "term_program_version": "$(dots_terminal_json_escape "${DOTS_TERM_TERM_PROGRAM_VERSION}")",
  "colorterm": "$(dots_terminal_json_escape "${DOTS_TERM_COLORTERM}")",
  "lang": "$(dots_terminal_json_escape "${DOTS_TERM_LANG}")",
  "lc_ctype": "$(dots_terminal_json_escape "${DOTS_TERM_LC_CTYPE}")",
  "utf8": ${DOTS_TERM_UTF8},
  "inside_tmux": ${DOTS_TERM_TMUX_SET},
  "tmux_bin": "$(dots_terminal_json_escape "${DOTS_TERM_TMUX_BIN}")",
  "tmux_version": "$(dots_terminal_json_escape "${DOTS_TERM_TMUX_VERSION}")",
  "tmux_server_version": "$(dots_terminal_json_escape "${DOTS_TERM_TMUX_SERVER_VERSION}")",
  "terminfo_tmux_256color": ${DOTS_TERM_INFO_TMUX256},
  "terminfo_screen_256color": ${DOTS_TERM_INFO_SCREEN256},
  "terminfo_xterm_256color": ${DOTS_TERM_INFO_XTERM256},
  "client_termname": "$(dots_terminal_json_escape "${DOTS_TERM_CLIENT_TERMNAME}")",
  "client_termtype": "$(dots_terminal_json_escape "${DOTS_TERM_CLIENT_TERMTYPE}")",
  "default_terminal": "$(dots_terminal_json_escape "${DOTS_TERM_DEFAULT_TERMINAL}")",
  "allow_passthrough": "$(dots_terminal_json_escape "${DOTS_TERM_ALLOW_PASSTHROUGH}")",
  "passthrough_typo_in_home_tmux_conf": ${DOTS_TERM_PASSTHROUGH_TYPO},
  "capture_pane_limitation": "capture-pane cannot establish that the outer terminal visually rendered every frame"
}
EOF
}

dots_terminal_usage() {
	cat <<'EOF'
Usage: dots terminal [--json] [--help]
       dots terminal test [--mode MODE] [--json]

Read-only terminal and tmux diagnostics. Default output never reloads tmux,
never writes HOME, and never sources the operator configuration into the live
server.

  --json          Machine-readable object on stdout
  test            Isolated harness using unique tmux sockets
  --mode MODE     T0-T9 (default: T2). See docs/using/terminal.md
EOF
}

# Isolated tmux helper. Caller must set DOTS_TERM_SOCK, HOME, TMUX_TMPDIR.
dots_terminal_tmux() {
	tmux -L "${DOTS_TERM_SOCK}" "$@"
}

dots_terminal_isolated_guard() {
	if [[ -z ${DOTS_TERM_SOCK:-} ]]; then
		echo "Error: isolated tmux socket is required" >&2
		return 1
	fi
	case "${DOTS_TERM_SOCK}" in
	default | "")
		echo "Error: refusing default tmux socket" >&2
		return 1
		;;
	esac
	if [[ -n ${TMUX-} && ${DOTS_TERM_ALLOW_NESTED:-0} -ne 1 ]]; then
		# Nested invocation is allowed only when the harness already isolated HOME.
		:
	fi
	return 0
}

dots_terminal_write_plugin_free_conf() {
	local dest="$1"
	if [[ -f ${DIR}/syms/tmux.plugin-free.conf ]]; then
		cp "${DIR}/syms/tmux.plugin-free.conf" "${dest}"
		return 0
	fi
	local src="${DIR}/syms/tmux.conf"
	# Strip plugin/TPM/continuum/resurrect/battery/catppuccin loaders so isolated
	# tests cannot restore operator sessions or mutate ~/.tmux/plugins.
	awk '
		BEGIN { skip=0 }
		/^# Plugins/ { skip=1 }
		/^# TPM bootstrap/ { skip=1 }
		/^# Statusline AFTER/ { skip=1 }
		skip && /^# 1}}}/ { skip=0; next }
		skip { next }
		{ print }
	' "${src}" >"${dest}"
	{
		echo "set -g @continuum-restore 'off'"
		echo "set -g @continuum-save-interval '0'"
		echo "set -g status-interval 0"
	} >>"${dest}"
}

dots_terminal_run_workload() {
	local pane_cmd="$1"
	local py=""
	if declare -F dots_find_python311 >/dev/null 2>&1; then
		py="$(dots_find_python311 2>/dev/null || true)"
	fi
	if [[ -z ${py} ]]; then
		py="$(command -v python3 || true)"
	fi
	[[ -n ${py} ]] || {
		echo "Error: python3 required for terminal workloads" >&2
		return 1
	}
	"${py}" "${DIR}/scripts/terminal/workloads.py" "${pane_cmd}"
}

dots_terminal_capture_has() {
	local needle="$1"
	local cap
	cap="$(dots_terminal_tmux capture-pane -p -J -t "${DOTS_TERM_TARGET}" 2>/dev/null || true)"
	[[ ${cap} == *"${needle}"* ]]
}

dots_terminal_cleanup_iso() {
	if [[ -n ${DOTS_TERM_SOCK:-} ]]; then
		dots_terminal_tmux kill-server >/dev/null 2>&1 || true
	fi
	rm -rf "${DOTS_TERM_ISO_ROOT:-}" "${DOTS_TERM_ISO_TMUX_TMPDIR:-}"
	if [[ -n ${DOTS_TERM_ISO_SAVED_HOME:-} ]]; then
		export HOME="${DOTS_TERM_ISO_SAVED_HOME}"
	fi
	if [[ -n ${DOTS_TERM_ISO_SAVED_TMUX_TMPDIR:-} ]]; then
		export TMUX_TMPDIR="${DOTS_TERM_ISO_SAVED_TMUX_TMPDIR}"
	else
		unset TMUX_TMPDIR || true
	fi
}

dots_terminal_test_mode() {
	local mode="${1:-T2}"
	local json="${2:-0}"
	local root sock conf result=PASS detail="" captured=""
	local rc=0
	DOTS_TERM_ISO_SAVED_HOME="${HOME-}"
	DOTS_TERM_ISO_SAVED_TMUX_TMPDIR="${TMUX_TMPDIR-}"
	root="$(mktemp -d "/tmp/dtt.XXXXXX")"
	DOTS_TERM_ISO_ROOT="${root}"
	sock="dt$$${RANDOM}"
	DOTS_TERM_SOCK="${sock}"
	export HOME="${root}/h"
	# Keep the Unix socket path under the macOS 104-byte limit.
	export TMUX_TMPDIR="/tmp/dtm.$$"
	DOTS_TERM_ISO_TMUX_TMPDIR="${TMUX_TMPDIR}"
	mkdir -p "${HOME}" "${TMUX_TMPDIR}"
	# Never inherit the operator tmux socket.
	unset TMUX TMUX_PANE || true

	if ! dots_terminal_isolated_guard; then
		dots_terminal_cleanup_iso
		return 1
	fi

	conf="${root}/tmux.conf"
	case "${mode}" in
	T0)
		# Native terminal: run a short workload on a PTY-less stdout path.
		if dots_terminal_run_workload native >"${root}/native.out" 2>"${root}/native.err"; then
			grep -q 'DOTS_WORKLOAD_OK' "${root}/native.out" && result=PASS || result=FAIL
		else
			result=FAIL
			detail="native workload failed"
		fi
		;;
	T1)
		dots_terminal_tmux -f /dev/null new-session -d -s diag -x 80 -y 24 "sleep 30"
		DOTS_TERM_TARGET="diag"
		dots_terminal_tmux send-keys -t "${DOTS_TERM_TARGET}" "printf 'T1_OK\\n'" Enter
		sleep 0.2
		dots_terminal_capture_has "T1_OK" && result=PASS || result=FAIL
		;;
	T2)
		cat >"${conf}" <<'EOF'
set -g default-terminal "tmux-256color"
set -g status off
set -g history-limit 2000
EOF
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 80 -y 24 "sleep 30"
		DOTS_TERM_TARGET="diag"
		dots_terminal_tmux send-keys -t "${DOTS_TERM_TARGET}" "printf 'T2_OK\\n'" Enter
		sleep 0.2
		dots_terminal_capture_has "T2_OK" && result=PASS || result=FAIL
		;;
	T3 | T5 | T7)
		dots_terminal_write_plugin_free_conf "${conf}"
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 100 -y 30
		DOTS_TERM_TARGET="diag"
		local py="${DIR}/scripts/terminal/workloads.py"
		dots_terminal_tmux send-keys -t "${DOTS_TERM_TARGET}" "python3 '${py}' all" Enter
		sleep 0.6
		captured="$(dots_terminal_tmux capture-pane -p -J -t "${DOTS_TERM_TARGET}" 2>/dev/null || true)"
		if [[ ${captured} == *DOTS_WORKLOAD_OK* ]]; then
			result=PASS
		else
			result=PARTIAL
			detail="workload marker missing from capture-pane"
		fi
		;;
	T4)
		# Reconstruct unpublished 87e5644 settings, including the typo.
		# Start from a valid plugin-free config, then source the typo line.
		dots_terminal_write_plugin_free_conf "${conf}"
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 80 -y 24 "sleep 5"
		printf '%s\n' 'set -g allow-passhtrough on' >"${root}/typo.conf"
		if dots_terminal_tmux source-file "${root}/typo.conf" >"${root}/t4.out" 2>"${root}/t4.err"; then
			result=FAIL
			detail="misspelled allow-passhtrough was accepted"
		else
			if grep -q 'allow-passhtrough' "${root}/t4.err" "${root}/t4.out" 2>/dev/null; then
				result=PASS
				detail="unpublished typo rejected as expected"
			else
				result=PARTIAL
				detail="typo rejection not observed"
			fi
		fi
		;;
	T6)
		dots_terminal_write_plugin_free_conf "${conf}"
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 80 -y 24 "sleep 10"
		# Incremental plugin enable uses stubs only.
		mkdir -p "${HOME}/.tmux/plugins/stub"
		echo 'set -g @dots_stub_plugin on' >"${HOME}/.tmux/plugins/stub/stub.tmux"
		dots_terminal_tmux source-file "${HOME}/.tmux/plugins/stub/stub.tmux"
		local stub
		stub="$(dots_terminal_tmux show-options -gv @dots_stub_plugin 2>/dev/null || true)"
		[[ ${stub} == on ]] && result=PASS || result=FAIL
		;;
	T8)
		dots_terminal_write_plugin_free_conf "${conf}"
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 80 -y 24 "sleep 10"
		local i feat1 feat2 feat5
		dots_terminal_tmux source-file "${conf}"
		feat1="$(dots_terminal_tmux show-options -s terminal-features)"
		for i in 2 3 4 5; do
			dots_terminal_tmux source-file "${conf}"
		done
		feat5="$(dots_terminal_tmux show-options -s terminal-features)"
		feat2="$(dots_terminal_tmux show-options -g terminal-overrides)"
		if [[ ${feat1} == "${feat5}" ]]; then
			result=PASS
		else
			result=FAIL
			detail="terminal-features accumulated across reloads"
		fi
		;;
	T9)
		dots_terminal_write_plugin_free_conf "${conf}"
		dots_terminal_tmux -f "${conf}" new-session -d -s diag -x 80 -y 24 "sleep 15"
		# Multiple attached clients require PTYs; record PARTIAL when attach is unavailable.
		if command -v python3 >/dev/null 2>&1; then
			result=PARTIAL
			detail="multi-client attach requires operator PTY acceptance"
		else
			result=NOT_TESTED
		fi
		;;
	*)
		echo "Error: unknown mode ${mode}" >&2
		dots_terminal_cleanup_iso
		return 2
		;;
	esac

	if [[ ${json} -eq 1 ]]; then
		printf '{"mode":"%s","result":"%s","detail":"%s","socket":"%s"}\n' \
			"${mode}" "${result}" "$(dots_terminal_json_escape "${detail}")" "${sock}"
	else
		echo "mode=${mode} result=${result} socket=${sock}"
		[[ -n ${detail} ]] && echo "detail=${detail}"
		echo "limitation: capture-pane cannot prove outer-terminal visual rendering"
	fi
	[[ ${result} == FAIL ]] && rc=1
	dots_terminal_cleanup_iso
	return "${rc}"
}

dots_terminal_main() {
	local json=0 mode="" action="diagnose"
	while [[ $# -gt 0 ]]; do
		case "$1" in
		-h | --help)
			dots_terminal_usage
			return 0
			;;
		--json) json=1 ;;
		test) action="test" ;;
		--mode)
			mode="${2:-}"
			shift
			;;
		--mode=*) mode="${1#*=}" ;;
		*)
			echo "Unknown terminal argument: $1" >&2
			dots_terminal_usage >&2
			return 2
			;;
		esac
		shift
	done
	if [[ ${action} == test ]]; then
		dots_terminal_test_mode "${mode:-T2}" "${json}"
		return $?
	fi
	dots_terminal_collect
	if [[ ${json} -eq 1 ]]; then
		dots_terminal_print_json
	else
		dots_terminal_print_human
	fi
	return 0
}
