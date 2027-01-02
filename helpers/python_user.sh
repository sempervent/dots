# shellcheck shell=bash
# helpers/python_user.sh — uv-managed interactive Python 3.14
#
# DOTS internals still accept any tomllib-capable interpreter (≥3.11).
# Interactive user-space python/python3 resolve to uv CPython 3.14.
# Apple /usr/bin/python3 and Homebrew python@* formulae stay untouched.
# Do not set UV_PYTHON globally; project interpreters stay authoritative.
#
# Requires: DRY_RUN (optional), HOME

dots_user_python_version() {
	printf '%s\n' "3.14"
}

dots_user_python_shim_dir() {
	printf '%s\n' "${HOME}/.local/share/dots/python/bin"
}

dots_uv_supports_default() {
	command -v uv >/dev/null 2>&1 || return 1
	uv python install --help 2>/dev/null | grep -q -- '--default'
}

dots_user_python_bin() {
	local ver shim
	ver="$(dots_user_python_version)"
	shim="$(dots_user_python_shim_dir)/python${ver}"
	if [[ -x ${shim} ]]; then
		printf '%s\n' "${shim}"
		return 0
	fi
	if [[ -x ${HOME}/.local/bin/python${ver} ]]; then
		printf '%s\n' "${HOME}/.local/bin/python${ver}"
		return 0
	fi
	if command -v uv >/dev/null 2>&1; then
		uv python find "${ver}" 2>/dev/null && return 0
	fi
	return 1
}

dots_setup_user_python() {
	local ver shim_dir py
	ver="$(dots_user_python_version)"
	shim_dir="$(dots_user_python_shim_dir)"

	echo "=== User Python ${ver} (uv) ==="

	if [[ ${DRY_RUN:-0} -eq 1 ]]; then
		if dots_uv_supports_default; then
			echo "[dry-run] uv python install ${ver} --default"
		else
			echo "[dry-run] uv python install ${ver}"
		fi
		echo "[dry-run] link ${shim_dir}/python, python3, python${ver} → uv CPython ${ver}"
		echo "[dry-run] leave Apple /usr/bin/python3 and Homebrew python@* formulae in place"
		echo "[dry-run] do not set UV_PYTHON"
		return 0
	fi

	if ! command -v uv >/dev/null 2>&1; then
		echo "Warn: uv missing — skip user Python ${ver} shims (modern group provides uv)" >&2
		return 0
	fi

	if dots_uv_supports_default; then
		echo "uv python install ${ver} --default"
		uv python install "${ver}" --default || {
			echo "Warn: uv python install ${ver} --default failed" >&2
			return 0
		}
	elif ! uv python find "${ver}" >/dev/null 2>&1; then
		echo "uv python install ${ver}"
		uv python install "${ver}" || {
			echo "Warn: uv python install ${ver} failed" >&2
			return 0
		}
	else
		echo "OK: uv CPython ${ver} already installed"
	fi

	py="$(uv python find "${ver}")" || {
		echo "Warn: uv python find ${ver} failed" >&2
		return 0
	}

	mkdir -p "${shim_dir}"
	ln -sfn "${py}" "${shim_dir}/python${ver}"
	ln -sfn "${py}" "${shim_dir}/python3"
	ln -sfn "${py}" "${shim_dir}/python"
	echo "OK: interactive Python ${ver} → ${py}"
	echo "OK: shims → ${shim_dir}"
}
