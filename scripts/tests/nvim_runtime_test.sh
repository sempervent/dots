#!/usr/bin/env bash
# scripts/tests/nvim_runtime_test.sh — Neovim floor, lockfile, and headless startup
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIR="${ROOT}"
export DIR ROOT
# shellcheck source=../../helpers/nvim.sh
source "${ROOT}/helpers/nvim.sh"

pass=0
fail=0
ok() {
	echo "OK: $1"
	pass=$((pass + 1))
}
bad() {
	echo "FAIL: $1" >&2
	fail=$((fail + 1))
}

if dots_nvim_version_ge "0.12.6" "0.12.0"; then ok "0.12.6 satisfies 0.12.0"; else bad "0.12.6 should satisfy"; fi
if dots_nvim_version_ge "0.12.0" "0.12.0"; then ok "floor version satisfies"; else bad "floor should satisfy"; fi
if dots_nvim_version_ge "0.9.5" "0.12.0"; then bad "0.9.5 must be rejected"; else ok "0.9.5 rejected"; fi
if dots_nvim_version_ge "0.11.9" "0.12.0"; then bad "0.11.9 must be rejected"; else ok "0.11.9 rejected"; fi

linux_x64="$(dots_nvim_asset_for nvim Linux x86_64 || true)"
linux_arm="$(dots_nvim_asset_for nvim Linux aarch64 || true)"
case "${linux_x64}" in
nvim-linux-x86_64.tar.gz*) ok "Ubuntu-class x86_64 uses the official Neovim asset" ;;
*) bad "unexpected x86_64 asset: ${linux_x64}" ;;
esac
case "${linux_arm}" in
nvim-linux-arm64.tar.gz*) ok "ARM64 Linux uses the official Neovim asset" ;;
*) bad "unexpected arm64 asset: ${linux_arm}" ;;
esac

# Quoted TOML keys are required: unquoted *.tar.gz names parse as nested tables.
for asset in nvim-macos-arm64.tar.gz nvim-macos-x86_64.tar.gz nvim-linux-x86_64.tar.gz nvim-linux-arm64.tar.gz; do
	pin="$(dots_nvim_expected_sha256 nvim "${asset}")"
	if [[ ${pin} =~ ^[0-9a-f]{64}$ ]]; then
		ok "pinned SHA-256 for ${asset}"
	else
		bad "missing pinned SHA-256 for ${asset}"
	fi
done
for asset in tree-sitter-macos-arm64.gz tree-sitter-macos-x64.gz tree-sitter-linux-x64.gz tree-sitter-linux-arm64.gz; do
	pin="$(dots_nvim_expected_sha256 treesitter "${asset}")"
	if [[ ${pin} =~ ^[0-9a-f]{64}$ ]]; then
		ok "pinned SHA-256 for ${asset}"
	else
		bad "missing pinned SHA-256 for ${asset}"
	fi
done

python3 - "${ROOT}/configs/nvim/runtime.toml" "${ROOT}/configs/nvim/lazy-lock.json" "${ROOT}/configs/nvim/lua/plugins/treesitter.lua" "${ROOT}/scripts/check.sh" <<'PY'
import json, re, sys, tomllib
from pathlib import Path
runtime = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert runtime["nvim"]["minimum"] == "0.12.0", runtime
assert tuple(int(p) for p in runtime["treesitter"]["cli_minimum"].split(".")) >= (0, 26, 1)
lock = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
required = {
    "lazy.nvim", "catppuccin", "gitsigns.nvim", "lualine.nvim", "telescope.nvim",
    "plenary.nvim", "nvim-web-devicons", "nvim-treesitter", "nvim-lspconfig",
    "vim-fugitive", "vim-surround", "vim-commentary",
}
missing = required - set(lock)
assert not missing, missing
for name, row in lock.items():
    commit = row.get("commit") or ""
    assert re.fullmatch(r"[0-9a-f]{40}", commit), name
ts = Path(sys.argv[3]).read_text(encoding="utf-8")
assert "TSUpdate" in ts or "install" in ts
assert "branch = \"main\"" in ts
assert "or true" not in ts
helper = Path(sys.argv[4]).resolve().parent.parent.joinpath("helpers/nvim.sh").read_text(encoding="utf-8")
assert "brew install tree-sitter-cli" in helper
assert "brew install tree-sitter " not in helper
check = Path(sys.argv[4]).read_text(encoding="utf-8")
assert "package.loaded['lazy'] ~= nil or true" not in check
print("policy-ok")
PY
ok "runtime policy, lockfile, and health assertion"

run_headless() {
	local nvim_cmd="$1" tmp log
	tmp="$(mktemp -d "${TMPDIR:-/tmp}/dots-nvim-test.XXXXXX")"
	mkdir -p "${tmp}/home/.config/nvim" "${tmp}/home/.local/share/nvim" "${tmp}/home/.local/state/nvim"
	cp "${ROOT}/configs/nvim/init.lua" "${tmp}/home/.config/nvim/init.lua"
	cp -R "${ROOT}/configs/nvim/lua" "${tmp}/home/.config/nvim/lua"
	cp "${ROOT}/configs/nvim/lazy-lock.json" "${tmp}/home/.config/nvim/lazy-lock.json"
	log="${tmp}/startup.log"
	if HOME="${tmp}/home" XDG_CONFIG_HOME="${tmp}/home/.config" XDG_DATA_HOME="${tmp}/home/.local/share" XDG_STATE_HOME="${tmp}/home/.local/state" \
		"${nvim_cmd}" --headless "+lua if vim.v.errmsg ~= '' then error(vim.v.errmsg) end" "+qa" >"${log}" 2>&1; then
		ok "headless startup with managed config"
	else
		bad "headless startup failed"
		tail -n 50 "${log}" >&2 || true
	fi
	rm -rf "${tmp}"
}

nvim_cmd=""
stage=""
if command -v nvim >/dev/null 2>&1; then
	ver="$(dots_nvim_installed_version nvim || true)"
	if [[ -n ${ver} ]] && dots_nvim_version_ge "${ver}" "$(dots_nvim_policy_field nvim minimum)"; then
		nvim_cmd="$(command -v nvim)"
	fi
fi
if [[ -z ${nvim_cmd} && ${GITHUB_ACTIONS:-} == true ]]; then
	stage="$(mktemp -d "${TMPDIR:-/tmp}/dots-nvim-stage.XXXXXX")"
	if dots_nvim_stage_release "${stage}"; then
		nvim_cmd="${stage}/bin/nvim"
		ok "CI staged official Neovim $(dots_nvim_policy_field nvim recommended)"
	else
		bad "CI could not stage the official Neovim release"
	fi
fi
if [[ -n ${nvim_cmd} ]]; then
	run_headless "${nvim_cmd}"
	if [[ -n ${stage:-} ]]; then
		rm -rf "${stage}"
	fi
else
	ok "skip headless startup (no Neovim >= floor; CI stages the official release)"
fi

echo ""
echo "Passed: ${pass}  Failed: ${fail}"
[[ ${fail} -eq 0 ]]
