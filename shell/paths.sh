# shellcheck shell=sh
# Shared PATH bootstrap (Bash + Zsh compatible)
# Prefer $HOME over hardcoded user paths.
#
# Order (intentional):
#   0. active VIRTUAL_ENV/bin, when a project environment is already active
#   1. ~/.local/share/dots/python/bin — uv CPython 3.14 interactive shims
#   2. ~/.local/bin — user-managed executables, including uv-installed tools
#   3. Homebrew bin/sbin — canonical formulae and casks
#   4. remaining PATH entries (expanded, sanitized, deduped)
#   5. ~/scripts
#   6. fnm prepends the current Node environment after this file
#
# Do not re-prepend ~/.local/bin on prompt or directory change.
# Project environments stay ahead of user tools and DOTS Python shims.
# Repeated sourcing rebuilds PATH; it does not append another copy.

_dots_path_expand() {
  case "$1" in
    "~") printf '%s\n' "${HOME}" ;;
    "~/"*) printf '%s\n' "${HOME}/${1#"~/"}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

_dots_path_skip() {
  _dots_skip_p="$1"
  [ -z "${_dots_skip_p}" ] && return 0
  [ "${_dots_skip_p}" = "${HOME}/.local/bin" ] && return 0
  [ "${_dots_skip_p}" = "${HOME}/.local/share/dots/python/bin" ] && return 0
  [ -n "${VIRTUAL_ENV:-}" ] && [ "${_dots_skip_p}" = "${VIRTUAL_ENV}/bin" ] && return 0
  if [ -n "${_dots_brew_prefix:-}" ]; then
    [ "${_dots_skip_p}" = "${_dots_brew_prefix}/bin" ] && return 0
    [ "${_dots_skip_p}" = "${_dots_brew_prefix}/sbin" ] && return 0
  fi
  case "${_dots_skip_p}" in
    "${HOME}/.local/state/fnm_multishells/"*)
      if [ -n "${FNM_MULTISHELL_PATH:-}" ] && [ "${_dots_skip_p}" = "${FNM_MULTISHELL_PATH}/bin" ]; then
        return 1
      fi
      return 0
      ;;
    "${HOME}/micromamba/bin"|"${HOME}/micromamba/condabin"|"${HOME}/.micromamba/bin")
      return 0
      ;;
    "${HOME}/miniconda3/bin"|"${HOME}/miniconda3/condabin"|"${HOME}/mambaforge/bin"|"${HOME}/anaconda3/bin")
      return 0
      ;;
    "${HOME}/.pyenv/shims"|"${HOME}/.pyenv/bin")
      return 0
      ;;
    /Library/TeX/texbin)
      [ -d /Library/TeX/texbin ] || return 0
      ;;
  esac
  return 1
}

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

if [ -z "${_DOTS_BREW_SHELLED:-}" ] && [ -n "${_dots_brew_prefix}" ] && [ -x "${_dots_brew_prefix}/bin/brew" ]; then
  # shellcheck disable=SC1090
  eval "$("${_dots_brew_prefix}/bin/brew" shellenv)"
  _DOTS_BREW_SHELLED=1
fi

_dots_py_shim="${HOME}/.local/share/dots/python/bin"
_dots_venv_bin=""
if [ -n "${VIRTUAL_ENV:-}" ] && [ -d "${VIRTUAL_ENV}/bin" ]; then
  _dots_venv_bin="${VIRTUAL_ENV}/bin"
fi

_dots_rest=""
_dots_seen=":"
_dots_append_rest() {
  _dots_cand="$(_dots_path_expand "$1")"
  [ -z "${_dots_cand}" ] && return 0
  _dots_path_skip "${_dots_cand}" && return 0
  case "${_dots_seen}" in
    *:"${_dots_cand}":*) return 0 ;;
  esac
  _dots_seen="${_dots_seen}${_dots_cand}:"
  if [ -z "${_dots_rest}" ]; then
    _dots_rest="${_dots_cand}"
  else
    _dots_rest="${_dots_rest}:${_dots_cand}"
  fi
}

# Split PATH without relying on unquoted word-splitting (Zsh keeps PATH intact).
_dots_remain="${PATH}:"
while [ -n "${_dots_remain}" ]; do
  _dots_p="${_dots_remain%%:*}"
  _dots_remain="${_dots_remain#*:}"
  _dots_append_rest "${_dots_p}"
done
unset _dots_remain

_dots_head=""
_dots_add_head() {
  [ -z "$1" ] && return 0
  if [ -z "${_dots_head}" ]; then
    _dots_head="$1"
  else
    _dots_head="${_dots_head}:$1"
  fi
}
[ -n "${_dots_venv_bin}" ] && _dots_add_head "${_dots_venv_bin}"
[ -x "${_dots_py_shim}/python3" ] && _dots_add_head "${_dots_py_shim}"
_dots_add_head "${HOME}/.local/bin"
if [ -n "${_dots_brew_prefix}" ]; then
  _dots_add_head "${_dots_brew_prefix}/bin"
  _dots_add_head "${_dots_brew_prefix}/sbin"
fi

if [ -n "${_dots_head}" ] && [ -n "${_dots_rest}" ]; then
  PATH="${_dots_head}:${_dots_rest}"
elif [ -n "${_dots_head}" ]; then
  PATH="${_dots_head}"
else
  PATH="${_dots_rest}"
fi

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
unset _dots_brew_prefix _dots_py_shim _dots_venv_bin _dots_rest _dots_seen
unset _dots_p _dots_cand _dots_head _dots_oldifs _dots_skip_p
unset -f _dots_path_expand _dots_path_skip _dots_append_rest _dots_add_head 2>/dev/null || true

# User man pages (dots(1), dots-help(1), …) without clobbering system MANPATH.
_dots_man_root="${HOME}/.local/share/man"
if [ -d "${_dots_man_root}/man1" ]; then
  case ":${MANPATH:-}:" in
    *":${_dots_man_root}:"*) ;;
    *)
      if [ -n "${MANPATH:-}" ]; then
        MANPATH="${_dots_man_root}:${MANPATH}"
      else
        MANPATH="${_dots_man_root}:"
      fi
      export MANPATH
      ;;
  esac
fi
unset _dots_man_root
