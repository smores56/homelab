#!/bin/sh
# The `bootstrap` task: what mise does not manage declaratively. Runs after the
# tools on every `mise bootstrap`, so every step is safe to repeat.
set -eu

log() { printf 'bootstrap: %s\n' "$*" >&2; }

file_digest() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

# A fresh machine's caller has neither ~/.local/bin (mise) nor the shims (gh,
# for decrypt-secrets.sh) on PATH.
PATH=$HOME/.local/bin:${XDG_DATA_HOME:-$HOME/.local/share}/mise/shims:$PATH
export PATH

# The checkout this script lives in.
repo_root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)

# The live ~/.ssh modes are dotfile permissions entries. This repairs the
# checkout's own configs, because apply never follows a link to its source.
tighten_checkout_ssh() {
    # Git checks these out 0644, and ssh refuses a group/other-readable config.
    chmod 600 "$repo_root/personal/.ssh/config" "$repo_root/personal/.ssh/smortress.conf" 2>/dev/null || true
    return 0
}

# The setup screen's "Copy Zellij to a Permanent Folder" leaves a regular file
# in ~/.local/bin. The image owns /usr/bin/zellij on Linux and mise does on
# macOS, so a copy only shadows them; keep it when neither exists, and never
# remove a symlink (mise's shim or the dotfiles checkout own those).
remove_zellij_copy() {
    f=$HOME/.local/bin/zellij
    [ -f "$f" ] && [ ! -L "$f" ] || return 0
    [ -x /usr/bin/zellij ] || [ -d "$HOME/Applications/Zellij.app" ] || return 0
    rm -f "$f"
    log "removed the setup screen's zellij copy from ~/.local/bin"
}

# The systemd timers `start` installs run `for-each-repo` over the registered
# list, so registration below keeps the repos current and `start` only has work
# when the units are gone or git itself moved. SMORES_REPOS_ROOT lets the tests
# name a throwaway root instead of the machine's.
maintenance_scheduled() {
    [ "$(cat "${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/git-maintenance.version" 2>/dev/null)" = "$(git --version)" ] || return 1
    case $(uname -s) in
        Linux)
            command -v systemctl >/dev/null 2>&1 || return 1
            [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/git-maintenance@.service" ] || return 1
            # is-enabled passes when any of its units is enabled, so each timer is
            # its own question: a half-installed scheduler must be repaired.
            for timer in hourly daily weekly; do
                systemctl --user is-enabled --quiet "git-maintenance@$timer.timer" 2>/dev/null || return 1
            done
            ;;
        Darwin)
            # The plists are the schedule; the labels say whether launchd runs
            # them. Each one is its own question, as on Linux.
            for freq in hourly daily weekly; do
                [ -f "$HOME/Library/LaunchAgents/org.git-scm.git.$freq.plist" ] || return 1
                launchctl print "gui/$(id -u)/org.git-scm.git.$freq" >/dev/null 2>&1 || return 1
            done
            ;;
        *) return 1 ;;
    esac
}

# register_checkout <physical dir>: first is the checkout the scheduler starts from.
register_checkout() {
    GIT_CONFIG_GLOBAL=$local_cfg git -C "$1" maintenance register 2>/dev/null \
        || log "could not register $1 for git maintenance"
    first=${first:-$1}
}

# Every checkout under the machine's repos root; a host without one has none.
register_repos_root() {
    root=${SMORES_REPOS_ROOT:-$(git config --get smores.reposRoot 2>/dev/null || true)}
    # A lane may write ~/ for its root; git config hands it back verbatim.
    case $root in "~") root=$HOME ;; "~"/*) root=$HOME${root#\~} ;; esac
    if [ -z "$root" ] || [ ! -d "$root" ]; then
        return 0
    fi
    root_phys=$(cd "$root" 2>/dev/null && pwd -P) || return 0
    depth=${SMORES_REPOS_DEPTH:-$(git config --get smores.reposDepth 2>/dev/null || true)}
    # Personal clones are <host>/<owner>/<repo>; the work Mac keeps its flat.
    # The hook accepts the same 1..4; a layout outside that is a code change.
    case ${depth:-3} in
        1) set -- "$root"/*/ ;;
        2) set -- "$root"/*/*/ ;;
        3) set -- "$root"/*/*/*/ ;;
        4) set -- "$root"/*/*/*/*/ ;;
        *)
            log "smores.reposDepth '$depth' names no layout; skipping maintenance registration"
            return 0 ;;
    esac
    for dir do
        dir=${dir%/}
        [ -d "$dir/.git" ] || continue
        # A symlinked child must not smuggle in a checkout from outside the root.
        physical=$(cd "$dir" 2>/dev/null && pwd -P) || continue
        case $physical/ in "$root_phys"/*) ;; *) continue ;; esac
        register_checkout "$physical"
    done
}

# Background maintenance is per-user state: git's scheduler plus a registration
# for every checkout. Registration is idempotent, so a re-run only adds clones
# that appeared since the last bootstrap.
register_git_maintenance() {
    # The global config is a symlink into the checkout; register into the
    # untracked include so a write never dirties the dotfiles repository.
    local_cfg=$HOME/.config/git/local.inc
    mkdir -p "${local_cfg%/*}" 2>/dev/null || return 0
    [ -e "$local_cfg" ] || : >"$local_cfg" 2>/dev/null || return 0
    # Prefetch rewrites every destination into refs/prefetch/, so it warms objects
    # and never moves origin/*; the bootstrap timer or agent is that leg, and a
    # second hourly network pass would only duplicate it. A host that did not
    # get one keeps prefetch: losing both legs is worse than duplicating.
    if [ -f "$HOME/.config/systemd/user/dev.mise.git-fetch-timer.timer" ] \
        || [ -f "$HOME/Library/LaunchAgents/dev.mise.git-fetch.plist" ]; then
        git config --file "$local_cfg" maintenance.prefetch.enabled false 2>/dev/null \
            || log "could not disable the scheduled prefetch in $local_cfg"
    fi
    first=
    # The user tree is a subdirectory of the monorepo checkout, so the
    # registration is the repository root, not this directory. A legacy
    # standalone checkout has its own .git and is registered at its root.
    if [ -e "$repo_root/.git" ]; then
        own=$(cd "$repo_root" 2>/dev/null && pwd -P) && register_checkout "$own"
    elif own=$(git -C "$repo_root" rev-parse --show-toplevel 2>/dev/null); then
        own=$(cd "$own" 2>/dev/null && pwd -P) && register_checkout "$own"
    fi
    register_repos_root
    [ -n "$first" ] || return 0
    maintenance_scheduled && return 0
    # Start from a real checkout: start writes that repository's local config and
    # the systemd/launchd units. A host with no user bus must not fail bootstrap.
    if GIT_CONFIG_GLOBAL=$local_cfg git -C "$first" maintenance start --scheduler=auto 2>/dev/null; then
        # The version is part of the stamp because a git upgrade rewrites the
        # units; a failed start must not latch, so only a success stamps.
        version_file=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/git-maintenance.version
        mkdir -p "${version_file%/*}" 2>/dev/null || true
        printf '%s\n' "$(git --version)" >"$version_file.new" 2>/dev/null \
            && mv -f "$version_file.new" "$version_file" 2>/dev/null || true
    else
        log "could not start the git maintenance scheduler; run it once by hand"
    fi
    return 0
}

# The terminal face is the upstream Nerd Font build of Cascadia Code
# (CaskaydiaCove), so the repository vendors no TTFs. The release is pinned by
# version and digest; only the mono faces a terminal uses are extracted, with
# SemiBold for the terminal's heavier default weight.
install_cascadia_nerd_font() {
    version=3.5.1
    digest=ae598e9401e2846aa3ee364513715de0490b844a4b54f0768991f45f23aa8369
    url=https://github.com/ryanoasis/nerd-fonts/releases/download/v$version/CascadiaCode.tar.xz
    case $(uname -s) in
        Darwin) dir=$HOME/Library/Fonts ;;
        *) dir=$HOME/.local/share/fonts ;;
    esac
    state=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles/CaskaydiaCoveNerdFont.version
    faces=
    for style in Regular Italic SemiBold SemiBoldItalic Bold BoldItalic; do
        faces="$faces CaskaydiaCoveNerdFontMono-$style.ttf"
    done
    missing=
    for face in $faces; do
        [ -f "$dir/$face" ] || missing=1
    done
    if [ "$(cat "$state" 2>/dev/null)" = "$version" ] && [ -z "$missing" ]; then
        return 0
    fi
    log "installing CaskaydiaCove Nerd Font $version"
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/cascadia-nerd.XXXXXX") || return 1
    if ! curl -fsSL --retry 3 -o "$tmp/CascadiaCode.tar.xz" "$url"; then
        log "could not download CaskaydiaCove Nerd Font"
        rm -rf "$tmp"
        return 1
    fi
    if [ "$(file_digest "$tmp/CascadiaCode.tar.xz")" != "$digest" ]; then
        log "CaskaydiaCove Nerd Font checksum mismatch; leaving the old files alone"
        rm -rf "$tmp"
        return 1
    fi
    if ! tar -xJf "$tmp/CascadiaCode.tar.xz" -C "$tmp" $faces; then
        log "could not extract CaskaydiaCove Nerd Font"
        rm -rf "$tmp"
        return 1
    fi
    mkdir -p "$dir"
    # Earlier terminal faces; remove them so a stale family cannot win a match.
    for old in GoogleSansCode-MONO-VF.ttf GoogleSansCode-Italic-MONO-VF.ttf IosevkaTerm-Regular.ttf \
        GoogleSansCodeNerdFontMono-Regular.ttf GoogleSansCodeNerdFontMono-Italic.ttf \
        GoogleSansCodeNerdFontMono-Bold.ttf GoogleSansCodeNerdFontMono-BoldItalic.ttf; do
        rm -f "$dir/$old"
    done
    rm -f "${state%/*}/GoogleSansCodeNerdFont.version"
    for face in $faces; do
        if ! install -m 0644 "$tmp/$face" "$dir/$face"; then
            rm -rf "$tmp"
            return 1
        fi
    done
    rm -rf "$tmp"
    mkdir -p "${state%/*}"
    printf '%s\n' "$version" >"$state"
    if [ "$(uname -s)" = Linux ] && command -v fc-cache >/dev/null 2>&1; then
        fc-cache -f >/dev/null 2>&1 || true
    fi
}

# CaskaydiaCove Nerd Font carries no emoji, so the terminal falls back to
# Noto Color Emoji for them. One 10 MB file is too big to keep in the repo, so
# fetch it here; the digest is the pin, and a mismatched download is discarded.
install_noto_color_emoji() {
    digest=15671215ab769fdc7162a045d56fd7d7e477c51b04e6b3c761d914d8fdd6cc44
    url=https://raw.githubusercontent.com/googlefonts/noto-emoji/99701e07d3d1fe1bdbcdb14964547f0fd592966f/2D/fonts/NotoColorEmoji.ttf
    case $(uname -s) in
        Darwin) dir=$HOME/Library/Fonts ;;
        *) dir=$HOME/.local/share/fonts ;;
    esac
    dest=$dir/NotoColorEmoji.ttf
    if [ -f "$dest" ] && [ "$(file_digest "$dest")" = "$digest" ]; then
        return 0
    fi
    log "installing Noto Color Emoji"
    mkdir -p "$dir"
    rm -f "$dest.new"
    if ! curl -fsSL --retry 3 -o "$dest.new" "$url"; then
        log "could not download Noto Color Emoji"
        rm -f "$dest.new"
        return 1
    fi
    if [ "$(file_digest "$dest.new")" != "$digest" ]; then
        log "Noto Color Emoji checksum mismatch; leaving the old file alone"
        rm -f "$dest.new"
        return 1
    fi
    mv -f "$dest.new" "$dest"
    if [ "$(uname -s)" = Linux ] && command -v fc-cache >/dev/null 2>&1; then
        fc-cache -f >/dev/null 2>&1 || true
    fi
}

tighten_checkout_ssh
remove_zellij_copy || log "could not remove the setup screen's zellij copy"
# No identity at all is decrypt-secrets' exit 0; an identity that cannot decrypt
# fails the run at the end, so the final hook keeps "bootstrap needed" set.
secrets_failed=
sh "$(dirname "$0")/decrypt-secrets.sh" || {
    secrets_failed=1
    log "secrets refresh failed; run scripts/decrypt-secrets.sh by hand to see why"
}
register_git_maintenance
if [ "$(uname -s)" = Linux ] && command -v systemctl >/dev/null 2>&1; then
    # The units step runs before tools and this task; start the timers and the
    # detector now that their programs exist. A host without desktop-linux has
    # no detector unit.
    for unit in dev.mise.git-fetch-timer.timer dev.mise.wallpapers-timer.timer \
        dev.mise.flatpak-update-timer.timer; do
        if [ -f "$HOME/.config/systemd/user/$unit" ]; then
            systemctl --user start "$unit" 2>/dev/null \
                || log "could not start $unit"
        fi
    done
    if systemctl --user is-enabled --quiet dev.mise.yubikey-touch-detector.service 2>/dev/null; then
        systemctl --user start dev.mise.yubikey-touch-detector.service 2>/dev/null \
            || log "could not start the YubiKey touch notifier; touch prompts will not notify"
    fi
fi
install_cascadia_nerd_font \
    || log "the terminal font is missing; run scripts/bootstrap-task.sh by hand to see why"
install_noto_color_emoji \
    || log "terminal emoji will not render; run scripts/bootstrap-task.sh by hand to see why"
sh "$(dirname "$0")/install-bats-libs.sh" \
    || log "the gate's bats libraries are missing; run scripts/install-bats-libs.sh"
if [ "$(uname -s)" = Linux ]; then
    # After the agent: a no-op until the socket is bound, and it loads a handle
    # enrolled since the last bootstrap.
    sh "$(dirname "$0")/add-sudo-credential.sh"
    # The image pins what may sudo; a handle it does not pin is a touch that
    # falls through to the password, and a pin no handle here answers stays
    # authorized.
    sh "$(dirname "$0")/check-sudo-pins.sh" \
        || log "the sudo pin check needs attention; see the lines above"
fi
# Last, and fatal: mise bootstrap exits 0 with dotfiles left unapplied. The
# --json probe keeps a clean run silent; only drift prints the table.
mise dot status --missing --json >/dev/null 2>&1 || {
    mise dot status --missing >&2
    exit 1
}
[ -z "$secrets_failed" ] || exit 1
