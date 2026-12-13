#!/bin/sh
# Print this machine's mise environment set: macOS (desktop-macos) is the work
# laptop, Linux with a graphical session or Flatpak is the personal laptop
# (desktop-linux), other Linux is the personal server (personal).
# DOTFILES_ENVS overrides the inference. --save records the set in
# miserc.local.toml instead, which mise reads before any config so shells and
# shims, which never see -E, load the same mise.<env>.toml files, and the
# dotfile groups that set deploys in config.local.toml; a stale selection there
# is replaced. --save exits 3 when it writes either, so the caller can ask for
# the rerun that applies the set.
# --check <envs> fails unless config.local.toml selects exactly the groups those
# environments deploy: mise applies every declared group when none is selected.
set -eu

checking=
check=
case ${1-} in
    '') save= ;;
    --save) save=1 ;;
    --check)
        [ $# -eq 2 ] || { printf 'usage: %s --check <envs>\n' "$0" >&2; exit 2; }
        save=
        checking=1
        check=$2
        ;;
    *)
        printf 'usage: %s [--save | --check <envs>]\n' "$0" >&2
        exit 2
        ;;
esac

# Each environment with a directory of its own in the checkout is a dotfile group
# of the same name; common is every machine's.
# The inference needs neither, so a bare run works without a HOME.
locate() {
    case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
    root=$(CDPATH='' cd -- "$here/.." && pwd -P)
    config=${MISE_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/mise}
    groups_file=$config/config.local.toml
}

# platform_env <name>: a mise platform environment name, the OS alone or an
# <os>-<arch> spelling. Those names are mise's, so a role environment that
# shadows one would meet a platform file and silently change which tools a
# machine gets.
platform_env() {
    case $1 in
        unix | linux | macos | windows) return 0 ;;
        unix-* | linux-* | macos-* | windows-*) return 0 ;;
    esac
    return 1
}

# known_envs <comma-separated envs>: fail on a name that is neither a group nor a
# mise.<env>.toml, such as one saved before the rename to common, personal,
# desktop-linux and desktop-macos; its machine would otherwise deploy only the
# common group. A platform name fails louder: it never names a role.
known_envs() {
    old_ifs=$IFS
    IFS=,
    # Intentional splitting: the set is a comma-separated list.
    for env in $1; do
        if [ -z "$env" ]; then
            continue
        fi
        if platform_env "$env"; then
            IFS=$old_ifs
            printf 'detect-envs: %s is a reserved platform environment name (unix, linux, macos, windows, or <os>-<arch> such as linux-x64); the role environments are desktop-linux and desktop-macos; run sh %s --save to replace the saved selection\n' \
                "$env" "$root/scripts/detect-envs.sh" >&2
            return 1
        fi
        [ -d "$root/$env" ] || [ -f "$root/global/mise.$env.toml" ] \
            || [ -f "$root/mise.$env.toml" ] || {
            IFS=$old_ifs
            printf 'detect-envs: unknown environment %s (renamed: home to common, identity to personal, desktop to desktop-linux and desktop-macos); run sh %s --save to replace the saved selection\n' \
                "$env" "$root/scripts/detect-envs.sh" >&2
            return 1
        }
    done
    IFS=$old_ifs
}

# groups_for <comma-separated envs>: the groups, comma-separated.
groups_for() {
    out=common
    old_ifs=$IFS
    IFS=,
    # Intentional splitting: the set is a comma-separated list.
    for env in $1; do
        [ -n "$env" ] && [ "$env" != common ] && [ -d "$root/$env" ] && out=$out,$env
    done
    IFS=$old_ifs
    printf '%s\n' "$out"
}

# as_set <comma-separated names>: the same names sorted, so lists compare as sets.
as_set() {
    printf '%s\n' "$1" | tr ',' '\n' | sort -u | paste -sd, -
}

# quoted <comma-separated names>: "a", "b" as a TOML array body.
quoted() {
    printf '%s\n' "$1" | sed 's/,/", "/g; s/^/"/; s/$/"/'
}

# The list in config.local.toml's [bootstrap] table, comma-separated; empty when
# the file or the key is missing. Only a one-line array is read.
current_groups() {
    [ -f "$groups_file" ] || return 0
    awk '
        /^[[:space:]]*\[/ { inb = ($0 ~ /^[[:space:]]*\[bootstrap\][[:space:]]*(#.*)?$/) }
        inb && /^[[:space:]]*dotfile_groups[[:space:]]*=/ { print; exit }
    ' "$groups_file" | sed 's/^[^[]*\[//; s/\].*$//; s/[" ]//g'
}

if [ -n "$checking" ]; then
    locate
    known_envs "$check" || exit 1
    want=$(groups_for "$check")
    have=$(current_groups)
    [ -n "$have" ] && [ "$(as_set "$have")" = "$(as_set "$want")" ] && exit 0
    if [ -z "$have" ]; then
        printf 'detect-envs: %s has no dotfile_groups, so every group would deploy; run sh %s --save\n' \
            "$groups_file" "$root/scripts/detect-envs.sh" >&2
    else
        printf 'detect-envs: %s selects [%s] but the environments need [%s]; run sh %s --save\n' \
            "$groups_file" "$(printf '%s' "$have" | sed 's/,/, /g')" \
            "$(printf '%s' "$want" | sed 's/,/, /g')" "$root/scripts/detect-envs.sh" >&2
    fi
    exit 1
fi

# A configured display manager, a live display, or Flatpak marks a desktop.
# The default target does not: headless cloud images ship graphical.target.
graphical() {
    command -v flatpak >/dev/null 2>&1 && return 0
    [ -n "${DISPLAY-}${WAYLAND_DISPLAY-}" ] && return 0
    command -v systemctl >/dev/null 2>&1 \
        && systemctl is-enabled --quiet display-manager.service 2>/dev/null
}

if [ -n "${DOTFILES_ENVS-}" ]; then
    envs=$DOTFILES_ENVS
else
    case $(uname -s) in
        Darwin)
            envs='desktop-macos,work'
            ;;
        Linux)
            if graphical; then
                envs='desktop-linux,personal'
            else
                envs='personal'
            fi
            ;;
        *)
            printf 'detect-envs: unsupported system %s\n' "$(uname -s)" >&2
            exit 1
            ;;
    esac
fi

if [ -z "$save" ]; then
    printf '%s\n' "$envs"
    exit 0
fi
locate

# The selection is a top-level `env` key. A table of the same name holds
# environment variables, and TOML forbids both, so a file that has one needs the
# other moved out before a selection can be recorded.
selection() {
    awk '
        /^[[:space:]]*\[/ { table = 1 }
        !table && /^[[:space:]]*env[[:space:]]*=/ { print; exit }
    ' "$1" | sed 's/^[^[]*\[//; s/\].*$//; s/[" ]//g'
}

has_env_table() {
    awk '
        /^[[:space:]]*\[\[?[[:space:]]*env([[:space:].]|\])/ { found = 1 }
        END { exit !found }
    ' "$1"
}

# `mise bootstrap --save-env` writes this file; the pre-dotfiles hook reaches a
# bootstrap that skipped it (an --adopt or a hand run), because a machine with no
# selection leaves every env-specific tool as a shim that fails at exec.
file=$config/miserc.local.toml
saved=
if [ -f "$file" ]; then
    saved=$(selection "$file")
    if [ -z "$saved" ] && has_env_table "$file"; then
        printf 'detect-envs: %s has an [env] table; move it to config.local.toml so the selection can be recorded\n' "$file" >&2
        exit 1
    fi
fi

known_envs "$envs" || exit 1

mkdir -p "$config" || exit 1
tmp=
trap 'rm -f "$tmp"' 0 1 2 15
changed=

# The computed set wins over a selection saved earlier: a stale one may name a
# group that no longer exists. The line replaces the old key, or sits above the
# file's own tables, where mise keeps it either way.
if [ "$(as_set "$saved")" != "$(as_set "$envs")" ]; then
    if [ -z "$envs" ]; then
        printf 'detect-envs: the environment set is empty\n' >&2
        exit 1
    fi
    line="env = [$(quoted "$envs")]"
    tmp=$(mktemp "$file.XXXXXX") || exit 1
    {
        if [ -f "$file" ]; then
            awk -v line="$line" '
                !done && !table && /^[[:space:]]*env[[:space:]]*=/ { print line; done = 1; next }
                /^[[:space:]]*\[/ { if (!done) { print line; done = 1 }; table = 1 }
                { print }
                END { if (!done) print line }
            ' "$file"
        else
            printf '%s\n' "$line"
        fi
    } >"$tmp" || exit 1
    mv -f "$tmp" "$file" || exit 1
    tmp=
    saved=$envs
    changed=1
fi

# The groups follow the set that was just saved. A one-line key in [bootstrap]
# is replaced, the rest kept.
if [ "$(as_set "$(current_groups)")" != "$(as_set "$(groups_for "$saved")")" ]; then
    line="dotfile_groups = [$(quoted "$(groups_for "$saved")")]"
    tmp=$(mktemp "$groups_file.XXXXXX") || exit 1
    {
        if [ -f "$groups_file" ]; then
            awk -v line="$line" '
                BEGIN { hdr = 0 }
                /^[[:space:]]*\[/ {
                    inb = ($0 ~ /^[[:space:]]*\[bootstrap\][[:space:]]*(#.*)?$/)
                    print
                    if (inb) { hdr = 1; print line }
                    next
                }
                inb && /^[[:space:]]*dotfile_groups[[:space:]]*=/ { next }
                { print }
                END { if (!hdr) { if (NR > 0) print ""; print "[bootstrap]"; print line } }
            ' "$groups_file"
        else
            printf '[bootstrap]\n%s\n' "$line"
        fi
    } >"$tmp" || exit 1
    mv -f "$tmp" "$groups_file" || exit 1
    tmp=
    changed=1
fi

trap - 0 1 2 15
[ -z "$changed" ] || exit 3
exit 0
