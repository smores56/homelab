#!/bin/sh
# Link agent skills into one directory per agent. The CLI and most skills live
# in smores56/ai-sdlc; the dotfiles carry the machine-specific ones. Both are
# merged as per-skill links: ~/.agents/skills is every machine's, while
# ~/.claude/skills belongs to the work profile alone (Claude Code runs only
# there), so the selected dotfile groups decide the dotfiles side.
#
# The checkout is optional on a fresh machine: without it the dotfiles skills
# still link and the script says where to clone the rest, so a bootstrap does
# not fail on a repository the user has not needed yet.
set -eu

if [ -z "${SDLC_CHECKOUT:-}" ] && [ -r "$HOME/.config/shell/env.sh" ]; then
    # The shell env owns the per-machine path (the work Mac overrides it).
    # shellcheck source=/dev/null
    . "$HOME/.config/shell/env.sh"
fi
checkout=${SDLC_CHECKOUT:-$HOME/Repos/github.com/smores56/ai-sdlc}
dotfiles_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)

# The groups whose .agents/skills directories this machine selects. MISE_ENV is
# the environment set; a direct run falls back to the machine's saved groups.
groups=${MISE_ENV-}
if [ -z "$groups" ]; then
    cfg=${XDG_CONFIG_HOME:-$HOME/.config}/mise/config.local.toml
    [ -r "$cfg" ] && groups=$(sed -n 's/^dotfile_groups *= *\[\(.*\)\]/\1/p' "$cfg" | tr -d ' "')
fi
groups=$(printf '%s' "$groups" | tr ',' ' ')

claude=false
case ",$(printf '%s' "$groups" | tr ' ' ',')," in
    *,work,*) claude=true ;;
esac

link_skill() { # link_skill <source> <dest>: a symlink, never replacing a real dir
    name=${1##*/}
    if [ -e "$2/$name" ] && [ ! -L "$2/$name" ]; then
        printf 'link-sdlc-skills: %s/%s is not a link; leaving it\n' "$2" "$name" >&2
        return 0
    fi
    ln -sfn "$1" "$2/$name"
}

link_skills() { # link_skills <dest>: rebuild the links this script owns
    dest=$1
    if [ -L "$dest" ]; then
        target=$(readlink "$dest")
        if [ "$target" = "$checkout/skills" ]; then
            rm -f "$dest"
        else
            printf 'link-sdlc-skills: %s links to %s; remove it and re-run\n' "$dest" "$target" >&2
            return 1
        fi
    fi
    if [ -e "$dest" ] && [ ! -d "$dest" ]; then
        printf 'link-sdlc-skills: %s is not a directory\n' "$dest" >&2
        return 1
    fi
    install -d "$dest"

    # Drop the links this script owns before rebuilding, so a source that is
    # gone or no longer selected does not leave a stale skill behind. A real
    # directory or an unmanaged symlink stays.
    for link in "$dest"/*; do
        [ -L "$link" ] || continue
        target=$(readlink "$link")
        case $target in
            "$checkout/skills"/* | "$dotfiles_root"/*/.agents/skills/*) rm -f "$link" ;;
        esac
    done

    if [ -d "$checkout/skills" ]; then
        for skill in "$checkout/skills"/*; do
            [ -d "$skill" ] || continue
            link_skill "$skill" "$dest"
        done
    fi
    for group in common $groups; do
        case $group in
            common | personal | work | desktop-linux | desktop-macos) ;;
            *) continue ;;
        esac
        source=$dotfiles_root/$group/.agents/skills
        [ -d "$source" ] || continue
        for skill in "$source"/*; do
            [ -d "$skill" ] || continue
            link_skill "$skill" "$dest"
        done
    done
}

install -d "$HOME/.agents"
link_skills "$HOME/.agents/skills" || exit 1
if $claude; then
    install -d "$HOME/.claude"
    link_skills "$HOME/.claude/skills" || exit 1
fi

if [ ! -d "$checkout/skills" ]; then
    printf 'link-sdlc-skills: %s/skills is missing; run gc smores56/ai-sdlc\n' "$checkout" >&2
fi
