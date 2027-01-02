#!/usr/bin/env bash
# scripts/ci/test.sh — full non-mutating DOTS test suite (Ubuntu CI / local)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT}"

run() {
	echo ""
	echo ">>> $*"
	bash "$@"
}

echo "=== Profile --show ==="
./bootstrap.sh --profile base --show
./bootstrap.sh --profile home --show
./bootstrap.sh --profile work --show
./bootstrap.sh --profile server --show
./bootstrap.sh --profile all --show

echo "=== Resolution / isolation / contracts ==="
run scripts/profile_resolution_test.sh
run scripts/provider_isolation_test.sh
run scripts/tests/custom_profile_test.sh
run scripts/tests/component_supergroups_test.sh
run scripts/tests/repository_contract_test.sh
run scripts/tests/multiplexer_nesting_test.sh
run scripts/tests/stage0_prereqs_test.sh
run scripts/tests/provider_mapping_test.sh
run scripts/tests/lsp_toolchain_test.sh
run scripts/tests/nvim_runtime_test.sh
run scripts/tests/ai_server_test.sh
run scripts/tests/ai_model_discovery_test.sh
run scripts/tests/img_test.sh

echo "=== Bootstrap + setup dry-run ==="
./bootstrap.sh --profile server --dry-run
./setup.sh --dry-run
./setup.sh --dry-run --with herdr
./setup.sh --dry-run --with hermes,ollama
./setup.sh --dry-run --with ai
./setup.sh --dry-run --with lsp
./setup.sh --dry-run --with ai-server
./setup.sh --dry-run --profile base --packages core,modern
if [[ "$(uname -s)" != "Darwin" ]]; then
	if ./setup.sh --dry-run --with fluidvoice; then
		echo "expected fluidvoice to fail on Linux" >&2
		exit 1
	fi
else
	./setup.sh --dry-run --with fluidvoice
fi

echo "=== Runtime / dry-run / transitions ==="
run scripts/tests/runtime_precedence_test.sh
run scripts/tests/dry_run_test.sh
run scripts/tests/link_manifest_test.sh
run scripts/tests/sqliterc_test.sh
run scripts/tests/puritas_test.sh
run scripts/tests/storage_test.sh
run scripts/tests/git_identity_test.sh
run scripts/tests/provider_transition_test.sh
run scripts/tests/bootstrap_test.sh
run scripts/tests/profile_transition_test.sh
run scripts/tests/idempotence_test.sh
run scripts/tests/check_contract_test.sh
run scripts/tests/shell_startup_test.sh
run scripts/tests/terminal_diagnostics_test.sh
run scripts/tests/terminal_harness_test.sh
run scripts/tests/tmux_config_test.sh
run scripts/tests/fuzzy_completion_test.sh
run scripts/tests/keybinding_collision_test.sh
run scripts/tests/dots_help_test.sh
run scripts/tests/dots_ux_v15_test.sh
run scripts/tests/dots_agent_test.sh
run scripts/tests/openrig_runtime_test.sh
run scripts/tests/python_runtime_test.sh

echo "=== Model policy (mocked; no downloads) ==="
run scripts/tests/model_policy_test.sh
run scripts/tests/model_plan_test.sh

echo "=== Unified ./dots CLI + wizard ==="
run scripts/tests/dots_cli_test.sh
run scripts/tests/dots_wizard_test.sh
run scripts/tests/dots_wizard_failure_test.sh
run scripts/tests/wizard_models_progress_test.sh

echo "=== Cask presence + transactional activation ==="
run scripts/tests/cask_app_test.sh
run scripts/tests/optional_failure_summary_test.sh
run scripts/tests/activation_transaction_test.sh

echo "=== Prompt / backup / skills location ==="
run scripts/tests/prompt_contract_test.sh
run scripts/tests/zsh_prompt_starship_test.sh
run scripts/tests/backup_test.sh
run scripts/tests/update_help_test.sh
run scripts/tests/skills_location_test.sh
run scripts/tests/node_requirement_test.sh
run scripts/tests/skills_desired_state_test.sh
run scripts/tests/mactools_test.sh
run scripts/tests/v171_creative_desktop_test.sh
run scripts/tests/media_mactools_validate_test.sh
run scripts/tests/backup_gate_test.sh
run scripts/tests/package_state_test.sh
run scripts/tests/component_discovery_test.sh
run scripts/tests/workstation_groups_test.sh
run scripts/tests/package_groups_control_plane_test.sh
run scripts/tests/linux_distro_test.sh
run scripts/tests/network_hardware_validate_test.sh
run scripts/tests/security_validate_test.sh
run scripts/tests/dev_validate_test.sh
run scripts/tests/infra_validate_test.sh
run scripts/tests/containers_k8s_validate_test.sh
run scripts/tests/v190_workstation_ergonomics_test.sh
run scripts/tests/lifecycle_ux_test.sh
run scripts/tests/tui_api_test.sh
run scripts/tests/leaf_packages_test.sh
run scripts/tests/explicit_native_test.sh
run scripts/tests/capability_truth_test.sh

echo ""
echo "=== Registry convergence audit ==="
./dots packages audit

echo "OK: all CI tests passed"
