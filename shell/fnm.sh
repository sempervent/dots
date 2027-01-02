# shellcheck shell=bash
# shell/fnm.sh — shared fnm init for Bash and Zsh (DOTS Node policy)
# Do NOT source NVM. Existing ~/.nvm data is left untouched.
#
# Usage: sourced after paths.sh; DOTS_SHELL=bash|zsh
# Repeated sourcing reuses the current multishell instead of spawning another.
# Current fnm sits after activated venvs, DOTS Python shims, and ~/.local/bin.

_dots_fnm_rebuild_path() {
	_dots_fnm_bin="$1"
	_dots_fnm_new=""
	_dots_fnm_seen=":"
	_dots_fnm_add() {
		[ -z "$1" ] && return 0
		case "${_dots_fnm_seen}" in
		*:"$1":*) return 0 ;;
		esac
		_dots_fnm_seen="${_dots_fnm_seen}$1:"
		if [ -z "${_dots_fnm_new}" ]; then
			_dots_fnm_new="$1"
		else
			_dots_fnm_new="${_dots_fnm_new}:$1"
		fi
	}

	if [ -n "${VIRTUAL_ENV:-}" ] && [ -d "${VIRTUAL_ENV}/bin" ]; then
		_dots_fnm_add "${VIRTUAL_ENV}/bin"
	fi
	if [ -x "${HOME}/.local/share/dots/python/bin/python3" ]; then
		_dots_fnm_add "${HOME}/.local/share/dots/python/bin"
	fi
	_dots_fnm_add "${HOME}/.local/bin"
	_dots_fnm_add "${_dots_fnm_bin}"

	_dots_fnm_remain="${PATH}:"
	while [ -n "${_dots_fnm_remain}" ]; do
		_dots_fnm_p="${_dots_fnm_remain%%:*}"
		_dots_fnm_remain="${_dots_fnm_remain#*:}"
		[ -z "${_dots_fnm_p}" ] && continue
		[ "${_dots_fnm_p}" = "${_dots_fnm_bin}" ] && continue
		case "${_dots_fnm_p}" in
		"${HOME}/.local/state/fnm_multishells/"*) continue ;;
		esac
		_dots_fnm_add "${_dots_fnm_p}"
	done
	unset _dots_fnm_remain
	PATH="${_dots_fnm_new}"
	export PATH
	unset _dots_fnm_bin _dots_fnm_new _dots_fnm_seen _dots_fnm_p _dots_fnm_oldifs
	unset -f _dots_fnm_add 2>/dev/null || true
}

_dots_fnm_prepend_current() {
	if [ -n "${FNM_MULTISHELL_PATH:-}" ] && [ -d "${FNM_MULTISHELL_PATH}/bin" ]; then
		_dots_fnm_rebuild_path "${FNM_MULTISHELL_PATH}/bin"
	fi
}

_dots_fnm_init() {
	if [ -n "${_DOTS_FNM_READY:-}" ] && [ -n "${FNM_MULTISHELL_PATH:-}" ]; then
		_dots_fnm_prepend_current
		return 0
	fi
	if ! command -v fnm >/dev/null 2>&1; then
		# Add a Homebrew bin only when it is missing. Prepending an already
		# present prefix would hide user-managed tools and DOTS Python shims.
		if [ -x /opt/homebrew/bin/fnm ]; then
			case ":${PATH}:" in
			*:"/opt/homebrew/bin":*) ;;
			*)
				# shellcheck disable=SC2098,SC2097
				PATH="/opt/homebrew/bin:${PATH}"
				;;
			esac
		elif [ -x /usr/local/bin/fnm ]; then
			case ":${PATH}:" in
			*:"/usr/local/bin":*) ;;
			*)
				# shellcheck disable=SC2098,SC2097
				PATH="/usr/local/bin:${PATH}"
				;;
			esac
		else
			return 0
		fi
	fi
	case "${DOTS_SHELL:-bash}" in
	zsh)
		eval "$(fnm env --use-on-cd --shell zsh)"
		;;
	*)
		eval "$(fnm env --use-on-cd --shell bash)"
		;;
	esac
	_DOTS_FNM_READY=1
	_dots_fnm_prepend_current
}

_dots_fnm_init
