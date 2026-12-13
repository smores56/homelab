#!/bin/sh
# Drop the links a checkout at another path left in mise's dotfile state. mise
# keys its records by group: groups/*.toml is the current one-file-per-group
# layout, and the older top-level files name their source checkout. A moved or
# renamed checkout leaves records naming the same targets as the live entries:
# --prune-dotfiles then deletes the links the live entries own, and the next
# bootstrap recreates them, so every other run undid half the dotfiles. Only
# links another record claims from this checkout, or whose target is a dangling
# symlink or exists nowhere, are dropped; the rest of the record stays, because
# a live file is the handle prune uses to remove a file no entry declares any
# more.
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
state=${XDG_STATE_HOME:-$HOME/.local/state}/mise/dotfiles

log() { printf 'dotfiles-state: %s\n' "$*" >&2; }

[ -d "$state" ] || exit 0

# A state dir with no record from another checkout path is the common case and
# has nothing to prune. One pass settles it; the loop below pays an awk for
# every record, which is the bulk of a bootstrap on a current machine.
set -- "$state"/*.toml "$state"/groups/*.toml

# The checkout a record names: top-level files carry one `source`, and the
# current groups/*.toml carry one `link` per deployed path. A record with
# neither (the targets index, or a target-only file) names no checkout.
record_source() {
    case $1 in
        "$state"/groups/*) awk -F'"' '/^link = "/ { print $2; exit }' "$1" ;;
        *) awk -F'"' '/^source = "/ { print $2; exit }' "$1" ;;
    esac
}

state_from_elsewhere() {  # <state-file>...: any group source outside this checkout
    for file in "$@"; do
        [ -f "$file" ] || continue
        source=$(record_source "$file") || return $?
        case $source in
            ''|"$root"/*) continue ;;
            *) return 0 ;;
        esac
    done
    return 1
}
rc=0
state_from_elsewhere "$@" || rc=$?
case $rc in
    0) ;;          # another checkout's records exist: fall through and prune them
    1) exit 0 ;;   # only this checkout's records: nothing to prune
    *) exit "$rc" ;;  # an unreadable record is not a clean state dir
esac

work=$(mktemp -d) || exit 1
trap 'rm -rf "$work"' EXIT HUP INT TERM

# Every path this checkout deploys, group targets and link targets alike: a
# stale record's links collide with these, and prune deletes the paths it names.
for file in "$@"; do
    [ -f "$file" ] || continue
    source=$(record_source "$file")
    case $source in "$root"/*) ;; *) continue ;; esac
    sed -n 's/^target = "\(.*\)"$/\1/p' "$file" >>"$work/live"
done
[ -s "$work/live" ] || exit 0

# A foreign record's target that is a symlink nothing resolves can never be
# applied again, and it is not a handle either: prune removes files and
# directories, and a dangling link is neither. Left in a higher-priority
# directory it shadows whatever sits below it -- a user unit over the image's
# copy, before the checkout move made it stop resolving.
for file in "$@"; do
    [ -f "$file" ] || continue
    source=$(record_source "$file")
    case $source in
        ''|"$root"/*) continue ;;
    esac
    sed -n 's/^target = "\(.*\)"$/\1/p' "$file" | while IFS= read -r target; do
        if [ -L "$target" ] && [ ! -e "$target" ]; then
            printf '%s\n' "$target"
        fi
    done >>"$work/dangling"
    # A target that exists nowhere cannot be a handle either: prune removes
    # paths, and there is no path left. The foreign record would otherwise
    # outlive every checkout that could apply it.
    sed -n 's/^target = "\(.*\)"$/\1/p' "$file" | while IFS= read -r target; do
        if [ ! -e "$target" ] && [ ! -L "$target" ]; then
            printf '%s\n' "$target"
        fi
    done >>"$work/absent"
done

# drop_twins <file>: print the record without the link blocks whose target a
# live record claims, a moved checkout left dangling, or exists nowhere. Exit 2
# when it holds no such link, 1 when nothing is left of it.
drop_twins() {  # shellcheck disable=SC2016 # awk program, not shell
    awk -v live="$work/live" -v dangling="$work/dangling" -v absent="$work/absent" '
        BEGIN {
            while ((getline t < live) > 0) dead[t] = 1
            while ((getline t < dangling) > 0) dead[t] = 1
            while ((getline t < absent) > 0) dead[t] = 1
        }
        function flush() {
            if (!block) return
            if (dropped) any = 1
            else { kept = 1; out = out buf }
            block = 0; buf = ""; dropped = 0
        }
        /^\[\[(links|paths)\]\]$/ { flush(); block = 1; buf = $0 "\n"; next }
        block {
            buf = buf $0 "\n"
            if ($0 ~ /^target = "/) {
                t = $0
                sub(/^target = "/, "", t)
                sub(/"$/, "", t)
                if (t in dead) dropped = 1
            }
            next
        }
        { header = header $0 "\n" }
        END {
            flush()
            if (!any) exit 2
            if (!kept) exit 1
            printf "%s%s", header, out
        }
    ' "$1"
}

changed=0
for file in "$@"; do
    [ -f "$file" ] || continue
    source=$(record_source "$file")
    case $source in
        ''|"$root"/*) continue ;;
    esac
    rc=0
    drop_twins "$file" >"$work/pruned" || rc=$?
    case $rc in
        0) cp -- "$work/pruned" "$file"; changed=$((changed + 1)) ;;
        1) rm -f -- "$file"; changed=$((changed + 1)) ;;
    esac
done

# The dangling targets are dropped from their records above; the links
# themselves are nobody's to recreate now. A live record claiming the same
# target owns it, so it stays for this checkout to fix.
if [ -s "$work/dangling" ]; then
    while IFS= read -r target; do
        grep -Fxq -- "$target" "$work/live" && continue
        rm -f -- "$target"
    done <"$work/dangling"
fi

[ "$changed" -eq 0 ] || log "updated $changed state file(s) from another checkout path"
