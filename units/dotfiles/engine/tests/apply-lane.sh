#!/bin/sh
# shellcheck disable=SC2016 # fish expressions are intentionally single-quoted.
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
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../../../.." && pwd)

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

fail() {
  printf 'apply-lane: %s\n' "$*" >&2
  exit 1
}

case $env_set in
  *personal*) email=sam@sammohr.dev ;;
  *work*) email=smohr@blitzy.com ;;
  *) fail "unknown environment set $env_set" ;;
esac

# Clone the dotfiles group inside a minimal checkout the way a machine bootstraps,
# so `--config-dir units/dotfiles/engine/state/global` links the global config from a
# checkout mise owns. The CI checkout can be a PR merge commit, which is not
# advertised as a ref, so name it on a local branch first.
source=$HOME/ci-source
from_dir=${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles
MISE_TRUSTED_CONFIG_PATHS=$root:$from_dir
export MISE_TRUSTED_CONFIG_PATHS
rm -rf "$source"
mkdir -p "$source/units"
cp -a "$root/units/dotfiles" "$source/units/dotfiles"
for host in laptop work; do
  mkdir -p "$source/units/hosts/$host/state"
  cp -a "$root/units/hosts/$host/unit.toml" "$source/units/hosts/$host/unit.toml"
  cp -a "$root/units/hosts/$host/state/dotfiles" "$source/units/hosts/$host/state/dotfiles"
done
printf 'min_version = "2026.12.13"\n' >"$source/mise.toml"
git -C "$source" init -q
git -C "$source" add -A
git -C "$source" -c user.name=ci -c user.email=ci@example.invalid commit -qm ci
git -C "$source" checkout -q -B ci-apply

# Two passes, the order install-mise.sh runs: the first clones without linking,
# because linking makes mise load the dotfiles config. The selection is saved
# into the checkout between the passes, then the second pass links it and the
# env-gated fragments apply the selected profiles through it.
"$mise" bootstrap --from "file://$source?ref=ci-apply" --from-dir "$from_dir" \
  --only files --yes
status=0
MISE_CONFIG_DIR=$from_dir/units/dotfiles/engine/state/global DOTFILES_ENVS=$env_set \
  sh "$from_dir/units/dotfiles/engine/state/scripts/detect-envs.sh" --save || status=$?
[ "$status" -eq 3 ] || fail "detect-envs.sh --save exited $status, not 3"
[ -f "$from_dir/units/dotfiles/engine/state/global/miserc.local.toml" ] ||
  fail "detect-envs.sh did not save the local profile selection"
[ ! -e "$from_dir/units/dotfiles/engine/state/global/config.local.toml" ] ||
  fail "detect-envs.sh wrote a legacy config.local.toml"
[ "$(git -C "$from_dir" rev-parse --abbrev-ref HEAD)" = ci-apply ] ||
  fail "the checkout did not take the named ref"
"$mise" bootstrap --from "file://$source?ref=ci-apply" --from-dir "$from_dir" \
  --config-dir units/dotfiles/engine/state/global --only files --yes
# A machine's checkout is group-writable (umask 002); git keeps only the
# executable bit, so a fresh clone would hide a copy entry that forgot
# `permissions`. Make the applied sources match the live tree so the mode
# assertions below fail when the installed mode comes from the source.
for state in "$from_dir"/units/dotfiles/*/state "$from_dir"/units/hosts/*/state/dotfiles/*; do
  [ -d "$state" ] || continue
  chmod -R g+rwX "$state"
  find "$state" -type d -exec chmod g+s {} +
done
# The saved miserc.local.toml is the machine's selection authority; no -E here.
"$mise" bootstrap --skip packages,user --yes
# From the home directory, as a machine runs it: the checkout is not the cwd.
(cd "$HOME" && "$mise" dot status)

link() { [ -L "$1" ] || fail "$1 is not a link into the checkout"; }
present() { [ -f "$1" ] || fail "$1 is missing"; }
absent() { [ ! -e "$1" ] || fail "$1 should not exist"; }
mode_of() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
regular() { [ -f "$1" ] && [ ! -L "$1" ] || fail "$1 is not a regular file"; }
mode_is() {
  regular "$1"
  [ "$(mode_of "$1")" = "$2" ] || fail "$1 is mode $(mode_of "$1"), not $2"
}
from_dir_phys=$(CDPATH='' cd -- "$from_dir" && pwd -P)
link "$HOME/.config/mise"
mise_global=$(readlink "$HOME/.config/mise")
mise_global_dir=$(CDPATH='' cd -- "$(dirname -- "$mise_global")" 2>/dev/null && pwd -P) ||
  fail "$HOME/.config/mise links to $mise_global, whose directory does not exist"
[ "$mise_global_dir/$(basename -- "$mise_global")" = "$from_dir_phys/units/dotfiles/engine/state/global" ] ||
  fail "$HOME/.config/mise links to $mise_global, not the engine global config"
payload_link() {
  link "$1"
  raw=$(readlink "$1")
  target_dir=$(CDPATH='' cd -- "$(dirname -- "$raw")" 2>/dev/null && pwd -P) ||
    fail "$1 links to $raw, whose directory does not exist"
  target=$target_dir/$(basename -- "$raw")
  case $target in
    "$from_dir_phys"/units/dotfiles/*/state/home/*) ;;
    "$from_dir_phys"/units/hosts/*/state/dotfiles/*/home/*) ;;
    *) fail "$1 links to $raw (resolves to $target), not a profile state/home payload" ;;
  esac
}

# No profile config or lock may be deployed to $HOME: only state/home payloads
# are group roots, and the engine global link owns mise config and locks.
find "$HOME" -type l -exec sh -c '
  for link_path do
    target=$(readlink "$link_path") || exit 1
    target_dir=$(CDPATH="" cd -- "$(dirname -- "$target")" 2>/dev/null && pwd -P) ||
      target_dir=$(dirname -- "$target")
    resolved=$target_dir/$(basename -- "$target")
    case $resolved in
      */units/dotfiles/common/state/*|*/units/dotfiles/personal/state/*|*/units/hosts/laptop/state/dotfiles/*|*/units/hosts/work/state/dotfiles/*)
        case $resolved in
          */units/dotfiles/*/state/home/*|*/units/hosts/*/state/dotfiles/*/home/*) ;;
          *)
            printf "apply-lane: %s links outside profile state/home: %s\n" "$link_path" "$resolved" >&2
            exit 1
            ;;
        esac
        ;;
    esac
  done
' sh {} + || fail "a profile config or lock was deployed to \$HOME"
for profile in common personal work desktop-linux desktop-macos; do
  absent "$HOME/mise.$profile.toml"
done
if find "$HOME" "(" -path "$source" -o -path "$from_dir" ")" -prune -o \
  "(" -type f -o -type l ")" "(" -name 'mise.common.toml' -o -name 'mise.personal.toml' -o -name 'mise.work.toml' -o -name 'mise.desktop-linux.toml' -o -name 'mise.desktop-macos.toml' -o -name 'mise.*.lock' ")" -print | grep -q .; then
  fail "a profile mise config or lock was deployed to \$HOME"
fi

# The owner's launchers and shared config are installed copies with fixed
# modes; a link would keep the owner's checkout live.
mode_is "$HOME/.config/opencode/opencode.json" 644
mode_is "$HOME/.config/opencode/cli.json" 644
mode_is "$HOME/.config/opencode/AGENTS.md" 644
mode_is "$HOME/.config/opencode/plugins/idle-compact/index.ts" 644
for relative in \
  plugin.toml init.ts index.ts rpc.ts \
  lib/activity.ts lib/context.ts lib/relay.ts lib/runtime.ts lib/state.ts lib/tools.ts; do
  mode_is "$HOME/.config/opencode/plugins/one-coordinator/$relative" 644
done

payload_link "$HOME/.config/fish/conf.d/90-config.fish"
present "$HOME/.config/fish/config.fish"
present "$HOME/.agents/skills/sdlc/SKILL.md"
present "$HOME/.agents/skills/research/SKILL.md"
grep -q 'mise activate fish' "$HOME/.config/fish/config.fish" ||
  fail "config.fish does not activate mise"
payload_link "$HOME/.config/mitos/config.toml"
payload_link "$HOME/.local/bin/sdlc"
present "$HOME/.local/bin/wallpapers"
case $env_set in *work*) present "$HOME/.agents/skills/claude-bg/SKILL.md" ;; esac
case $env_set in
  *personal*)
    mode_is "$HOME/.local/bin/opencode" 755
    mode_is "$HOME/.local/bin/opencode-local" 755
    mode_is "$HOME/.local/bin/opencode-assistant" 755
    ;;
esac
case $env_set in
  *desktop-linux*)
    absent "$HOME/.local/bin/opencode-desktop"
    absent "$HOME/.local/bin/opencode-desktop-seed"
    absent "$HOME/.local/opt/opencode-desktop/opencode-desktop-linux-x86_64.AppImage"
    absent "$HOME/.local/opt/opencode-desktop/opencode-desktop-linux-arm64.AppImage"
    absent "$HOME/.local/bin/umbriel-focus-or-tab"
    mode_is "$HOME/.local/bin/umbriel-move" 755
    mode_is "$HOME/.local/bin/umbriel-layout" 755
    present "$HOME/.config/mimeapps.list"
    present "$HOME/.local/share/applications/dev.zellij.Zellij.desktop"
    grep -q 'x-scheme-handler/opencode=ai.opencode.desktop.desktop' "$HOME/.config/mimeapps.list" ||
      fail "the OpenCode desktop app is not the opencode scheme handler"
    ;;
esac
present "$HOME/.config/git/machine.inc"
[ "$(git config --global --includes --get user.email)" = "$email" ] ||
  fail "the git identity did not render"

case $env_set in
  *personal*) present "$HOME/.config/git/work.inc" ;;
  *work*)
    present "$HOME/.claude/work.md"
    present "$HOME/.claude/skills/sdlc/SKILL.md"
    payload_link "$HOME/.claude/CLAUDE.md"
    [ "$(uname -s)" != Darwin ] || present "$HOME/.config/aerospace/aerospace.toml"
    ;;
esac

case $(uname -s) in
  Linux)
    grep -q 'shell/env.sh' "$HOME/.bash_profile" ||
      fail "a bash login does not read the shared env"
    grep -q 'shell/env.sh' "$HOME/.bashrc" ||
      fail "an interactive bash does not read the shared env"
    grep -q 'font-family = CaskaydiaCove Nerd Font Mono' "$HOME/.config/ghostty/config" ||
      fail "the Linux terminal does not use the upstream Nerd Font"
    ;;
  Darwin)
    grep -q 'font-family = CaskaydiaCove Nerd Font Mono' "$HOME/.config/ghostty/config" ||
      fail "the macOS terminal does not use the upstream Nerd Font"
    ;;
esac

# zellij starts fish through its shim, from the lockfile. This lane
# clones the plugins for real, so it is also where the plugins' own behaviour is
# checked; the behaviour suites never load the plugins into the user's shell.
fish=$HOME/.local/share/mise/shims/fish
in_fish() { TERM=xterm-256color "$fish" -i -c "$1" </dev/null; }

in_fish 'string match -q "*/fish-plugins/pure/*" (functions --details fish_prompt)' ||
  fail "pure is not the prompt"
in_fish 'functions -q __async_prompt_fire; and contains -- _pure_prompt_git $async_prompt_functions' ||
  fail "async-prompt does not render pure's git segment"
# The version mise.toml pins.
done_version=$(in_fish 'echo $__done_version' || true)
[ "$done_version" = 1.21.1 ] ||
  fail "done is not 1.21.1 (got ${done_version:-nothing})"
in_fish 'abbr -q e' || fail "the abbreviations do not load"
printf 'apply-lane: %s passed\n' "$env_set"
