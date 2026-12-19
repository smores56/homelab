# shellcheck shell=bash
# shellcheck disable=SC2154  # repo_root comes from tests/helpers.bash
# Machine-tree scans that consult git; loaded after tests/helpers.bash.

# The retired agent framework's name must not return to the tracked tree. The
# bracketed pattern keeps the assertion from matching its own source, and git
# grep keeps untracked caches (`.venv`, `node_modules`) out. Both the lint and
# docs suites call this so a script or a runbook edit is covered.
assert_no_retired_agent_brand() {
	run git grep -i -n 'h[e]rmes' -- . ':(exclude)user/**'
	assert_output ""
}

# machine_files <pathspec>...: the tracked paths the machine domains own.
# `user/` is the human-interactive domain imported from dotfiles; it has its own
# gate and its own CI, so a repository-wide machine scan must not read it.
machine_files() {
	git -C "$repo_root" ls-files -- "$@" ':(exclude)user/**'
}
