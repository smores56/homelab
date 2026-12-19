# The shared core of the application Quadlet suite (SDLC #708, T5): the two
# file-scope sources the register loops enumerate and the setup wrappers every
# section file calls. Focused helpers live in the sibling app-quadlets-*-lib
# files; sourced with `load ./app-quadlets-lib`.
# `repo_root` comes from tests/helpers.bash; the tables come from
# infra/scripts/quadlet-images.sh and hosts/server/scripts/storage-layout.sh, which are sourced here at
# file scope because a register loop enumerates them before any setup runs, and
# the checkers elsewhere source the tables they exercise themselves, so a check
# of this file alone cannot see where they come from or who uses them.
# shellcheck disable=SC2154,SC2034

# The file-scope sources below exist only to enumerate the items a register loop
# fans over, never to serve a test body. The loops parse those tables directly
# instead of calling their helpers: bats re-evaluates a section file in every one
# of its test processes, so a fork per row costs a second of wall clock per
# hundred rows, and the loops are the only thing that runs that often.
# shellcheck source=../infra/scripts/quadlet-images.sh disable=SC1091
source infra/scripts/quadlet-images.sh
# shellcheck source=../../hosts/server/scripts/storage-layout.sh disable=SC1091
source hosts/server/scripts/storage-layout.sh

# bats' `load` sources this file inside a function, so storage-layout.sh's
# `declare -A` tables are local to it and gone by the register loop of the
# section file that enumerated one. `-g` puts the copy the loop reads in global
# scope; no checker reads it, since each sources the table it exercises itself.
eval "$(declare -p dataset_mount | sed 's/^declare -A /declare -gA /')"

# bats evaluates this whole file, register loops included, before the first test:
# a section that lost either table would register nothing and report green, so
# the wrappers every section file calls prove the tables are loaded first.
aq_setup_file() {
	declare -F app_image_matches >/dev/null
	declare -F mountpoint_for >/dev/null
}

# Nothing per test: each checker sources the tables it exercises itself, and
# tests/helpers.bash has already put the process at the repository root.
aq_setup() {
	:
}
