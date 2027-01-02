#!/usr/bin/env bash
# Update dotfiles: git pull + setup.sh (Homebrew-managed tools update via brew).
set -euo pipefail

usage() {
	cat <<'EOF'
Usage: scripts/update.sh [--help] [--dry-run] [--plan] [--allow-other-checkout]

Pull the installed DOTS checkout and re-run setup.sh.

This command mutates the workstation unless --help, --dry-run, or --plan is used.
Help, dry-run, and invalid arguments never pull, install, or rewrite configuration.

Environment:
  DOTS_DIR   Installed checkout (default: $HOME/dots)

Safety:
  --dry-run / --plan     Print the update plan and exit
  --allow-other-checkout Permit mutation when the current checkout is not DOTS_DIR
  Dirty trees and non-fast-forward pulls are refused.
EOF
}

DRY=0
ALLOW_OTHER=0
while [[ $# -gt 0 ]]; do
	case "$1" in
	-h | --help)
		usage
		exit 0
		;;
	--dry-run | --plan)
		DRY=1
		;;
	--allow-other-checkout)
		ALLOW_OTHER=1
		;;
	*)
		echo "Unknown argument: $1" >&2
		usage >&2
		exit 2
		;;
	esac
	shift
done

BLUE='\033[0;34m'
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'
DOTS_DIR="${DOTS_DIR:-${HOME}/dots}"
OLD_DIR="$(pwd)"
CALLER_DIR="${OLD_DIR}"

dots_update_realpath() {
	local p="$1"
	if command -v realpath >/dev/null 2>&1; then
		realpath "${p}"
	else
		(cd "${p}" && pwd -P)
	fi
}

echo -e "${BLUE}DOTS update plan${NC}"
echo "  caller: ${CALLER_DIR}"
echo "  DOTS_DIR: ${DOTS_DIR}"

if [[ -d ${DOTS_DIR} ]]; then
	DOTS_DIR="$(dots_update_realpath "${DOTS_DIR}")"
fi

if git -C "${CALLER_DIR}" rev-parse --show-toplevel >/dev/null 2>&1; then
	CALLER_ROOT="$(git -C "${CALLER_DIR}" rev-parse --show-toplevel)"
	CALLER_ROOT="$(dots_update_realpath "${CALLER_ROOT}")"
	if [[ -f ${CALLER_ROOT}/setup.sh && -f ${CALLER_ROOT}/VERSION && ${CALLER_ROOT} != "${DOTS_DIR}" ]]; then
		echo "Competing DOTS checkout detected:"
		echo "  current checkout: ${CALLER_ROOT}"
		echo "  installation DOTS_DIR: ${DOTS_DIR}"
		if [[ ${ALLOW_OTHER} -ne 1 && ${DRY} -ne 1 ]]; then
			echo -e "${RED}Refusing to mutate ${DOTS_DIR} from a different DOTS checkout.${NC}" >&2
			echo "Re-run with --dry-run to inspect, or --allow-other-checkout if this is intentional." >&2
			exit 1
		fi
	fi
fi

if [[ ${DRY} -eq 1 ]]; then
	if [[ -d ${DOTS_DIR}/.git ]]; then
		echo "  branch: $(git -C "${DOTS_DIR}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
		echo "  HEAD: $(git -C "${DOTS_DIR}" rev-parse HEAD 2>/dev/null || echo unknown)"
		if [[ -n $(git -C "${DOTS_DIR}" status --porcelain 2>/dev/null || true) ]]; then
			echo "  dirty: yes"
		else
			echo "  dirty: no"
		fi
	else
		echo "  DOTS_DIR is not a git checkout"
	fi
	echo "[dry-run] would fast-forward ${DOTS_DIR} and re-run setup.sh"
	echo "[dry-run] no fetch, pull, setup, or Homebrew action performed"
	exit 0
fi

echo -e "${BLUE}Updating dotfiles...${NC}"
[[ -d "${DOTS_DIR}/.git" ]] || {
	echo -e "${RED}Not a git repo: ${DOTS_DIR}${NC}"
	exit 1
}

if [[ -n $(git -C "${DOTS_DIR}" status --porcelain) ]]; then
	echo -e "${RED}Refusing to update dirty checkout: ${DOTS_DIR}${NC}" >&2
	exit 1
fi

cd "${DOTS_DIR}"
git pull --ff-only

echo -e "${BLUE}Re-running setup (no AI components unless you pass --with)...${NC}"
bash "${DOTS_DIR}/setup.sh"

# Homebrew-owned updates (do not pull Ollama models; do not run hermes git updater)
if command -v brew >/dev/null 2>&1; then
	echo -e "${BLUE}Optional: brew upgrade for Brewfile packages${NC}"
	echo "  brew bundle --file=${DOTS_DIR}/brew/Brewfile"
	echo "  (optional: brew bundle --file=brew/Brewfile.herdr|.hermes|.ollama|.archify|.drawthings|.opencode|.codex|.cursor|.fluidvoice|.images|.tex|.mactools after --with)"
fi

if [[ -f "${DOTS_DIR}/scripts/check.sh" ]]; then
	bash "${DOTS_DIR}/scripts/check.sh" || true
fi

echo -e "${GREEN}Update complete${NC}"
cd "${OLD_DIR}"
