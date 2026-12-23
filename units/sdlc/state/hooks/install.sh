#!/bin/sh
# Point a state checkout at an executable copy of the tool's pre-commit hook.
# Usage: install.sh [state-checkout]   (default: the current directory)
set -eu

state=${1:-.}
here=$(cd "$(dirname "$0")" && pwd)
if [ ! -f "$state/flow.toml" ]; then
  echo "install: $state is not a state checkout (no flow.toml)" >&2
  exit 1
fi
git_dir=$(git -C "$state" rev-parse --git-common-dir)
case $git_dir in
  /*) ;;
  *) git_dir="$state/$git_dir" ;;
esac
git_dir=$(cd "$git_dir" && pwd)
hooks="$git_dir/homelab-hooks"
mkdir -p "$hooks"
install -m 0755 "$here/pre-commit" "$hooks/pre-commit"
git -C "$state" config core.hooksPath "$hooks"
echo "hooks installed: $state -> $hooks"
