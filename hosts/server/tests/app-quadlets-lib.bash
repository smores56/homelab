# The shared core of the application Quadlet suite (SDLC #708, T5): the
# file-scope sources the register loops enumerate and the setup wrappers every
# section file calls. Focused helpers live in the sibling app-quadlets-*-lib
# files; sourced with `load ./app-quadlets-lib`.
# `repo_root` comes from tests/helpers.bash; the image table comes from the
# tooling unit's `quadlet-images` command and the storage queries go through
# `homelab-tooling storage-layout`. Both are loaded here at file scope because
# a register loop enumerates them before any setup runs.
# shellcheck disable=SC2154,SC2034

# The image table lives in the tooling unit; enumerate it once through the CLI.
quadlet_tooling() {
	PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli quadlet-images "$@"
}
mapfile -t app_images < <(quadlet_tooling app-images)

layout() {
	PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

# bats evaluates this whole file, register loops included, before the first test:
# a section that lost either table would register nothing and report green, so
# the wrappers every section file calls prove the tables are loaded first.
aq_setup_file() {
	declare -F quadlet_tooling >/dev/null
	[[ ${#app_images[@]} -gt 0 ]]
	declare -F layout >/dev/null
	layout array dataset_order >/dev/null
}

# Nothing per test: each checker sources the tables it exercises itself, and
# tests/helpers.bash has already put the process at the repository root.
aq_setup() {
	:
}
