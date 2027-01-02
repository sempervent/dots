# shellcheck shell=sh
# Shared PATH bootstrap (Bash + Zsh compatible)
# Prefer $HOME over hardcoded user paths.
#
# Order (intentional):
#   0. active VIRTUAL_ENV/bin, when a project environment is already active
#   1. ~/.local/share/dots/python/bin — uv CPython 3.14 interactive shims
#   2. Homebrew bin/sbin — canonical hermes-agent, formulae, casks
#   3. ~/.local/bin      — DOTS launchers (img, notify, *-mcp, agent-stats, …)
#   4. remaining PATH entries (deduped)
#   5. ~/scripts
#   6. fnm (zsh/fnm.zsh) prepends active Node after this file
#
# Do NOT put ~/.local/bin ahead of Homebrew: Hermes git-install used to
# symlink node/npm/hermes there and shadowed managed tools.
# Project environments stay ahead of the DOTS Python shims so `python` inside
# an activated venv or direnv layout continues to resolve to that project.

# Homebrew: Apple Silicon / Intel macOS / Linuxbrew
_dots_brew_prefix=""
if command -v brew >/dev/null 2>&1; then
  _dots_brew_prefix="$(brew --prefix 2>/dev/null || true)"
elif [ -x /opt/homebrew/bin/brew ]; then
  _dots_brew_prefix="/opt/homebrew"
elif [ -x /usr/local/bin/brew ]; then
  _dots_brew_prefix="/usr/local"
elif [ -x /home/linuxbrew/.linuxbrew/bin/brew ]; then
  _dots_brew_prefix="/home/linuxbrew/.linuxbrew"
fi

if [ -n "${_dots_brew_prefix}" ] && [ -x "${_dots_brew_prefix}/bin/brew" ]; then
  # shellcheck disable=SC1090
  eval "$("${_dots_brew_prefix}/bin/brew" shellenv)"
fi

_dots_py_shim="${HOME}/.local/share/dots/python/bin"
_dots_venv_bin=""
if [ -n "${VIRTUAL_ENV:-}" ] && [ -d "${VIRTUAL_ENV}/bin" ]; then
  _dots_venv_bin="${VIRTUAL_ENV}/bin"
fi

# Rebuild ordered PATH. Zsh and Bash need different split/join (no SH_WORD_SPLIT in zsh).
if [ -n "${ZSH_VERSION:-}" ]; then
  # shellcheck disable=SC2296,SC2206
  typeset -gU path
  _dots_rest=()
  for _dots_p in "${path[@]}"; do
    [ -z "${_dots_p}" ] && continue
    [ "${_dots_p}" = "${HOME}/.local/bin" ] && continue
    [ "${_dots_p}" = "${_dots_py_shim}" ] && continue
    [ -n "${_dots_venv_bin}" ] && [ "${_dots_p}" = "${_dots_venv_bin}" ] && continue
    if [ -n "${_dots_brew_prefix}" ]; then
      [ "${_dots_p}" = "${_dots_brew_prefix}/bin" ] && continue
      [ "${_dots_p}" = "${_dots_brew_prefix}/sbin" ] && continue
    fi
    _dots_rest+=("${_dots_p}")
  done
  _dots_head=()
  [ -n "${_dots_venv_bin}" ] && _dots_head+=("${_dots_venv_bin}")
  [ -x "${_dots_py_shim}/python3" ] && _dots_head+=("${_dots_py_shim}")
  if [ -n "${_dots_brew_prefix}" ]; then
    path=("${_dots_head[@]}" "${_dots_brew_prefix}/bin" "${_dots_brew_prefix}/sbin" "${HOME}/.local/bin" "${_dots_rest[@]}")
  else
    path=("${_dots_head[@]}" "${HOME}/.local/bin" "${_dots_rest[@]}")
  fi
  unset _dots_rest _dots_p _dots_head
  # PATH stays synced with path via typeset -U path PATH (options.zsh) or export:
  export PATH
else
  # Bash / POSIX: strip then prepend
  _dots_path_remove() {
    _dots_remove="$1"
    _dots_new=""
    _dots_oldifs=$IFS
    IFS=:
    # shellcheck disable=SC2086
    for _dots_p in $PATH; do
      [ -z "${_dots_p}" ] && continue
      [ "${_dots_p}" = "${_dots_remove}" ] && continue
      if [ -z "${_dots_new}" ]; then
        _dots_new="${_dots_p}"
      else
        _dots_new="${_dots_new}:${_dots_p}"
      fi
    done
    IFS=${_dots_oldifs}
    PATH="${_dots_new}"
    unset _dots_remove _dots_new _dots_oldifs _dots_p
  }
  _dots_path_remove "${HOME}/.local/bin"
  _dots_path_remove "${_dots_py_shim}"
  [ -n "${_dots_venv_bin}" ] && _dots_path_remove "${_dots_venv_bin}"
  if [ -n "${_dots_brew_prefix}" ]; then
    _dots_path_remove "${_dots_brew_prefix}/bin"
    _dots_path_remove "${_dots_brew_prefix}/sbin"
    PATH="${_dots_brew_prefix}/bin:${_dots_brew_prefix}/sbin:${HOME}/.local/bin${PATH:+:${PATH}}"
  else
    PATH="${HOME}/.local/bin${PATH:+:${PATH}}"
  fi
  if [ -x "${_dots_py_shim}/python3" ]; then
    PATH="${_dots_py_shim}:${PATH}"
  fi
  if [ -n "${_dots_venv_bin}" ]; then
    PATH="${_dots_venv_bin}:${PATH}"
  fi
  unset -f _dots_path_remove 2>/dev/null || true
  export PATH
fi
unset _dots_brew_prefix _dots_py_shim _dots_venv_bin

# Append ~/scripts and JAVA_HOME/bin if missing (both shells)
case ":${PATH}:" in
  *":${HOME}/scripts:"*) ;;
  *) PATH="${PATH}:${HOME}/scripts" ;;
esac

if [ -n "${JAVA_HOME:-}" ]; then
  case ":${PATH}:" in
    *":${JAVA_HOME}/bin:"*) ;;
    *) PATH="${PATH}:${JAVA_HOME}/bin" ;;
  esac
fi

export PATH

# User man pages (dots(1), dots-help(1), …) without clobbering system MANPATH.
# Only prepend when the DOTS man root exists; leave MANPATH unset otherwise so
# man(1) keeps its compiled-in defaults.
_dots_man_root="${HOME}/.local/share/man"
if [ -d "${_dots_man_root}/man1" ]; then
  case ":${MANPATH:-}:" in
    *":${_dots_man_root}:"*) ;;
    *)
      if [ -n "${MANPATH:-}" ]; then
        MANPATH="${_dots_man_root}:${MANPATH}"
      else
        # Trailing colon asks man to append system defaults after this prefix.
        MANPATH="${_dots_man_root}:"
      fi
      export MANPATH
      ;;
  esac
fi
unset _dots_man_root
