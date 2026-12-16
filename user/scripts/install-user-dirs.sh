#!/bin/sh
# Install the XDG user dirs every machine gets: the two ~/.config files and the
# directories they name. Runs as the pre-dotfiles hook, before the apply links
# the files.
#
# xdg-user-dirs writes those files itself, and on Fedora its defaults also add
# Desktop, Templates, Public, and Projects. A machine that has logged into a
# desktop session holds regular files there already, and the apply refuses to
# replace a file it does not own, so the checkout takes both: a copy that is not
# this checkout's own link is the package's, and goes.
#
# user-dirs.conf turns the login service off, and a headless machine never runs
# it, so the directories are created here from the same declarative list.
#
# ~/Repos is a plain directory on every machine, including the one that mounts a
# machine-owned workspace at /srv/git; that tree is the machine's, not the
# operator's clone root. A link an earlier bootstrap left behind is not removed
# here: the operator migrates the tree first, then removes the link.
#
# ~/Sync only exists on the Linux desktop: it is the Syncthing file plane, which
# the server does not expose to the account and the work Mac does not run. The
# common user-dirs file still declares the path, so `xdg-user-dir SYNC` answers
# on a desktop that has it. It holds the notes and vault, and the agent is a
# separate user with no access to the owner's home, so the directory is 700.
#
# The Linux desktop also gets Luciole's sidebar: its places are the GTK bookmark
# file, not a list of dirs the app derives itself. Trash is a real Trash place
# there; the XDG trash gets no ~/Trash symlink beside the user dirs.
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
confdir=${XDG_CONFIG_HOME:-$HOME/.config}
src=$root/common/.config
envs=${DOTFILES_ENVS:-${MISE_ENV:-}}
log() { printf 'install-user-dirs: %s\n' "$*" >&2; }

# One "URI label" line per place; the label may hold spaces.
bookmark_place() { # dir label
    printf 'file://%s %s\n' "$1" "$2"
}

bookmark_place_declared() { # name label
    case " $names " in
        *" $1 "*) eval "bookmark_dir=\${$1-}"
            bookmark_place "${bookmark_dir-}" "$2" ;;
    esac
}

# Luciole's sidebar is the GTK bookmark list: one URI and a space-separated
# label per line, in a file the app rewrites in place. Rewrite the managed
# places every run, then keep whatever the operator added, minus the lines this
# seed used to write itself (an old Desktop or Music, or a moved dir).
seed_luciole_bookmarks() {
    bookmarks=$confdir/gtk-3.0/bookmarks
    if [ -L "$bookmarks" ]; then
        log "$bookmarks is a symlink; leaving it alone"
        return 0
    fi
    mkdir -p "${bookmarks%/*}"
    tmp=$(mktemp "$bookmarks.XXXXXX")
    {
        bookmark_place "$HOME" Home
        bookmark_place_declared XDG_DOCUMENTS_DIR Documents
        bookmark_place_declared XDG_DOWNLOAD_DIR Downloads
        bookmark_place_declared XDG_PICTURES_DIR Pictures
        bookmark_place_declared XDG_REPOS_DIR Repos
        bookmark_place_declared XDG_SYNC_DIR Sync
        printf 'trash:/// Trash\n'
        if [ -f "$bookmarks" ]; then
            while IFS= read -r line; do
                [ -n "$line" ] || continue
                uri=${line%% *}
                label=Unnamed
                [ "$uri" != "$line" ] && label=${line#"$uri "}
                case $uri in
                    "file://$HOME"|trash:///) continue ;;
                esac
                case " $names " in
                    *" XDG_${label}_DIR "*) continue ;;
                esac
                # A declared dir is written above with the label the seed chose;
                # Luciole may have renamed it, and that rename is the operator's.
                case $uri in
                    "file://${XDG_DOCUMENTS_DIR-}"|"file://${XDG_DOWNLOAD_DIR-}"|\
"file://${XDG_PICTURES_DIR-}"|"file://${XDG_REPOS_DIR-}"|\
"file://${XDG_SYNC_DIR-}") continue ;;
                esac
                printf '%s\n' "$line"
            done <"$bookmarks"
        fi
    } >"$tmp"
    mv -- "$tmp" "$bookmarks"
}

sync=false
case ",$envs," in
    *,desktop-linux,*) sync=true ;;
esac

for name in user-dirs.dirs user-dirs.conf; do
    dest=$confdir/$name
    if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src/$name" ]; then
        continue
    fi
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        rm -f -- "$dest"
        log "replaced the copy at $dest"
    fi
done

# The names first: sourcing is what expands the values' "$HOME".
names=$(sed -n 's/^\(XDG_[A-Z][A-Z0-9_]*_DIR\)=.*/\1/p' "$src/user-dirs.dirs" | tr '\n' ' ')
# shellcheck source=/dev/null
. "$src/user-dirs.dirs"

for name in $names; do
    eval "dir=\${$name:-}"
    [ "$name" = XDG_SYNC_DIR ] && [ "$sync" = false ] && continue
    if [ -n "$dir" ] && [ ! -L "$dir" ]; then
        if [ "$name" = XDG_SYNC_DIR ]; then
            (umask 077 && mkdir -p "$dir")
            chmod 700 "$dir"
        else
            mkdir -p "$dir"
        fi
    fi
done

if [ "$sync" = true ]; then
    seed_luciole_bookmarks
fi

# The OpenCode client stores the owner's sessions, state and cache here. The
# agent is a separate user with only ~/Documents shared, so these three
# directories are 700 and the client inherits umask 077.
(
    umask 077
    for dir in "$HOME/.local/share/opencode" "$HOME/.local/state/opencode" \
        "$HOME/.cache/opencode"; do
        mkdir -p "$dir"
        chmod 700 "$dir"
    done
)

if [ -L "$HOME/Repos" ]; then
    log "$HOME/Repos is a symlink (~/Repos); migrate the tree it names, then remove the link"
fi
if [ -L "$HOME/Sync" ]; then
    log "$HOME/Sync is a symlink (~/Sync); remove it once the file plane is migrated"
fi
