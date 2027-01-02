# shellcheck shell=bash
# helpers/nvim.sh — deploy and diagnose the managed Neovim config.
#
# Requires: DIR, DRY_RUN, ensure_dir
# Plugin data, undo, and shada live outside ~/.config/nvim and are not removed.

dots_nvim_runtime_file() {
	printf '%s\n' "${DIR}/configs/nvim/runtime.toml"
}

dots_nvim_version_ge() {
	python3 - "$1" "$2" <<'PY'
import sys

def tup(raw):
    text = str(raw).strip().lstrip("v").split("-", 1)[0]
    parts = []
    for part in text.split(".")[:3]:
        num = ""
        for ch in part:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num or "0"))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)

sys.exit(0 if tup(sys.argv[1]) >= tup(sys.argv[2]) else 1)
PY
}

dots_nvim_parse_version() {
	python3 -c 'import re,sys; m=re.search(r"(\d+\.\d+\.\d+)", sys.argv[1]); print(m.group(1) if m else "")' "$1"
}

dots_nvim_policy_field() {
	local section="$1" key="$2"
	python3 - "${DIR}/configs/nvim/runtime.toml" "${section}" "${key}" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
section = data.get(sys.argv[2]) or {}
print(section.get(sys.argv[3], ""))
PY
}

dots_nvim_installed_version() {
	local bin="${1:-nvim}"
	local line
	command -v "${bin}" >/dev/null 2>&1 || return 1
	line="$("${bin}" --version 2>/dev/null | head -n 1 || true)"
	dots_nvim_parse_version "${line}"
}

dots_nvim_cli_version() {
	local line
	command -v tree-sitter >/dev/null 2>&1 || return 1
	line="$(tree-sitter --version 2>/dev/null | head -n 1 || true)"
	dots_nvim_parse_version "${line}"
}

dots_nvim_asset_for() {
	local kind="$1" os="$2" arch="$3"
	case "${kind}:${os}:${arch}" in
	nvim:Darwin:arm64) printf '%s\n' "nvim-macos-arm64.tar.gz|nvim-macos-arm64/bin/nvim" ;;
	nvim:Darwin:x86_64) printf '%s\n' "nvim-macos-x86_64.tar.gz|nvim-macos-x86_64/bin/nvim" ;;
	nvim:Linux:x86_64 | nvim:Linux:amd64) printf '%s\n' "nvim-linux-x86_64.tar.gz|nvim-linux-x86_64/bin/nvim" ;;
	nvim:Linux:aarch64 | nvim:Linux:arm64) printf '%s\n' "nvim-linux-arm64.tar.gz|nvim-linux-arm64/bin/nvim" ;;
	cli:Darwin:arm64) printf '%s\n' "tree-sitter-macos-arm64.gz" ;;
	cli:Darwin:x86_64) printf '%s\n' "tree-sitter-macos-x64.gz" ;;
	cli:Linux:x86_64 | cli:Linux:amd64) printf '%s\n' "tree-sitter-linux-x64.gz" ;;
	cli:Linux:aarch64 | cli:Linux:arm64) printf '%s\n' "tree-sitter-linux-arm64.gz" ;;
	*) return 1 ;;
	esac
}

dots_nvim_asset() {
	dots_nvim_asset_for "$1" "$(uname -s)" "$(uname -m)"
}

dots_nvim_sha256() {
	local file="$1"
	if command -v shasum >/dev/null 2>&1; then
		shasum -a 256 "${file}" | awk '{print $1}'
	elif command -v sha256sum >/dev/null 2>&1; then
		sha256sum "${file}" | awk '{print $1}'
	else
		echo "Error: shasum or sha256sum required" >&2
		return 1
	fi
}

dots_nvim_expected_sha256() {
	local section="$1" asset="$2"
	python3 - "${DIR}/configs/nvim/runtime.toml" "${section}" "${asset}" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
section = data.get(sys.argv[2]) or {}
print((section.get("sha256") or {}).get(sys.argv[3], ""))
PY
}

dots_nvim_download() {
	local url="$1" dest="$2"
	curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --retry 2 --max-time 120 -o "${dest}" "${url}"
}

dots_nvim_verify_download() {
	local section="$1" asset="$2" file="$3"
	local expected actual
	expected="$(dots_nvim_expected_sha256 "${section}" "${asset}")"
	[[ -n ${expected} ]] || {
		echo "Error: no pinned SHA-256 for ${asset}" >&2
		return 1
	}
	actual="$(dots_nvim_sha256 "${file}")" || return 1
	if [[ ${actual} != "${expected}" ]]; then
		echo "Error: SHA-256 mismatch for ${asset}" >&2
		return 1
	fi
}

# Unpack the pinned official Neovim release into dest. Used by CI when the
# distro package is missing or older than the config floor. Does not use sudo.
dots_nvim_stage_release() {
	local dest="$1" recommended spec asset url tmp extracted
	recommended="$(dots_nvim_policy_field nvim recommended)"
	spec="$(dots_nvim_asset nvim)" || return 1
	asset="${spec%%|*}"
	url="https://github.com/neovim/neovim/releases/download/v${recommended}/${asset}"
	tmp="$(mktemp -d "${TMPDIR:-/tmp}/dots-nvim-fetch.XXXXXX")"
	if ! dots_nvim_download "${url}" "${tmp}/nvim.tar.gz"; then
		rm -rf "${tmp}"
		return 1
	fi
	if ! dots_nvim_verify_download nvim "${asset}" "${tmp}/nvim.tar.gz"; then
		rm -rf "${tmp}"
		return 1
	fi
	if ! tar -xzf "${tmp}/nvim.tar.gz" -C "${tmp}"; then
		rm -rf "${tmp}"
		return 1
	fi
	extracted="${tmp}/${asset%.tar.gz}"
	mkdir -p "${dest}"
	cp -R "${extracted}/." "${dest}/"
	rm -rf "${tmp}"
	[[ -x ${dest}/bin/nvim ]]
}

# Install the pinned official Neovim release under ~/.local when the native
# binary is missing or older than the managed-config floor. Never uses sudo.
dots_nvim_ensure_binary() {
	local minimum recommended current spec asset url tmp root
	minimum="$(dots_nvim_policy_field nvim minimum)"
	recommended="$(dots_nvim_policy_field nvim recommended)"
	current="$(dots_nvim_installed_version nvim || true)"
	if [[ -n ${current} ]] && dots_nvim_version_ge "${current}" "${minimum}"; then
		return 0
	fi
	if [[ ${DRY_RUN:-0} -eq 1 ]]; then
		echo "[dry-run] install Neovim ${recommended} (found ${current:-missing}, need >= ${minimum})"
		return 0
	fi
	spec="$(dots_nvim_asset nvim)" || {
		echo "Error: no official Neovim asset for $(uname -s) $(uname -m)" >&2
		return 1
	}
	asset="${spec%%|*}"
	url="https://github.com/neovim/neovim/releases/download/v${recommended}/${asset}"
	tmp="$(mktemp -d "${TMPDIR:-/tmp}/dots-nvim.XXXXXX")"
	echo "Neovim ${current:-missing} is below ${minimum}. Installing official ${recommended}."
	if ! dots_nvim_download "${url}" "${tmp}/nvim.tar.gz"; then
		rm -rf "${tmp}"
		echo "Error: failed to download ${url}" >&2
		return 1
	fi
	if ! dots_nvim_verify_download nvim "${asset}" "${tmp}/nvim.tar.gz"; then
		rm -rf "${tmp}"
		return 1
	fi
	tar -xzf "${tmp}/nvim.tar.gz" -C "${tmp}" || {
		rm -rf "${tmp}"
		return 1
	}
	root="${HOME}/.local/share/dots/nvim/${recommended}"
	rm -rf "${root}"
	mkdir -p "${HOME}/.local/share/dots/nvim" "${HOME}/.local/bin"
	mv "${tmp}/${asset%.tar.gz}" "${root}"
	if [[ ! -x ${root}/bin/nvim ]]; then
		echo "Error: nvim binary missing from ${asset}" >&2
		rm -rf "${tmp}" "${root}"
		return 1
	fi
	ln -sfn "${root}/bin/nvim" "${HOME}/.local/bin/nvim"
	rm -rf "${tmp}"
	export PATH="${HOME}/.local/bin:${PATH}"
}

dots_nvim_ensure_cli() {
	local minimum recommended current asset url tmp
	minimum="$(dots_nvim_policy_field treesitter cli_minimum)"
	recommended="$(dots_nvim_policy_field treesitter cli_recommended)"
	current="$(dots_nvim_cli_version || true)"
	if [[ -n ${current} ]] && dots_nvim_version_ge "${current}" "${minimum}"; then
		return 0
	fi
	if command -v brew >/dev/null 2>&1; then
		if [[ ${DRY_RUN:-0} -eq 1 ]]; then
			echo "[dry-run] brew install tree-sitter-cli (>= ${minimum})"
			return 0
		fi
		# Homebrew's tree-sitter formula is the C library. The CLI is tree-sitter-cli.
		brew install tree-sitter-cli || true
		current="$(dots_nvim_cli_version || true)"
		if [[ -n ${current} ]] && dots_nvim_version_ge "${current}" "${minimum}"; then
			return 0
		fi
	fi
	if [[ ${DRY_RUN:-0} -eq 1 ]]; then
		echo "[dry-run] install tree-sitter CLI ${recommended}"
		return 0
	fi
	asset="$(dots_nvim_asset cli)" || {
		echo "Error: no official tree-sitter CLI asset for $(uname -s) $(uname -m)" >&2
		return 1
	}
	url="https://github.com/tree-sitter/tree-sitter/releases/download/v${recommended}/${asset}"
	tmp="$(mktemp -d "${TMPDIR:-/tmp}/dots-ts.XXXXXX")"
	echo "tree-sitter CLI ${current:-missing} is below ${minimum}. Installing official ${recommended}."
	if ! dots_nvim_download "${url}" "${tmp}/tree-sitter.gz"; then
		rm -rf "${tmp}"
		echo "Error: failed to download ${url}" >&2
		return 1
	fi
	if ! dots_nvim_verify_download treesitter "${asset}" "${tmp}/tree-sitter.gz"; then
		rm -rf "${tmp}"
		return 1
	fi
	mkdir -p "${HOME}/.local/bin"
	gzip -dc "${tmp}/tree-sitter.gz" >"${HOME}/.local/bin/tree-sitter" || {
		rm -rf "${tmp}"
		return 1
	}
	chmod 755 "${HOME}/.local/bin/tree-sitter"
	rm -rf "${tmp}"
	export PATH="${HOME}/.local/bin:${PATH}"
}

dots_nvim_row() {
	printf '%-22s %-10s %s\n' "$1" "$2" "$3"
}

dots_nvim_doctor() {
	local minimum recommended nvim_ver cli_min cli_ver lock dest log rc=0
	minimum="$(dots_nvim_policy_field nvim minimum)"
	recommended="$(dots_nvim_policy_field nvim recommended)"
	cli_min="$(dots_nvim_policy_field treesitter cli_minimum)"
	nvim_ver="$(dots_nvim_installed_version nvim || true)"
	cli_ver="$(dots_nvim_cli_version || true)"
	lock="${DIR}/configs/nvim/lazy-lock.json"
	dest="${HOME}/.config/nvim"
	echo "DOTS Neovim"
	if [[ -n ${nvim_ver} ]] && dots_nvim_version_ge "${nvim_ver}" "${minimum}"; then
		dots_nvim_row "Neovim" "${nvim_ver}" "OK"
		dots_nvim_row "minimum" "${minimum}" "OK"
	else
		dots_nvim_row "Neovim" "${nvim_ver:-missing}" "UNSATISFIED"
		dots_nvim_row "minimum" "${minimum}" "FAIL"
		echo "Native package presence is not enough. Recommended release: ${recommended}." >&2
		rc=1
	fi
	if [[ -f ${dest}/init.lua ]]; then
		dots_nvim_row "config deployed" "yes" "OK"
	else
		dots_nvim_row "config deployed" "no" "FAIL"
		rc=1
	fi
	if [[ -f ${lock} ]]; then
		dots_nvim_row "lazy-lock.json" "repo" "OK"
	else
		dots_nvim_row "lazy-lock.json" "missing" "FAIL"
		rc=1
	fi
	if [[ -f ${dest}/lazy-lock.json ]]; then
		if cmp -s "${lock}" "${dest}/lazy-lock.json"; then
			dots_nvim_row "plugin lock" "match" "OK"
		else
			dots_nvim_row "plugin lock" "drift" "WARN"
		fi
	else
		dots_nvim_row "plugin lock" "undeployed" "WARN"
	fi
	if [[ -n ${cli_ver} ]] && dots_nvim_version_ge "${cli_ver}" "${cli_min}"; then
		dots_nvim_row "tree-sitter" "${cli_ver}" "OK"
	else
		dots_nvim_row "tree-sitter" "${cli_ver:-missing}" "FAIL"
		echo "tree-sitter CLI >= ${cli_min} is required (package or official release, not npm)." >&2
		rc=1
	fi
	if command -v cc >/dev/null 2>&1 || command -v gcc >/dev/null 2>&1 || command -v clang >/dev/null 2>&1; then
		dots_nvim_row "compiler" "present" "OK"
	else
		dots_nvim_row "compiler" "missing" "WARN"
	fi
	if [[ ${rc} -eq 0 ]] && command -v nvim >/dev/null 2>&1; then
		log="${HOME}/.local/state/dots/nvim-startup.log"
		mkdir -p "${HOME}/.local/state/dots"
		if nvim --headless "+lua if vim.v.errmsg ~= '' then error(vim.v.errmsg) end" "+qa" >"${log}" 2>&1; then
			dots_nvim_row "headless startup" "ok" "OK"
			dots_nvim_row "Lua errors" "0" "OK"
		else
			dots_nvim_row "headless startup" "fail" "FAIL"
			echo "Neovim startup failed. Log: ${log}" >&2
			tail -n 40 "${log}" >&2 || true
			rc=1
		fi
	fi
	return "${rc}"
}

dots_nvim_status() {
	dots_nvim_doctor
}

dots_deploy_nvim() {
	echo "=== Neovim ==="
	local src="${DIR}/configs/nvim"
	local dest="${HOME}/.config/nvim"
	local log

	if [[ ! -f ${src}/init.lua ]]; then
		echo "Skip: missing ${src}/init.lua"
		return 0
	fi

	if [[ ${DRY_RUN:-0} -eq 1 ]]; then
		echo "[dry-run] deploy Neovim config ${src} → ${dest}"
		echo "[dry-run] ensure Neovim >= $(dots_nvim_policy_field nvim minimum)"
		echo "[dry-run] ensure tree-sitter CLI >= $(dots_nvim_policy_field treesitter cli_minimum)"
		return 0
	fi

	ensure_dir "${HOME}/.config"

	if [[ -e ${dest} && ! -L ${dest} ]]; then
		if [[ -f ${dest}/init.lua ]] && cmp -s "${src}/init.lua" "${dest}/init.lua" 2>/dev/null; then
			:
		else
			echo "Replace ${dest}"
			if [[ -z ${DOTS_LAST_BACKUP_ID:-} ]]; then
				if declare -F dots_backup_create >/dev/null 2>&1; then
					dots_backup_create --name pre-nvim --reason pre-nvim "${dest}" >/dev/null || {
						echo "Error: Neovim replace requires a successful backup" >&2
						return 1
					}
				else
					echo "Error: Neovim replace requires DOTS_LAST_BACKUP_ID or backup helper" >&2
					return 1
				fi
			fi
			rm -rf "${dest}"
		fi
	elif [[ -L ${dest} ]]; then
		echo "Replace symlink ${dest}"
		rm -f "${dest}"
	fi

	mkdir -p "${dest}/lua/config" "${dest}/lua/plugins"
	cp "${src}/init.lua" "${dest}/init.lua"
	cp -R "${src}/lua/config/." "${dest}/lua/config/"
	cp -R "${src}/lua/plugins/." "${dest}/lua/plugins/"
	if [[ -f ${src}/lazy-lock.json ]]; then
		cp "${src}/lazy-lock.json" "${dest}/lazy-lock.json"
	fi

	if [[ -f ${dest}/init.vim ]]; then
		rm -f "${dest}/init.vim"
		echo "Removed legacy init.vim (Neovim is managed editor)"
	fi

	echo "OK: Neovim config deployed → ${dest}"
	dots_nvim_ensure_binary || return 1
	dots_nvim_ensure_cli || return 1

	if ! command -v nvim >/dev/null 2>&1; then
		echo "Error: nvim is still not on PATH after install" >&2
		return 1
	fi

	log="${HOME}/.local/state/dots/nvim-lazy-sync.log"
	mkdir -p "${HOME}/.local/state/dots"
	if ! nvim --headless "+Lazy! sync" "+qa" >"${log}" 2>&1; then
		echo "Error: Neovim plugin sync failed. See ${log}" >&2
		tail -n 40 "${log}" >&2 || true
		return 1
	fi
	if ! nvim --headless "+lua if vim.v.errmsg ~= '' then error(vim.v.errmsg) end" "+qa" >"${log}" 2>&1; then
		echo "Error: Neovim configuration is unusable. See ${log}" >&2
		tail -n 40 "${log}" >&2 || true
		return 1
	fi
}

dots_cmd_nvim() {
	local sub="${1:-doctor}"
	shift || true
	case "${sub}" in
	status) dots_nvim_status ;;
	doctor) dots_nvim_doctor ;;
	-h | --help)
		echo "Usage: ./dots nvim [status|doctor]"
		;;
	*)
		echo "Unknown nvim command: ${sub}" >&2
		echo "Usage: ./dots nvim [status|doctor]" >&2
		return 1
		;;
	esac
}
