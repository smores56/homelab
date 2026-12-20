#!/bin/sh
# Bring a fresh personal Linux machine to a plain homelab clone under ~/Repos,
# then hand off to the human-interactive domain's install-mise.sh. Served as
# https://bootstrap.sammohr.dev, so it runs without a checkout or mise. The
# BOOTSTRAP_* overrides exist for the test.
set -eu

REMOTE=${BOOTSTRAP_REMOTE:-https://github.com/smores56/homelab.git}
ROOT=${BOOTSTRAP_ROOT:-$HOME/Repos}
case $ROOT in
  */) ROOT=${ROOT%/} ;;
esac
[ -n "$ROOT" ] || die 'BOOTSTRAP_ROOT cannot be /'

die() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 1
}
log() { printf 'bootstrap: %s\n' "$*"; }

[ "$(uname -s)" = Darwin ] && die "on macOS, clone https://github.com/smores56/homelab to ~/Repos/github.com/smores56/homelab and run units/dotfiles/engine/state/scripts/install-mise.sh instead"

case $REMOTE in
  https://*) path=${REMOTE#https://} ;;
  *) die "expected an https remote, got: $REMOTE" ;;
esac
path=${path%.git}
old_ifs=$IFS
IFS=/
# shellcheck disable=SC2086 # splitting on / is the point
set -- $path
IFS=$old_ifs
[ $# -eq 3 ] || die "expected host/owner/repo in the remote, got: $REMOTE"
host=$1
owner=$2
name=$3
for part in "$host" "$owner" "$name"; do
  case $part in
    '' | . | .. | *..* | -*) die "invalid path component in the remote: $part" ;;
  esac
done
case $host in
  *@* | *:*) die "credentials in the remote are not supported: $REMOTE" ;;
esac
repo=$ROOT/$host/$owner/$name

if [ -L "$ROOT" ]; then
  if [ -e "$ROOT" ]; then
    die "$ROOT is a symlink; copy the tree it names with rsync, remove the link, then re-run"
  fi
  die "$ROOT is a symlink; it links to $(readlink "$ROOT"), which is missing; mount it and re-run"
elif command -v mountpoint >/dev/null 2>&1 && mountpoint -q "$ROOT"; then
  die "$ROOT is a mountpoint; a real directory is the clone root"
elif [ ! -e "$ROOT" ]; then
  mkdir -p "$ROOT" || die "could not create $ROOT"
elif [ ! -w "$ROOT" ]; then
  die "$ROOT exists but is not writable; fix its ownership or mode"
fi

# A plain clone checks the default branch out at the repository root and fills
# origin/* in the same pass, so main tracks origin/main with no follow-up.
if [ ! -e "$repo/.git" ]; then
  log "cloning $REMOTE"
  git clone "$REMOTE" "$repo" || die "could not clone $REMOTE"
fi
git -C "$repo" rev-parse --is-bare-repository 2>/dev/null | grep -qx false ||
  die "$repo is not a plain clone; remove the old checkout and re-run"

git -C "$repo" fetch origin || die "could not fetch origin"

# A force-push on origin (a rewritten history) leaves the checkout on the old
# history, and mise's `--update` only fast-forwards. This script owns the
# checkout, so converge it; uncommitted edits mean someone worked here by hand,
# so stop rather than throw them away.
git -C "$repo" diff-index --quiet HEAD -- ||
  die "$repo has uncommitted changes; commit or discard them and re-run"
git -C "$repo" merge-base --is-ancestor HEAD origin/main ||
  log "replacing $repo's diverged history with origin/main"
git -C "$repo" reset --hard origin/main >/dev/null ||
  die "could not update $repo to origin/main"

# The old standalone checkout path is a compatibility redirect: machines and
# runbooks that still name ~/Repos/github.com/smores56/dotfiles resolve to the
# user domain inside the monorepo. A real checkout there is someone's work, so
# it is left alone; remove it or replace it with this link when it is clean.
old=$ROOT/$host/$owner/dotfiles
if [ -L "$old" ]; then
  log "the old dotfiles path is already a link: $old"
elif [ -e "$old" ]; then
  log "an old dotfiles checkout still exists at $old; the monorepo is now the source"
else
  ln -s "$repo/units/dotfiles/engine/state" "$old" ||
    die "could not link the old dotfiles path to $repo/units/dotfiles/engine/state"
  log "linked $old to $repo/units/dotfiles/engine/state"
fi

[ -x "$repo/units/dotfiles/engine/state/scripts/install-mise.sh" ] ||
  die "$repo has no units/dotfiles/engine/state/scripts/install-mise.sh"

log "running the user domain's installer"
exec "$repo/units/dotfiles/engine/state/scripts/install-mise.sh"
