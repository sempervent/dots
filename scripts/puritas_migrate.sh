#!/usr/bin/env bash
# scripts/puritas_migrate.sh — report and optionally retire leftover workstation
# ecosystems. Default is dry-run. Never deletes historical Python environments,
# application state, repositories, user documents, Ableton libraries, Cursor
# CLI auth, or agent histories.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPLY=0
UNINSTALL_TOOLS=0

usage() {
	cat <<'EOF'
Usage: ./scripts/puritas_migrate.sh [--dry-run] [--apply] [--uninstall-retired-tools]

Default and --dry-run print the migration plan and make no changes.
--apply removes confirmed conda/mamba/pyenv/pipenv initialize blocks from
operator shell rc files after writing a timestamped backup.
--uninstall-retired-tools also asks Homebrew to uninstall pyenv/pipenv when
those formulae are present. Historical env directories stay in place.
EOF
}

while [[ $# -gt 0 ]]; do
	case "$1" in
	--dry-run) APPLY=0 ;;
	--apply) APPLY=1 ;;
	--uninstall-retired-tools) UNINSTALL_TOOLS=1 ;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "Error: unknown argument: $1" >&2
		usage >&2
		exit 2
		;;
	esac
	shift
done

if [[ ${UNINSTALL_TOOLS} -eq 1 && ${APPLY} -ne 1 ]]; then
	echo "Error: --uninstall-retired-tools requires --apply" >&2
	exit 2
fi

echo "=== PURITAS migration ($([ ${APPLY} -eq 1 ] && echo apply || echo dry-run)) ==="
echo "DOTS repo: ${ROOT}"

RC_FILES=(
	"${HOME}/.bash_profile"
	"${HOME}/.bashrc"
	"${HOME}/.profile"
	"${HOME}/.zprofile"
	"${HOME}/.zshrc"
	"${HOME}/.zshenv"
	"${HOME}/.zshrc.local"
	"${HOME}/.config/dots/local.sh"
)

block_present() {
	local file="$1" start="$2"
	[[ -f ${file} ]] || return 1
	grep -q "${start}" "${file}"
}

strip_block() {
	local file="$1" start="$2" end="$3"
	local tmp
	tmp="$(mktemp)"
	awk -v start="${start}" -v end="${end}" '
		$0 ~ start {skip=1; next}
		skip && $0 ~ end {skip=0; next}
		!skip {print}
	' "${file}" >"${tmp}"
	mv "${tmp}" "${file}"
}

echo
echo "=== Retired manager initialize blocks ==="
found_block=0
for f in "${RC_FILES[@]}"; do
	[[ -e ${f} || -L ${f} ]] || continue
	# Follow DOTS-managed symlinks only to report; never rewrite repo sources.
	real="${f}"
	if [[ -L ${f} ]]; then
		real="$(readlink "${f}")"
		[[ ${real} == /* ]] || real="$(dirname "${f}")/${real}"
	fi
	for pair in \
		">>> conda initialize >>>|<<< conda initialize <<<" \
		">>> mamba initialize >>>|<<< mamba initialize <<<" \
		"pyenv init|pyenv init"; do
		start="${pair%%|*}"
		end="${pair##*|}"
		if [[ -f ${real} ]] && grep -q "${start}" "${real}"; then
			found_block=1
			echo "FOUND: ${f} contains '${start}'"
			if [[ ${real} == "${ROOT}/"* ]]; then
				echo "SKIP: ${f} resolves into the DOTS repo; edit the managed source instead"
				continue
			fi
			if [[ ${APPLY} -eq 1 ]]; then
				stamp="$(date +%Y%m%d%H%M%S)"
				backup="${f}.puritas-${stamp}"
				cp -p "${real}" "${backup}"
				if [[ ${start} == "pyenv init" ]]; then
					tmp="$(mktemp)"
					grep -v 'pyenv init' "${real}" >"${tmp}"
					mv "${tmp}" "${real}"
				else
					strip_block "${real}" "${start}" "${end}"
				fi
				echo "UPDATED: removed block from ${real}"
				echo "BACKUP: ${backup}"
			else
				echo "[dry-run] would back up ${f} and remove '${start}'"
			fi
		fi
	done
done
[[ ${found_block} -eq 1 ]] || echo "OK: no conda/mamba/pyenv initialize blocks in scanned rc files"

echo
echo "=== Stale Conda/Mamba variables ==="
if [[ -n ${PIXI_PROJECT_ROOT:-} || -n ${PIXI_ENVIRONMENT_NAME:-} || ${CONDA_PREFIX:-} == *"/.pixi/"* ]]; then
	echo "KEEP: Pixi environment variables are active"
else
	stale=0
	for v in CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_EXE MAMBA_ROOT_PREFIX MAMBA_EXE; do
		if [[ -n ${!v:-} ]]; then
			echo "STALE: ${v} is set"
			stale=1
		fi
	done
	[[ ${stale} -eq 0 ]] && echo "OK: no stale Conda/Mamba variables in this process"
	echo "NOTE: start a fresh shell after retirement; this script cannot unset the parent environment"
fi

echo
echo "=== Project migration inventory (read-only) ==="
for proj in \
	fastApiProject gamehendge-ansible gaze god books/pythonProject \
	semantics skeletons thisisacasino webpage-django whereivebeen; do
	p="${HOME}/dev/${proj}"
	if [[ -d ${p} ]]; then
		pin=""
		[[ -f ${p}/.python-version ]] && pin=" pin=$(tr -d '[:space:]' <"${p}/.python-version")"
		markers=""
		[[ -f ${p}/Pipfile ]] && markers="${markers} Pipfile"
		[[ -f ${p}/pyproject.toml ]] && markers="${markers} pyproject.toml"
		[[ -f ${p}/uv.lock ]] && markers="${markers} uv.lock"
		eol=""
		if [[ -n ${pin} ]]; then
			case "${pin# pin=}" in
			3.9 | 3.9.* | 3.10 | 3.10.*) eol=" EOL" ;;
			esac
		fi
		echo "PROJECT: ${p}${pin}${markers}${eol}"
	else
		echo "MISSING: ${p}"
	fi
done
if [[ -d ${HOME}/.local/share/virtualenvs/-x-v5uFv0 ]]; then
	echo "KEEP: ${HOME}/.local/share/virtualenvs/-x-v5uFv0 (project link $(tr -d '\n' <"${HOME}/.local/share/virtualenvs/-x-v5uFv0/.project" 2>/dev/null || echo unknown))"
fi
if [[ -f ${HOME}/dev/.python-version ]]; then
	echo "NOTE: operator-level ${HOME}/dev/.python-version contains $(tr -d '[:space:]' <"${HOME}/dev/.python-version")"
else
	echo "OK: no top-level ~/dev/.python-version"
fi

echo
echo "=== Retired tools still on PATH or Homebrew ==="
for cmd in conda mamba micromamba pyenv pipenv; do
	if command -v "${cmd}" >/dev/null 2>&1; then
		echo "PRESENT: ${cmd} → $(command -v "${cmd}")"
	elif [[ ${cmd} == pipenv && -x /opt/homebrew/bin/pipenv ]]; then
		echo "PRESENT: leftover /opt/homebrew/bin/pipenv (not necessarily a Homebrew keg)"
	fi
done
if command -v brew >/dev/null 2>&1; then
	for formula in pyenv pipenv; do
		if brew list --formula "${formula}" >/dev/null 2>&1; then
			echo "PRESENT: brew formula ${formula}"
			if [[ ${APPLY} -eq 1 && ${UNINSTALL_TOOLS} -eq 1 ]]; then
				brew uninstall --formula "${formula}" || echo "Warn: brew uninstall ${formula} failed"
			elif [[ ${UNINSTALL_TOOLS} -eq 1 ]]; then
				echo "[dry-run] brew uninstall --formula ${formula}"
			else
				echo "NOTE: pass --apply --uninstall-retired-tools to uninstall ${formula}"
			fi
		fi
	done
	for cask in cursor microsoft-edge mactex mactex-no-gui basictex; do
		if brew list --cask "${cask}" >/dev/null 2>&1; then
			echo "PRESENT: brew cask ${cask} (DOTS will not uninstall existing apps)"
		fi
	done
fi

echo
echo "=== Historical environments left in place ==="
for d in \
	"${HOME}/micromamba" \
	"${HOME}/.micromamba" \
	"${HOME}/miniconda3" \
	"${HOME}/mambaforge" \
	"${HOME}/miniforge3" \
	"${HOME}/.conda" \
	"${HOME}/.pyenv" \
	"${HOME}/.local/share/uv/python"; do
	[[ -e ${d} ]] && echo "KEEP: ${d}"
done

echo
echo "=== TeX ==="
if [[ -d /Library/TeX/texbin ]]; then
	echo "NOTE: /Library/TeX/texbin exists (MacTeX leftover possible)"
else
	echo "OK: /Library/TeX/texbin absent"
fi
if command -v pdflatex >/dev/null 2>&1; then
	echo "pdflatex → $(command -v pdflatex)"
fi

echo
echo "=== Applications preserved ==="
for app in "Visual Studio Code" "Ableton Live 12 Suite" "Cursor"; do
	[[ -d "/Applications/${app}.app" ]] && echo "KEEP: /Applications/${app}.app"
done
[[ -d "${HOME}/.cursor" ]] && echo "KEEP: ${HOME}/.cursor (CLI auth / agent state)"

echo
if [[ ${APPLY} -eq 1 ]]; then
	echo "OK: apply finished. Historical environments were not deleted."
else
	echo "OK: dry-run finished. Re-run with --apply to edit operator rc files."
fi
