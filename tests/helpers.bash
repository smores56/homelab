# shellcheck shell=bash
# Sourced by every .bats file: the checkout the scripts run against and the
# pinned assertion libraries. Focused helpers live beside this file and are
# loaded by the suites that call them.

# `load` may hand over a bare name, so fall back to the test's own dir.
helpers_dir=$(dirname -- "${BASH_SOURCE[0]}")
case $helpers_dir in /*) ;; *) helpers_dir=$BATS_TEST_DIRNAME ;; esac
# A hermetic Pants target sets CHROOT={chroot} and workdir="/": the checkout is
# materialized at the sandbox root rather than resolved from the test's parent.
# Outside a sandbox it stays the directory above tests/.
# shellcheck disable=SC2034 # the suites read it
if [[ -n ${CHROOT:-} ]]; then
	repo_root=$CHROOT
else
	repo_root=$(CDPATH='' cd -- "$helpers_dir/.." && pwd -P)
fi

# The shared packages are imported by name, the way every consumer names them:
# a suite puts infra/lib/python on the path, exactly as an image's program resolves the
# installed package.
PYTHONPATH="$repo_root/infra/lib/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH

# bats searches only $BATS_LIB_PATH, which defaults to /usr/lib/bats: no root
# here, and the same path on every host. Assigned, never appended: an inherited
# entry could shadow the pinned library. A sandbox target sets BATS_LIB_DEST to
# its declared vendored copy, or falls back to tests/vendor/bats when only
# CHROOT is set; infra/scripts/install-ci-tools.sh fills the host location.
if [[ -n ${BATS_LIB_DEST:-} ]]; then
	BATS_LIB_PATH=$BATS_LIB_DEST
elif [[ -n ${CHROOT:-} ]]; then
	BATS_LIB_PATH=$repo_root/tests/vendor/bats
else
	BATS_LIB_PATH=${XDG_DATA_HOME:-$HOME/.local/share}/bats
fi
export BATS_LIB_PATH
bats_load_library bats-support
bats_load_library bats-assert

# The suites exercise scripts that expect the checkout as their cwd.
cd "$repo_root" || return 1
