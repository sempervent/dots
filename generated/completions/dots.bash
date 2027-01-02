# GENERATED — DO NOT EDIT
# Source: configs/help/commands.toml + registries via scripts/docs/generate_completions.py
# Bash completion for `dots` / `./dots`. No Textual/Python at Tab time.


_dots_complete() {
  local cur="${COMP_WORDS[COMP_CWORD]:-}"
  local prev="${COMP_WORDS[COMP_CWORD - 1]:-}"
  local cmd="${COMP_WORDS[1]:-}"
  local sub="${COMP_WORDS[2]:-}"

  local commands='setup tui install upgrade status components lsp nvim ai agent packages skills mcp backup backups restore profile models check update help terminal shell storage completion'
  local topics='overview getting-started shell completion keybindings profiles components supergroups packages ai models lsp skills backup data agent network agent-security hardware infra docs-tooling geo diagnostics media update commands files agent-evals agent-routing agent-teams'
  local selectors='ai herdr hermes ollama llamacpp archify skills ai-skills frontend-skills drawthings opencode codex cursor fluidvoice images tex pixi mactools karabiner-elements orbstack davinci-resolve mitmproxy syncthing lsp ai-server pi litellm agent-sandbox openrig'
  local groups='core modern workstation infra media gui server dev security network hardware data backup geo containers k8s docs'
  local profiles='base home work server all'
  local providers='ollama llamacpp drawthings fluidvoice all'
  local tiers='auto minimal balanced large max'
  local lsp_ids='rust-analyzer basedpyright gopls bash-language-server yaml-language-server vscode-json-language-server lua-language-server markdown-oxide taplo terraform-ls dockerfile-language-server r-languageserver'
  local lsp_subs='status install check list'
  local model_subs='discover pull plan --list'
  local shell_subs='status keys startup'
  local completion_subs='status paths'
  local pkg_subs='groups group leaves leaf-packages plan status explain outdated upgrade adopt audit help'
  local profile_subs='list show plan resolve add remove add-package remove-package add-skill remove-skill add-mcp remove-mcp mutate diff apply create switch help'
  local component_subs='list active show help'
  local ai_subs='status doctor up down help'
  local agent_subs='status doctor sandbox models scout route eval team run worktrees diff apply discard mcp capabilities bundles costs gateway'
  local skill_subs='list status show find check audit update reconcile'
  local skill_ids='skill-security-review systematic-debugging verification-methodology implementation-planning spec-driven-development software-architecture software-architecture-analysis secure-software-engineering technical-documentation adr-authoring cli-builder docker-compose kubernetes terraform release-engineering playwright archify agent-evals-and-observability agent-production-operations litellm ml-engineering workflow-architect capacity-and-cost-engineering privacy-engineering product-analytics-and-measurement telemetry security-audit agents-md code-simplifier skill-authoring hf-cli frontend-design'
  local mcp_subs='list show status doctor search inspect enable disable plan sync audit'
  local mcp_ids='dots-model-scout dots-expert drawthings'

  _dots_custom_profiles() {
    local d="${HOME}/.config/dots/profiles" f
    [[ -d $d ]] || return 0
    for f in "$d"/*.toml; do
      [[ -f $f ]] || continue
      printf '%s ' "$(basename "$f" .toml)"
    done
  }

  _dots_snapshots() {
    local d="${HOME}/.local/state/dots/backups" s
    [[ -d $d ]] || return 0
    for s in "$d"/*; do
      [[ -d $s ]] || continue
      printf '%s ' "$(basename "$s")"
    done
  }

  if [[ ${COMP_CWORD} -eq 1 ]]; then
    COMPREPLY=($(compgen -W "${commands}" -- "${cur}"))
    return 0
  fi

  case "${cmd}" in
  setup)
    case "${prev}" in
    --profile)
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
      ;;
    --with|--without)
      COMPREPLY=($(compgen -W "${selectors}" -- "${cur}"))
      ;;
    *)
      COMPREPLY=($(compgen -W "--dry-run --yes --profile --with --without --help" -- "${cur}"))
      ;;
    esac
    ;;
  tui)
    case "${prev}" in
    --profile)
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
      ;;
    *)
      COMPREPLY=($(compgen -W "--profile --dry-run --help" -- "${cur}"))
      ;;
    esac
    ;;
  help)
    if [[ ${cur} == -* ]]; then
      COMPREPLY=($(compgen -W "--plain --search --cheatsheet --version --list-topics --markdown" -- "${cur}"))
    else
      COMPREPLY=($(compgen -W "${topics}" -- "${cur}"))
    fi
    ;;
  components|component)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${component_subs}" -- "${cur}"))
    elif [[ ${sub} == show ]]; then
      COMPREPLY=($(compgen -W "${selectors}" -- "${cur}"))
    fi
    ;;
  packages|package)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${pkg_subs}" -- "${cur}"))
    elif [[ ${sub} == group ]]; then
      COMPREPLY=($(compgen -W "${groups}" -- "${cur}"))
    fi
    ;;
  lsp)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${lsp_subs}" -- "${cur}"))
    elif [[ ${sub} == status || ${sub} == check ]]; then
      COMPREPLY=($(compgen -W "${lsp_ids}" -- "${cur}"))
    fi
    ;;
  models)
    case "${prev}" in
    --provider) COMPREPLY=($(compgen -W "${providers}" -- "${cur}")) ;;
    --tier) COMPREPLY=($(compgen -W "${tiers}" -- "${cur}")) ;;
    *)
      if [[ ${COMP_CWORD} -eq 2 ]]; then
        COMPREPLY=($(compgen -W "${model_subs} --provider --tier --help" -- "${cur}"))
      fi
      ;;
    esac
    ;;
  ai)
    COMPREPLY=($(compgen -W "${ai_subs}" -- "${cur}"))
    ;;
  agent)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${agent_subs}" -- "${cur}"))
    elif [[ ${sub} == capabilities ]]; then
      COMPREPLY=($(compgen -W "eval results compare explain recommend calibrate models --json --profile --simulate --local --remote --model --budget --yes --source --task-class --runs --history" -- "${cur}"))
    elif [[ ${sub} == bundles ]]; then
      COMPREPLY=($(compgen -W "list show status audit plan --profile" -- "${cur}"))
    fi
    ;;
  skills)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${skill_subs}" -- "${cur}"))
    else
      COMPREPLY=($(compgen -W "${skill_ids}" -- "${cur}"))
    fi
    ;;
  mcp)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${mcp_subs}" -- "${cur}"))
    else
      COMPREPLY=($(compgen -W "${mcp_ids}" -- "${cur}"))
    fi
    ;;
  shell)
    COMPREPLY=($(compgen -W "${shell_subs}" -- "${cur}"))
    ;;
  completion)
    COMPREPLY=($(compgen -W "${completion_subs}" -- "${cur}"))
    ;;
  install)
    case "${prev}" in
    --profile)
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
      ;;
    *)
      if [[ ${cur} == -* ]]; then
        COMPREPLY=($(compgen -W "--dry-run --yes --no-apply --profile --help" -- "${cur}"))
      else
        COMPREPLY=($(compgen -W "${groups} ${selectors}" -- "${cur}"))
      fi
      ;;
    esac
    ;;
  upgrade)
    case "${prev}" in
    --profile)
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
      ;;
    *)
      COMPREPLY=($(compgen -W "--dry-run --yes --profile --all --help" -- "${cur}"))
      ;;
    esac
    ;;
  profile)
    if [[ ${COMP_CWORD} -eq 2 ]]; then
      COMPREPLY=($(compgen -W "${profile_subs} ${profiles} $(_dots_custom_profiles)" -- "${cur}"))
    elif [[ ${sub} == show || ${sub} == diff || ${sub} == apply || ${sub} == switch ]]; then
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
    elif [[ ${sub} == mutate || ${sub} == plan ]]; then
      case "${prev}" in
      --profile)
        COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
        ;;
      *)
        COMPREPLY=($(compgen -W "--profile --add --remove --add-package --remove-package --expected-hash --preserve-active --apply --dry-run --yes --json --help" -- "${cur}"))
        ;;
      esac
    elif [[ ${sub} == add || ${sub} == remove ]]; then
      if [[ ${cur} == -* ]]; then
        COMPREPLY=($(compgen -W "--profile --apply --dry-run --yes --help" -- "${cur}"))
      else
        COMPREPLY=($(compgen -W "${groups} ${selectors}" -- "${cur}"))
      fi
    else
      COMPREPLY=($(compgen -W "${profiles} $(_dots_custom_profiles)" -- "${cur}"))
    fi
    ;;
  restore)
    COMPREPLY=($(compgen -W "$(_dots_snapshots)" -- "${cur}"))
    ;;
  *)
    COMPREPLY=()
    ;;
  esac
  return 0
}

if [[ -n ${BASH_VERSION:-} ]]; then
  complete -F _dots_complete dots 2>/dev/null || true
  complete -F _dots_complete ./dots 2>/dev/null || true
fi
