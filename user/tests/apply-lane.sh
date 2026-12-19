#!/bin/sh
# Applies one environment set into $HOME the way a machine does, and checks the
# result. Host packages and the login shell are skipped: neither belongs to a
# throwaway HOME.
#
# usage: apply-lane.sh <desktop-linux,personal|desktop-macos,work> [mise binary]
set -eu

env_set=${1:?usage: apply-lane.sh <env set> [mise]}
mise=${2:-mise}
case $mise in
    */*) ;;
    *) mise=$(command -v "$mise") ;;
esac
root=$(cd -- "$(dirname -- "$0")/.." && pwd)

# A machine keeps mise in ~/.local/bin, which the bootstrap task puts on PATH;
# mirror that here so the task can find it.
mkdir -p "$HOME/.local/bin"
[ "$mise" = "$HOME/.local/bin/mise" ] || cp "$mise" "$HOME/.local/bin/mise"
mise=$HOME/.local/bin/mise
PATH=$HOME/.local/bin:$PATH
export PATH

MISE_YES=1
MISE_TRUSTED_CONFIG_PATHS=$root
export MISE_YES MISE_TRUSTED_CONFIG_PATHS

fail() { printf 'apply-lane: %s\n' "$*" >&2; exit 1; }

# The sdlc CLI and skills live in smores56/ai-sdlc, not this checkout. Give
# the bootstrap a fixture checkout so the post-dotfiles linker has a target.
sdlc_checkout=$HOME/ci-ai-sdlc
mkdir -p "$sdlc_checkout/skills/sdlc"
printf '%s\n' '---' 'name: sdlc' '---' >"$sdlc_checkout/skills/sdlc/SKILL.md"
printf '%s\n' 'import sys' 'print("ok")' >"$sdlc_checkout/sdlc_commands.py"
SDLC_CHECKOUT=$sdlc_checkout
export SDLC_CHECKOUT

case $env_set in
    *personal*) email=sam@sammohr.dev ;;
    *work*) email=smohr@blitzy.com ;;
    *) fail "unknown environment set $env_set" ;;
esac

# Clone the checkout the way a machine bootstraps, so `--config-dir` links the
# global config from a checkout mise owns. The CI checkout can be a PR merge
# commit, which is not advertised as a ref, so name it on a local branch first.
source=$HOME/ci-source
from_dir=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles
MISE_TRUSTED_CONFIG_PATHS=$root:$from_dir
export MISE_TRUSTED_CONFIG_PATHS
rm -rf "$source"
cp -a "$root" "$source"
# A monorepo checkout is a subtree of a git repository, so the copied user/
# domain carries no .git of its own; make the fixture a checkout either way so
# the bootstrap's named ref exists.
if ! git -C "$source" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$source" init -q
    git -C "$source" add -A
    git -C "$source" -c user.name=ci -c user.email=ci@example.invalid commit -qm ci
fi
git -C "$source" checkout -q -B ci-apply

# Two passes, the order install-mise.sh runs: the first clones without linking,
# because linking makes mise load the dotfiles config, which a machine with no
# group selection cannot do. The selection is saved into the checkout between
# the passes, then the second pass links it and everything applies through it.
"$mise" bootstrap --from "file://$source?ref=ci-apply" --from-dir "$from_dir" \
    --only files --yes
status=0
MISE_CONFIG_DIR=$from_dir/global DOTFILES_ENVS=$env_set \
    sh "$from_dir/scripts/detect-envs.sh" --save || status=$?
[ "$status" -eq 3 ] || fail "detect-envs.sh --save exited $status, not 3"
[ "$(git -C "$from_dir" rev-parse --abbrev-ref HEAD)" = ci-apply ] \
    || fail "the checkout did not take the named ref"
"$mise" bootstrap --from "file://$source?ref=ci-apply" --from-dir "$from_dir" \
    --config-dir global --only files --yes
# A machine's checkout is group-writable (umask 002); git keeps only the
# executable bit, so a fresh clone would hide a copy entry that forgot
# `permissions`. Make the applied sources match the live tree so the mode
# assertions below fail when the installed mode comes from the source.
chmod -R g+rwX "$from_dir"
find "$from_dir" -type d -exec chmod g+s {} +
"$mise" bootstrap -E "$env_set" --skip packages,user --yes
# From the home directory, as a machine runs it: the checkout is not the cwd.
(cd "$HOME" && "$mise" -E "$env_set" dot status)

link() { [ -L "$1" ] || fail "$1 is not a link into the checkout"; }
present() { [ -f "$1" ] || fail "$1 is missing"; }
absent() { [ ! -e "$1" ] || fail "$1 should not exist"; }
mode_of() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
regular() { [ -f "$1" ] && [ ! -L "$1" ] || fail "$1 is not a regular file"; }
mode_is() {
    regular "$1"
    [ "$(mode_of "$1")" = "$2" ] || fail "$1 is mode $(mode_of "$1"), not $2"
}

# The owner's launchers and shared config are installed copies with fixed
# modes; a link would keep the owner's checkout live.
mode_is "$HOME/.config/opencode/opencode.json" 644
mode_is "$HOME/.config/opencode/cli.json" 644
mode_is "$HOME/.config/opencode/AGENTS.md" 644
mode_is "$HOME/.config/opencode/plugins/session-bridge/index.ts" 644
mode_is "$HOME/.config/opencode/plugins/idle-compact/index.ts" 644

link "$HOME/.config/fish/conf.d/90-config.fish"
present "$HOME/.config/fish/config.fish"
grep -q 'mise activate fish' "$HOME/.config/fish/config.fish" \
    || fail "config.fish does not activate mise"
link "$HOME/.config/mitos/config.toml"
present "$HOME/.config/mimeapps.list"
present "$HOME/.local/share/applications/dev.zellij.Zellij.desktop"
link "$HOME/.local/bin/sdlc"
present "$HOME/.agents/skills/sdlc/SKILL.md"
case $env_set in *work*) present "$HOME/.claude/skills/sdlc/SKILL.md" ;; esac
case $env_set in
    *personal*)
        mode_is "$HOME/.local/bin/opencode" 755
        mode_is "$HOME/.local/bin/opencode-local" 755
        mode_is "$HOME/.local/bin/opencode-assistant" 755
        ;;
esac
case $env_set in
    *desktop-linux*)
        mode_is "$HOME/.local/bin/opencode-dev" 755
        mode_is "$HOME/.local/bin/opencode-dev-seed" 755
        mode_is "$HOME/.local/bin/umbriel-move" 755
        mode_is "$HOME/.local/bin/umbriel-layout" 755
        [ -x "$HOME/.local/bin/umbriel-focus-or-tab" ] ||
            fail "the Umbriel focus helper was not built"
        mode_is "$HOME/.local/share/applications/ai.opencode.desktop.dev.desktop" 644
        ;;
esac
present "$HOME/.config/git/machine.inc"
[ "$(git config --global --includes --get user.email)" = "$email" ] \
    || fail "the git identity did not render"

case $env_set in
    *personal*) present "$HOME/.config/git/work.inc" ;;
    *work*)
        present "$HOME/.claude/work.md"
        link "$HOME/.claude/CLAUDE.md"
        [ "$(uname -s)" != Darwin ] || present "$HOME/.config/aerospace/aerospace.toml"
        ;;
esac

case $(uname -s) in
    Linux)
        grep -q 'shell/env.sh' "$HOME/.bash_profile" \
            || fail "a bash login does not read the shared env"
        grep -q 'shell/env.sh' "$HOME/.bashrc" \
            || fail "an interactive bash does not read the shared env"
        grep -q 'font-family = CaskaydiaCove Nerd Font Mono' "$HOME/.config/ghostty/config" \
            || fail "the Linux terminal does not use the upstream Nerd Font"
        ;;
    Darwin)
        grep -q 'font-family = CaskaydiaCove Nerd Font Mono' "$HOME/.config/ghostty/config" \
            || fail "the macOS terminal does not use the upstream Nerd Font"
        ;;
esac

# zellij starts fish through its shim, from the lockfile. This lane
# clones the plugins for real, so it is also where the plugins' own behaviour is
# checked: tests/fish.bats runs on staged fixtures and never loads them.
fish=$HOME/.local/share/mise/shims/fish
in_fish() { TERM=xterm-256color "$fish" -i -c "$1" </dev/null; }

in_fish 'string match -q "*/fish-plugins/pure/*" (functions --details fish_prompt)' \
    || fail "pure is not the prompt"
in_fish 'functions -q __async_prompt_fire; and contains -- _pure_prompt_git $async_prompt_functions' \
    || fail "async-prompt does not render pure's git segment"
# The version mise.toml pins.
done_version=$(in_fish 'echo $__done_version' || true)
[ "$done_version" = 1.21.1 ] \
    || fail "done is not 1.21.1 (got ${done_version:-nothing})"
in_fish 'abbr -q e' || fail "the abbreviations do not load"
printf 'apply-lane: %s passed\n' "$env_set"
