#!/bin/sh
# Record, then retire, the unit and agent names the dotfile groups deployed.
# `record` runs before the dotfiles step prunes the old links (it is safe on the
# unattended `mise dot apply`); `apply` runs only at the end of a full bootstrap.
set -eu

mode=${1:?usage: retire-old-units.sh <record|apply> <checkout>}
checkout=${2:?usage: retire-old-units.sh <record|apply> <checkout>}
state=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles
units=$state/retire-units
agents=$state/retire-agents

ours() { # ours <path>: a link from this or an older dotfiles checkout
    [ -L "$1" ] || return 1
    case $(readlink "$1") in
        "$checkout/"*) return 0 ;;
        */common/.config/systemd/user/*|*/desktop-linux/.config/systemd/user/*) return 0 ;;
        */common/Library/LaunchAgents/dev.sammohr.*) return 0 ;;
    esac
    return 1
}

case $mode in
record)
    mkdir -p "$state"
    for unit in git-fetch.timer git-fetch.service ssh-agent.service \
            wallpapers.timer wallpapers.service yubikey-touch-detector.service; do
        if ours "$HOME/.config/systemd/user/$unit"; then
            printf '%s\n' "$unit" >>"$units"
        fi
    done
    for label in dev.sammohr.git-fetch dev.sammohr.tailscaled dev.sammohr.ssh-agent; do
        if ours "$HOME/Library/LaunchAgents/$label.plist"; then
            printf '%s\n' "$label" >>"$agents"
        fi
    done
    for f in "$units" "$agents"; do
        if [ -f "$f" ]; then sort -u -o "$f" "$f"; fi
    done
    ;;
apply)
    if [ -f "$units" ]; then
        while read -r unit; do
            systemctl --user stop "$unit" 2>/dev/null || true
            systemctl --user disable "$unit" 2>/dev/null || true
            rm -f "$HOME/.config/systemd/user/$unit"
            for link in "$HOME/.config/systemd/user"/*.wants/"$unit"; do
                if [ -L "$link" ]; then rm -f "$link"; fi
            done
        done <"$units"
    fi
    if [ -f "$agents" ]; then
        while read -r label; do
            launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
            rm -f "$HOME/Library/LaunchAgents/$label.plist"
        done <"$agents"
    fi
    rm -f "$units" "$agents"
    ;;
*)
    printf 'usage: %s <record|apply> <checkout>\n' "$0" >&2
    exit 2
    ;;
esac
