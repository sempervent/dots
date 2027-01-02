# shellcheck shell=bash
# shell/fnm.sh — shared fnm init for Bash and Zsh (DOTS Node policy)
# Do NOT source NVM. Existing ~/.nvm data is left untouched.
#
# Usage: sourced after paths.sh; DOTS_SHELL=bash|zsh

_dots_fnm_init() {
	if ! command -v fnm >/dev/null 2>&1; then
		# Add a Homebrew bin only when it is missing. Prepending an already
		# present prefix would hide the DOTS uv CPython 3.14 shims.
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
}

_dots_fnm_init
