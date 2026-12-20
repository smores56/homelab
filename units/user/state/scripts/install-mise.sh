#!/bin/sh
# Install or upgrade mise and bootstrap the human-interactive domain at the
# latest main, ~/Repos/github.com/smores56/homelab/units/user/state on every
# machine. mise links ~/.config/mise to units/user/state/global, so later
# commands run from anywhere.
# The login shell is skipped (so extra args cannot use `--only`) because chsh
# prompts; run `mise bootstrap --only user` afterwards.
#
# usage: [DOTFILES_ENVS=...] install-mise.sh [extra bootstrap args...]
set -eu

REPO_URL=https://github.com/smores56/homelab.git

die() {
  printf 'install-mise: %s\n' "$*" >&2
  exit 1
}

# The state tree this installer lives in, and the enclosing homelab checkout.
root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd -P)
unit_root=$(dirname -- "$root")
CHECKOUT=$HOME/Repos/github.com/smores56/homelab
# mise keys its dotfile state by this path and prune-dotfile-state.sh compares
# physical ones, so an operator's leftover ~/Repos link is resolved.
if [ -d "$CHECKOUT" ]; then
  CHECKOUT=$(CDPATH='' cd -- "$CHECKOUT" && pwd -P)
fi

checkout_root_for_state() {
  candidate=$(CDPATH='' cd -- "$root/../../.." 2>/dev/null && pwd -P) || return 1
  [ "$(CDPATH='' cd -- "$candidate/units/user/state" 2>/dev/null && pwd -P)" = "$root" ] ||
    return 1
  printf '%s\n' "$candidate"
}

# DOTFILES_CHECKOUT names the user tree a suite copied, and nothing else: it
# has to be this state tree (or its unit root), so a copied checkout never
# writes a saved machine set into the real one.
if [ -n "${DOTFILES_CHECKOUT:-}" ]; then
  candidate=$(CDPATH='' cd -- "$DOTFILES_CHECKOUT" 2>/dev/null && pwd -P) ||
    die "DOTFILES_CHECKOUT must name the user tree this installer runs from"
  [ "$candidate" = "$root" ] || [ "$candidate" = "$unit_root" ] ||
    die "DOTFILES_CHECKOUT must be the user tree this installer runs from"
  CHECKOUT=$(checkout_root_for_state) ||
    die "DOTFILES_CHECKOUT has no units/user/state layout around this installer"
fi
user_dir=$CHECKOUT/units/user/state
config_dir=units/user/state/global

envs=$(sh "$(dirname "$0")/detect-envs.sh") || die "could not infer the machine set"
[ -n "$envs" ] || die "the inferred machine set is empty; set DOTFILES_ENVS"

mise=$HOME/.local/bin/mise
# An empty MISE_VERSION resolves the latest stable release with a checksum; 0s
# removes the 24-hour release-age delay.
curl -fsSL --proto '=https' --tlsv1.2 https://mise.run |
  MISE_VERSION='' MISE_MINIMUM_RELEASE_AGE=0s MISE_INSTALL_HELP=0 sh ||
  die "the official mise installer failed"
[ -x "$mise" ] || die "the official installer did not write $mise"
printf 'install-mise: %s for %s\n' "$("$mise" --version)" "$envs"

# The `bootstrap` task's dependencies call `mise` by name (the cbonsai build),
# and a fresh account has not sourced the shell env that puts ~/.local/bin on
# PATH yet, so the task runner's shell would not find it.
PATH=$HOME/.local/bin:$PATH
export PATH

# Linking ~/.config/mise to units/user/state/global makes mise load
# conf.d/dotfiles.toml, where the personal and work groups both deploy
# ~/.config/git/machine.inc; with no dotfile_groups list choosing between them
# mise refuses that load. mise loads the config again after it clones, within
# the same run, so no single invocation can link after the list exists: the
# list is saved first, and it lives in the user state's gitignored global/,
# which is what the link will expose. Only the checkout this installer runs
# from may hold it.
save_selection() {
  status=0
  # MISE_CONFIG_DIR points --save at the directory the link will expose, and
  # $root is the same tree resolved, so nothing can move it mid-run.
  MISE_CONFIG_DIR=$root/global DOTFILES_ENVS=$envs \
    sh "$(dirname "$0")/detect-envs.sh" --save || status=$?
  # 3 is "wrote the selection", which is what a fresh machine needs.
  [ "$status" -eq 0 ] || [ "$status" -eq 3 ] ||
    die "could not save the machine set (detect-envs.sh exited $status)"
}
runs_from_checkout() {
  # A suite names the tree it copied; that tree is the checkout for this run.
  if [ -n "${DOTFILES_CHECKOUT:-}" ]; then return 0; fi
  [ "$(CDPATH='' cd -- "$user_dir" 2>/dev/null && pwd -P)" = "$root" ] ||
    [ "$(CDPATH='' cd -- "$CHECKOUT" 2>/dev/null && pwd -P)" = "$root" ]
}

# A machine an earlier order left linked but unselected cannot run mise at all,
# so the save goes first once the checkout is there.
if runs_from_checkout; then save_selection; fi

# The first pass clones or fast-forwards the monorepo without linking it.
"$mise" bootstrap --from "$REPO_URL" --from-dir "$CHECKOUT" \
  --only files --update --yes

# The second save reads the updated tree, so the groups match what the link
# exposes even when the checkout just gained an environment.
if runs_from_checkout; then save_selection; fi

"$mise" bootstrap \
  --from "$REPO_URL" --from-dir "$CHECKOUT" --config-dir "$config_dir" \
  --only files --yes
"$mise" bootstrap -E "$envs" --skip user --yes "$@"
