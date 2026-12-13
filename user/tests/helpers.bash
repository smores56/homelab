# shellcheck shell=bash
# Sourced by every .bats file: the checkout fixtures are built around, the
# pinned assertion libraries, and the git hook environment.

# `load` may hand over a bare name, so fall back to the test's own dir.
helpers_dir=$(dirname -- "${BASH_SOURCE[0]}")
case $helpers_dir in /*) ;; *) helpers_dir=$BATS_TEST_DIRNAME ;; esac
# shellcheck disable=SC2034 # the suites read it
dotfiles_root=$(CDPATH='' cd -- "$helpers_dir/.." && pwd -P)

# bats searches only $BATS_LIB_PATH, which defaults to /usr/lib/bats: no root
# here, and the same path on macOS. scripts/install-bats-libs.sh fills it.
# Assigned, never appended: an inherited entry could shadow the pinned library.
BATS_LIB_PATH=${XDG_DATA_HOME:-$HOME/.local/share}/bats
export BATS_LIB_PATH
bats_load_library bats-support
bats_load_library bats-assert

# run --separate-stderr is load-bearing: assert_silent checks both streams.
bats_require_minimum_version 1.5.0
assert_silent() {
    # shellcheck disable=SC2154 # bats sets both from the last `run`
    assert_equal "$output$stderr" ""
}

# checkout_copy <dir> [<envs>]: this tree as a machine's checkout, so the mise
# link, and the selection written through it, belong to the copy and not to the
# tree. With <envs> it saves that set and its dotfile groups the way a machine
# does; "base" saves only the groups every machine has, and no argument saves
# nothing.
checkout_copy() {
    local item status=0
    mkdir -p "$1"
    for item in "$dotfiles_root"/* "$dotfiles_root"/.[!.]*; do
        # The bar controller crate is built and released on its own; its target
        # directory can be gigabytes and no dotfile fixture reads it.
        case ${item##*/} in .git | .worktrees | zellij-bar-controller) continue ;; esac
        cp -a "$item" "$1/"
    done
    # The checkout's own machine layer is state, not fixture content: copying it
    # would make every fixture look already configured, and a saved environment
    # set would make --save write that machine's groups for this fixture's set.
    rm -f "$1/global/config.local.toml" "$1/global/miserc.local.toml"
    case ${2-} in
        '') ;;
        base) printf '[bootstrap]\ndotfile_groups = ["common"]\n' >"$1/global/config.local.toml" ;;
        *)
            DOTFILES_ENVS=$2 MISE_CONFIG_DIR=$1/global sh "$1/scripts/detect-envs.sh" --save || status=$?
            [ "$status" -eq 3 ] || return 1
            ;;
    esac
}

# link_checkout <home> <checkout>: what `mise bootstrap --config-dir global` does.
link_checkout() {
    mkdir -p "$1/.config"
    [ -e "$1/.config/mise" ] || ln -s "$2/global" "$1/.config/mise"
}

# A git hook exports GIT_DIR and friends; a test that makes a fixture
# repository would otherwise commit into the invoking checkout.
# shellcheck source=hook-env-lib.bash
. "$helpers_dir/hook-env-lib.bash"
