#!/usr/bin/env bash
# Render the Materia repository at apps/materia from apps/materia.pkl.
#
# The generated tree is committed because the host has no Pkl: Materia reads the
# repository over Git with `source_subpath = apps/materia`. `--check` renders to a
# temporary directory and diffs it against the committed tree, so a hand edit or
# a forgotten render fails the gate.
#
# usage: apps/render.sh [--check] [<output-dir>]
set -euo pipefail

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH='' cd -- "$here/.." && pwd)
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

tmp=''
saved=''
cleanup() {
  if [[ -n $tmp ]]; then rm -rf -- "$tmp"; fi
  if [[ -n $saved ]]; then rm -rf -- "$saved"; fi
}
trap cleanup EXIT HUP INT TERM

dest=''
overlay=$out
if [[ $mode == check ]]; then
  dest=$out
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/materia-render.XXXXXX")
  out=$tmp
  overlay=$dest
fi

# `apps/materia/secrets/` is the operator-owned SOPS ciphertext overlay, not a
# Pkl output. Preserve it across a render and include it in the check diff.
if [[ -d $overlay/secrets ]]; then
  saved=$(mktemp -d "${TMPDIR:-/tmp}/materia-secrets.XXXXXX")
  cp -r -- "$overlay/secrets" "$saved/secrets"
fi

rm -rf -- "$out"
mkdir -p "$out"
# The project root is apps/: `pkl eval -m` writes the module's output.files
# mapping, one path per generated resource. It prints each path; the diff is
# useful output, so keep the path list out of the gate log.
(cd "$here" && "$pkl" eval -m "$out" materia.pkl) >/dev/null
if [[ -n $saved ]]; then
  mkdir -p "$out"
  cp -r -- "$saved/secrets" "$out/secrets"
fi
if [[ $mode == check ]]; then
  if ! diff -ru -- "$dest" "$out"; then
    printf 'render: apps/materia is stale; run "mise run materia-render" and commit the result\n' >&2
    exit 1
  fi
  printf 'apps/materia matches apps/materia.pkl\n'
else
  printf 'rendered %s\n' "$out"
fi
