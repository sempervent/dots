#!/usr/bin/env bash
# Apply DOTS Git defaults only when the key is currently unset.
# Never overwrite existing user global Git configuration.

_dots_git_set_if_unset() {
	local key="$1" value="$2"
	if git config --global --get "${key}" >/dev/null 2>&1; then
		return 0
	fi
	git config --global "${key}" "${value}"
}

_dots_git_set_if_unset push.autoSetupRemote true
_dots_git_set_if_unset pull.rebase false
if command -v nvim >/dev/null 2>&1; then
	_dots_git_set_if_unset core.editor nvim
fi
# shellcheck disable=SC2016
_dots_git_set_if_unset alias.release '!git checkout main && git pull && git checkout -b Deploy_$(date +%F)'
# shellcheck disable=SC2016
if [ -x "$(command -v fortune 2>/dev/null || true)" ]; then
	_dots_git_set_if_unset alias.fortune '!git commit -m "$(fortune)"'
	_dots_git_set_if_unset alias.yolo '!f(){ git commit -m "$(fortune)" && git push;}; f;'
fi
_dots_git_set_if_unset alias.showbranch '!git symbolic-ref --short HEAD'
_dots_git_set_if_unset alias.showrepo "!f(){ git remote get-url --push origin | head -n 1 | sed 's/.\{4\}$//'; }; f;"
_dots_git_set_if_unset alias.prurl '! echo "https://github.com/$(git showrepo)/pull/new/$(git showbranch)"'
