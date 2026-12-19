# shellcheck shell=bash
# Throwaway checkout fixtures for the suites that apply dotfiles or bootstrap a
# machine. Loaded beside helpers.bash so the rest of the suites do not copy the
# tree for a helper they never call.
# shellcheck disable=SC2154 # dotfiles_root is tests/helpers.bash's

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
