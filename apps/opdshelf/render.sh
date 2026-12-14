#!/usr/bin/env bash
# Render the Materia repository at apps/materia from opdshelf.pkl.
#
# The generated tree is committed because the host has no Pkl: Materia reads
# the repository over Git with `source_subpath = apps/materia`. `--check`
# renders to a temporary directory and diffs it against the committed tree, so
# a hand edit or a forgotten render fails the gate.
#
# usage: apps/opdshelf/render.sh [--check] [<output-dir>]
set -euo pipefail

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH='' cd -- "$here/../.." && pwd)
pkl=${PKL:-pkl}

usage() {
  printf 'usage: %s [--check] [<output-dir>]\n' "${0##*/}" >&2
  exit 2
}

mode=render
out=$root/apps/materia
case ${1:-} in
  --check)
    mode=check
    shift
    ;;
  -h | --help) usage ;;
  -*) usage ;;
esac
if (($# > 1)); then usage; fi
if (($# == 1)); then out=$1; fi

case $out in
  / | "$root" | "$here")
    printf 'render: refusing to replace %s\n' "$out" >&2
    exit 2
    ;;
esac

command -v "$pkl" >/dev/null 2>&1 || {
  printf 'render: %s is not on PATH (mise installs the pinned Pkl)\n' "$pkl" >&2
  exit 2
}

eval_pkl() { # <expression>
  "$pkl" eval -x "$1" "$here/opdshelf.pkl"
}

tmp=''
cleanup() {
  if [[ -n $tmp ]]; then rm -rf -- "$tmp"; fi
}
trap cleanup EXIT HUP INT TERM

dest=''
if [[ $mode == check ]]; then
  dest=$out
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/materia-render.XXXXXX")
  out=$tmp
fi

rm -rf -- "$out"
mkdir -p "$out/components/opdshelf"
eval_pkl 'catalog.repoManifest()' >"$out/MANIFEST.toml"
eval_pkl 'catalog.componentManifest()' >"$out/components/opdshelf/MANIFEST.toml"
eval_pkl 'catalog.container()' >"$out/components/opdshelf/opdshelf.container"
eval_pkl 'catalog.network()' >"$out/components/opdshelf/opdshelf.network"
eval_pkl 'catalog.resticprofile()' >"$out/components/opdshelf/profiles.toml"

for target in $(eval_pkl 'catalog.backupTargets.toList().map((t) -> t.name).join(" ")'); do
  eval_pkl "catalog.backupServiceFor(\"$target\")" \
    >"$out/components/opdshelf/opdshelf-backup-$target.service"
  eval_pkl "catalog.backupTimerFor(\"$target\")" \
    >"$out/components/opdshelf/opdshelf-backup-$target.timer"
done

if [[ $mode == check ]]; then
  if ! diff -ru -- "$dest" "$out"; then
    printf 'render: apps/materia is stale; run "mise run materia-render" and commit the result\n' >&2
    exit 1
  fi
  printf 'apps/materia matches apps/opdshelf/opdshelf.pkl\n'
else
  printf 'rendered %s\n' "$out"
fi
