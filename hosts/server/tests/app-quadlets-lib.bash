# The shared core of the application Quadlet suite (SDLC #708, T5): the
# file-scope sources the register loops enumerate and the setup wrappers every
# section file calls. Focused helpers live in the sibling app-quadlets-*-lib
# files; sourced with `load ./app-quadlets-lib`.
# `repo_root` comes from tests/helpers.bash; the image table comes from
# infra/scripts/quadlet-images.sh, sourced here at file scope because a register
# loop enumerates it before any setup runs, and the storage queries go through
# `homelab-tooling storage-layout`.
# shellcheck disable=SC2154,SC2034

# shellcheck source=../infra/scripts/quadlet-images.sh disable=SC1091
source infra/scripts/quadlet-images.sh

layout() {
	PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

# bats evaluates this whole file, register loops included, before the first test:
# a section that lost either table would register nothing and report green, so
# the wrappers every section file calls prove the tables are loaded first.
aq_setup_file() {
	declare -F app_image_matches >/dev/null
	layout array dataset_order >/dev/null
}

# Nothing per test: each checker sources the tables it exercises itself, and
# tests/helpers.bash has already put the process at the repository root.
aq_setup() {
	:
}
