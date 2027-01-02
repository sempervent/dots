# shellcheck shell=sh
# Drop stale Conda/Mamba variables left behind after those tools were retired.
# Pixi environments are preserved: Pixi may export CONDA_PREFIX for compatibility.

_dots_pixi_active() {
	[ -n "${PIXI_PROJECT_ROOT:-}" ] && return 0
	[ -n "${PIXI_ENVIRONMENT_NAME:-}" ] && return 0
	[ -n "${PIXI_IN_SHELL:-}" ] && return 0
	case "${CONDA_PREFIX:-}" in
	*"/.pixi/"* | */.pixi) return 0 ;;
	esac
	return 1
}

_dots_retired_prefix() {
	case "$1" in
	"${HOME}/micromamba" | "${HOME}/micromamba/"* | "${HOME}/.micromamba" | "${HOME}/.micromamba/"*) return 0 ;;
	"${HOME}/miniconda3" | "${HOME}/miniconda3/"* | "${HOME}/anaconda3" | "${HOME}/anaconda3/"*) return 0 ;;
	"${HOME}/mambaforge" | "${HOME}/mambaforge/"* | "${HOME}/miniforge3" | "${HOME}/miniforge3/"*) return 0 ;;
	esac
	return 1
}

_dots_conda_manager_present() {
	command -v conda >/dev/null 2>&1 && return 0
	command -v mamba >/dev/null 2>&1 && return 0
	command -v micromamba >/dev/null 2>&1 && return 0
	return 1
}

_dots_unset_conda_mamba() {
	unset CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_PROMPT_MODIFIER CONDA_SHLVL
	unset CONDA_EXE CONDA_PYTHON_EXE CONDA_PREFIX_1
	unset MAMBA_ROOT_PREFIX MAMBA_EXE MAMBA_SKIP_ACTIVATE
	unset _CE_CONDA _CE_M
}

if ! _dots_pixi_active; then
	_dots_conda_stale=0
	if [ -n "${CONDA_PREFIX:-}" ] && _dots_retired_prefix "${CONDA_PREFIX}"; then
		_dots_conda_stale=1
	fi
	if [ -n "${MAMBA_ROOT_PREFIX:-}" ] && _dots_retired_prefix "${MAMBA_ROOT_PREFIX}"; then
		_dots_conda_stale=1
	fi
	if [ "${_dots_conda_stale}" -eq 0 ] && [ -n "${CONDA_PREFIX:-}" ] && [ ! -d "${CONDA_PREFIX}" ]; then
		_dots_conda_stale=1
	fi
	if [ "${_dots_conda_stale}" -eq 0 ] && ! _dots_conda_manager_present; then
		if [ -n "${CONDA_PREFIX:-}" ] || [ -n "${CONDA_DEFAULT_ENV:-}" ] || [ -n "${CONDA_EXE:-}" ] ||
			[ -n "${MAMBA_ROOT_PREFIX:-}" ] || [ -n "${MAMBA_EXE:-}" ]; then
			if [ -z "${CONDA_PREFIX:-}" ] || [ ! -d "${CONDA_PREFIX}" ] || _dots_retired_prefix "${CONDA_PREFIX}"; then
				_dots_conda_stale=1
			fi
		fi
	fi
	if [ "${_dots_conda_stale}" -eq 1 ]; then
		_dots_unset_conda_mamba
	fi
	unset _dots_conda_stale
fi
unset -f _dots_pixi_active _dots_retired_prefix _dots_conda_manager_present _dots_unset_conda_mamba 2>/dev/null || true
