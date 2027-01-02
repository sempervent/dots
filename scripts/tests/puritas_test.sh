#!/usr/bin/env bash
# scripts/tests/puritas_test.sh — PURITAS workstation architecture contracts
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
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

echo "=== PURITAS manifests ==="

retired='conda|mamba|micromamba|miniconda|anaconda|pyenv|pipenv|mactex|basictex|microsoft-edge|cask "cursor"|cask "visual-studio-code"'
if rg -n -i -e '^(brew|cask) "(conda|micromamba|miniconda|anaconda|pyenv|pipenv|mactex|mactex-no-gui|basictex|microsoft-edge)"' \
	"${ROOT}/brew" "${ROOT}/configs" >/dev/null 2>&1; then
	bad "retired tools still listed in brew/ or configs/"
	rg -n -i -e '^(brew|cask) "(conda|micromamba|miniconda|anaconda|pyenv|pipenv|mactex|mactex-no-gui|basictex|microsoft-edge)"' \
		"${ROOT}/brew" "${ROOT}/configs" >&2 || true
else
	ok "retired Python/TeX/Edge ecosystems absent from brew and configs"
fi

if rg -n 'cask "cursor"' "${ROOT}/brew" >/dev/null 2>&1; then
	bad "Cursor Desktop cask present in brew manifests"
else
	ok "Cursor Desktop cask absent"
fi
if grep -q 'cask "cursor-cli"' "${ROOT}/brew/Brewfile.cursor"; then
	ok "Cursor CLI cask retained"
else
	bad "cursor-cli missing from brew/Brewfile.cursor"
fi
if grep -q 'brew "texlive"' "${ROOT}/brew/Brewfile.tex"; then
	ok "Homebrew texlive remains canonical"
else
	bad "texlive missing from brew/Brewfile.tex"
fi
if grep -q 'open_apps = \["iTerm", "Draw Things"\]' "${ROOT}/configs/bootstrap/profiles/home.toml"; then
	ok "home profile does not auto-open Cursor Desktop"
else
	bad "home open_apps still includes Cursor Desktop or drifted"
fi
if python3 - "${ROOT}/configs/components.toml" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.loads(Path(sys.argv[1]).read_text())
pixi = next((c for c in data.get("components") or [] if c.get("id") == "pixi"), None)
sys.exit(0 if pixi and pixi.get("omit_from_all") is True else 1)
PY
then
	ok "pixi is an optional component"
else
	bad "pixi component missing or not optional"
fi
if grep -q 'brew "uv"' "${ROOT}/brew/groups/modern.Brewfile"; then
	ok "uv remains in the modern Brewfile"
else
	bad "uv missing from modern Brewfile"
fi

echo "=== PATH and Python shims ==="
TMP="$(mktemp -d)"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT
mkdir -p "${TMP}/home/.local/share/dots/python/bin" "${TMP}/venv/bin" "${TMP}/brew/bin" "${TMP}/brew/sbin"
cat >"${TMP}/home/.local/share/dots/python/bin/python3" <<'EOF'
#!/bin/sh
echo 3.14.0-dots
EOF
cat >"${TMP}/venv/bin/python3" <<'EOF'
#!/bin/sh
echo 3.14.0-venv
EOF
cat >"${TMP}/brew/bin/python3" <<'EOF'
#!/bin/sh
echo 3.15.0-brew
EOF
chmod +x "${TMP}/home/.local/share/dots/python/bin/python3" \
	"${TMP}/venv/bin/python3" "${TMP}/brew/bin/python3"
ln -sfn python3 "${TMP}/home/.local/share/dots/python/bin/python"

# Fake brew so paths.sh does not pick up the host Homebrew prefix.
cat >"${TMP}/brew/bin/brew" <<EOF
#!/bin/sh
if [ "\$1" = --prefix ]; then
  echo "${TMP}/brew"
  exit 0
fi
if [ "\$1" = shellenv ]; then
  echo "export PATH=\"${TMP}/brew/bin:${TMP}/brew/sbin:\${PATH}\""
  exit 0
fi
exit 0
EOF
chmod +x "${TMP}/brew/bin/brew"
# Stub fnm so fnm.sh does not prepend the host Homebrew prefix.
cat >"${TMP}/brew/bin/fnm" <<'EOF'
#!/bin/sh
exit 0
EOF
chmod +x "${TMP}/brew/bin/fnm"

path_out="$(
	HOME="${TMP}/home" PATH="${TMP}/brew/bin:/usr/bin:/bin" VIRTUAL_ENV="" \
		bash -c "source '${ROOT}/shell/paths.sh'; command -v python3; python3"
)"
if printf '%s\n' "${path_out}" | grep -q "${TMP}/home/.local/share/dots/python/bin/python3" &&
	printf '%s\n' "${path_out}" | grep -q '3.14.0-dots'; then
	ok "interactive python3 resolves to uv/DOTS 3.14 shim"
else
	bad "interactive python3 did not use 3.14 shim: ${path_out}"
fi

order_out="$(
	HOME="${TMP}/home" PATH="${TMP}/brew/bin:/usr/bin:/bin" VIRTUAL_ENV="" \
		bash -c "source '${ROOT}/shell/paths.sh'; printf '%s\n' \"\$PATH\""
)"
local_idx="$(printf '%s\n' "${order_out}" | awk -F: -v p="${TMP}/home/.local/bin" '{for(i=1;i<=NF;i++) if($i==p){print i; exit}}')"
brew_idx="$(printf '%s\n' "${order_out}" | awk -F: -v p="${TMP}/brew/bin" '{for(i=1;i<=NF;i++) if($i==p){print i; exit}}')"
if [[ -n ${local_idx} && -n ${brew_idx} && ${local_idx} -lt ${brew_idx} ]]; then
	ok "user ~/.local/bin precedes Homebrew"
else
	bad "PATH order did not put ~/.local/bin before Homebrew: ${order_out}"
fi

# The fixture PATH intentionally contains a literal tilde entry.
# shellcheck disable=SC2088,SC2147
repeat_out="$(
	HOME="${TMP}/home" PATH="~/.dotnet/tools:${TMP}/brew/bin:${TMP}/brew/bin:/Library/TeX/texbin:${TMP}/home/.local/state/fnm_multishells/old_1/bin:/usr/bin:/bin" \
		VIRTUAL_ENV="" FNM_MULTISHELL_PATH="${TMP}/home/.local/state/fnm_multishells/cur" \
		bash -c "mkdir -p '${TMP}/home/.local/state/fnm_multishells/cur/bin'; source '${ROOT}/shell/paths.sh'; source '${ROOT}/shell/paths.sh'; printf '%s\n' \"\$PATH\""
)"
# shellcheck disable=SC2088
if printf '%s\n' "${repeat_out}" | grep -q "${TMP}/home/.dotnet/tools" &&
	! printf '%s\n' "${repeat_out}" | grep -q '~/.dotnet/tools' &&
	! printf '%s\n' "${repeat_out}" | grep -q '/Library/TeX/texbin' &&
	! printf '%s\n' "${repeat_out}" | grep -q 'fnm_multishells/old_1' &&
	[[ $(printf '%s\n' "${repeat_out}" | tr ':' '\n' | grep -c "^${TMP}/brew/bin$") -eq 1 ]]; then
	ok "repeated PATH rebuild expands tilde, drops stale TeX/fnm, and dedupes"
else
	bad "PATH sanitize failed: ${repeat_out}"
fi

if grep -q "alias python=" "${ROOT}/shell/aliases.sh" || grep -q 'alias python=' "${ROOT}/bash/aliases.sh"; then
	bad "obsolete python alias remains"
else
	ok "obsolete python alias removed"
fi

venv_out="$(
	HOME="${TMP}/home" PATH="${TMP}/venv/bin:${TMP}/brew/bin:/usr/bin:/bin" \
		VIRTUAL_ENV="${TMP}/venv" \
		bash -c "source '${ROOT}/shell/paths.sh'; command -v python3; python3"
)"
if printf '%s\n' "${venv_out}" | grep -q "${TMP}/venv/bin/python3" &&
	printf '%s\n' "${venv_out}" | grep -q '3.14.0-venv'; then
	ok "active VIRTUAL_ENV stays ahead of DOTS Python shims"
else
	bad "VIRTUAL_ENV lost PATH priority: ${venv_out}"
fi

fnm_out="$(
	HOME="${TMP}/home" PATH="${TMP}/brew/bin:/usr/bin:/bin" VIRTUAL_ENV="" \
		DOTS_SHELL=bash bash -c "source '${ROOT}/shell/paths.sh'; source '${ROOT}/shell/fnm.sh'; command -v python3; python3"
)"
if printf '%s\n' "${fnm_out}" | grep -q "${TMP}/home/.local/share/dots/python/bin/python3" &&
	printf '%s\n' "${fnm_out}" | grep -q '3.14.0-dots'; then
	ok "fnm init keeps uv/DOTS 3.14 shim ahead of Homebrew python3"
else
	bad "fnm init hid the 3.14 shim: ${fnm_out}"
fi

zsh_path="$(
	HOME="${TMP}/home" PATH="${TMP}/brew/bin:/usr/bin:/bin" VIRTUAL_ENV="" \
		zsh -c "source '${ROOT}/shell/paths.sh'; source '${ROOT}/shell/paths.sh'; printf '%s\n' \"\$PATH\""
)"
if [[ $(printf '%s\n' "${zsh_path}" | tr ':' '\n' | grep -c "^${TMP}/brew/bin$") -eq 1 ]] &&
	printf '%s\n' "${zsh_path}" | grep -q "${TMP}/home/.local/bin"; then
	ok "Zsh PATH rebuild is idempotent"
else
	bad "Zsh PATH rebuild failed: ${zsh_path}"
fi

bash_login="$(
	HOME="${TMP}/home" DOTS_DIR="${ROOT}" DOTS_GREETING=0 DOTS_AUTO_TMUX=0 \
		PATH="${TMP}/brew/bin:/usr/bin:/bin" \
		bash --noprofile --rcfile "${ROOT}/syms/bashrc" -ic 'command -v python3; python3; printf "%s\n" "$PATH"' 2>/dev/null | tail -n 5
)"
if printf '%s\n' "${bash_login}" | grep -q "${TMP}/home/.local/share/dots/python/bin/python3" &&
	printf '%s\n' "${bash_login}" | grep -q '3.14.0-dots'; then
	ok "interactive Bash rc resolves python3 to the 3.14 shim"
else
	bad "interactive Bash rc python3 unexpected: ${bash_login}"
fi

stale_out="$(
	HOME="${TMP}/home" PATH="/usr/bin:/bin" \
		CONDA_PREFIX="${TMP}/home/micromamba/envs/old" CONDA_DEFAULT_ENV=old \
		MAMBA_ROOT_PREFIX="${TMP}/home/micromamba" \
		bash -c "source '${ROOT}/shell/legacy_env.sh'; printf 'CONDA_PREFIX=%s\n' \"\${CONDA_PREFIX:-}\"; printf 'MAMBA_ROOT_PREFIX=%s\n' \"\${MAMBA_ROOT_PREFIX:-}\""
)"
if printf '%s\n' "${stale_out}" | grep -q '^CONDA_PREFIX=$' &&
	printf '%s\n' "${stale_out}" | grep -q '^MAMBA_ROOT_PREFIX=$'; then
	ok "stale Conda/Mamba variables are unset"
else
	bad "stale Conda/Mamba variables remained: ${stale_out}"
fi

pixi_out="$(
	HOME="${TMP}/home" PATH="/usr/bin:/bin" \
		PIXI_PROJECT_ROOT="${TMP}/pixi-proj" PIXI_ENVIRONMENT_NAME=default \
		CONDA_PREFIX="${TMP}/pixi-proj/.pixi/envs/default" \
		bash -c "mkdir -p '${TMP}/pixi-proj/.pixi/envs/default'; source '${ROOT}/shell/legacy_env.sh'; printf 'CONDA_PREFIX=%s\n' \"\${CONDA_PREFIX:-}\""
)"
if printf '%s\n' "${pixi_out}" | grep -q "${TMP}/pixi-proj/.pixi/envs/default"; then
	ok "Pixi CONDA_PREFIX is preserved"
else
	bad "Pixi environment variables were cleared: ${pixi_out}"
fi

echo "=== user Python helper dry-run ==="
# shellcheck source=../../helpers/python_user.sh
source "${ROOT}/helpers/python_user.sh"
dry_out="$(HOME="${TMP}/home" DRY_RUN=1 dots_setup_user_python)"
if printf '%s\n' "${dry_out}" | grep -q '\[dry-run\] uv python install 3.14'; then
	ok "user Python setup dry-run announces uv 3.14"
else
	bad "user Python dry-run missing announce: ${dry_out}"
fi

echo "=== migration dry-run ==="
mig_home="${TMP}/migrate-home"
mkdir -p "${mig_home}"
cat >"${mig_home}/.bash_profile" <<'EOF'
# >>> mamba initialize >>>
export MAMBA_ROOT_PREFIX="$HOME/micromamba"
# <<< mamba initialize <<<
export KEEP_ME=1
EOF
mig_out="$(HOME="${mig_home}" bash "${ROOT}/scripts/puritas_migrate.sh" --dry-run)"
if printf '%s\n' "${mig_out}" | grep -q "would back up ${mig_home}/.bash_profile" &&
	grep -q 'mamba initialize' "${mig_home}/.bash_profile" &&
	grep -q 'KEEP_ME=1' "${mig_home}/.bash_profile"; then
	ok "migration dry-run reports rc blocks and leaves files unchanged"
else
	bad "migration dry-run mutated or missed rc block"
fi
if bash "${ROOT}/scripts/puritas_migrate.sh" --uninstall-retired-tools >/dev/null 2>&1; then
	bad "uninstall without --apply should fail"
else
	ok "uninstall retired tools requires --apply"
fi
mig_out2="$(HOME="${mig_home}" bash "${ROOT}/scripts/puritas_migrate.sh" --dry-run)"
if printf '%s\n' "${mig_out2}" | grep -q "would back up ${mig_home}/.bash_profile" &&
	grep -q 'mamba initialize' "${mig_home}/.bash_profile"; then
	ok "migration dry-run is idempotent"
else
	bad "second migration dry-run mutated or missed rc block"
fi

echo "=== TeX compile acceptance ==="
if command -v pdflatex >/dev/null 2>&1 && command -v latexmk >/dev/null 2>&1; then
	texdir="${TMP}/tex"
	mkdir -p "${texdir}"
	cat >"${texdir}/puritas.tex" <<'EOF'
\documentclass{article}
\begin{document}
PURITAS
\end{document}
EOF
	if (cd "${texdir}" && pdflatex -interaction=nonstopmode puritas.tex >/dev/null &&
		latexmk -pdf -interaction=nonstopmode puritas.tex >/dev/null); then
		ok "pdflatex and latexmk compile a minimal document"
	else
		bad "minimal TeX compile failed"
	fi
	if command -v xelatex >/dev/null 2>&1; then
		if (cd "${texdir}" && xelatex -interaction=nonstopmode puritas.tex >/dev/null); then
			ok "xelatex compiles a minimal document"
		else
			bad "xelatex compile failed"
		fi
	else
		ok "xelatex absent (skip compile)"
	fi
	if command -v lualatex >/dev/null 2>&1; then
		if (cd "${texdir}" && lualatex -interaction=nonstopmode puritas.tex >/dev/null); then
			ok "lualatex compiles a minimal document"
		else
			bad "lualatex compile failed"
		fi
	else
		ok "lualatex absent (skip compile)"
	fi
else
	ok "TeX engines absent (skip compile acceptance)"
fi

echo "=== RegScale repo audit ==="
regscale_hits="$(rg -l -i 'regscale' "${ROOT}" --hidden -g '!.git/**' -g '!site/**' -g '!docs/migration/puritas.md' -g '!scripts/tests/puritas_test.sh' -g '!cspell.json' || true)"
if [[ -n ${regscale_hits} ]]; then
	bad "RegScale references remain in the DOTS repo"
	printf '%s\n' "${regscale_hits}" >&2
else
	ok "no RegScale configuration remains in the DOTS repo"
fi

echo "passed=${pass} failed=${fail}"
[[ ${fail} -eq 0 ]]
