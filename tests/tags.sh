#!/bin/sh
# tests/tags.sh maps changed paths to the suites that cover them: one suite
# path per line, or nothing. A path no row claims selects every suite, so a new
# file can never fall through to a green run that tested nothing.
#
# usage: tests/tags.sh [<path>...]
#        tests/tags.sh --changed [--base <ref>]
#        ... | tests/tags.sh
#
# Rows live in tests/tags.tsv: a tag names tests/<tag>.bats, `all` runs every
# suite, `none` runs none, and a suite's row names its own file. Every row a
# path matches counts, in any order, so one path can select several suites.
# A tag tests/nightly.txt names is the scheduled full run's and is dropped from
# this selection; the `all` branch ignores the file and prints every suite.
set -uf

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
tab=$(printf '\t')
base=origin/main
changed=false
paths=''

while [ $# -gt 0 ]; do
  case $1 in
    --changed) changed=true ;;
    --base)
      base=${2:?--base needs a ref}
      shift
      ;;
    -*)
      printf 'usage: %s [--changed [--base <ref>]] [<path>...]\n' "$0" >&2
      exit 2
      ;;
    *) paths="$paths$1
" ;;
  esac
  shift
done

if [ -z "$paths" ]; then
  if $changed; then
    compare=$(git -C "$root" merge-base "$base" HEAD) || {
      printf 'tags: %s has no merge base with HEAD\n' "$base" >&2
      exit 2
    }
    paths=$(
      git -C "$root" diff --name-only "$compare" || exit 1
      git -C "$root" ls-files --others --exclude-standard || exit 1
    ) || exit 1
  else
    paths=$(cat)
  fi
fi

all=false
tags=''
add() {
  case " $tags " in
    *" $1 "*) ;;
    *) tags="$tags $1" ;;
  esac
}

# matches <path> <patterns...>: any pattern a row lists.
matches() {
  m_path=$1
  shift
  for pattern in "$@"; do
    # shellcheck disable=SC2254 # the pattern is data from tags.tsv
    case $m_path in $pattern) return 0 ;; esac
  done
  return 1
}

work=$(mktemp) || exit 1
trap 'rm -f "$work"' EXIT HUP INT TERM
printf '%s\n' "$paths" >"$work"

while IFS= read -r path; do
  [ -n "$path" ] || continue
  claimed=false
  while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
    case $tag in '' | '#'*) continue ;; esac
    # shellcheck disable=SC2086 # a row lists its patterns space-separated
    matches "$path" $patterns || continue
    claimed=true
    case $tag in
      all) all=true ;;
      none) ;;
      *) add "$tag" ;;
    esac
  done <"$root/tests/tags.tsv"
  $claimed || all=true
done <"$work"

if $all; then
  # Every suite, by path: the caller runs what it is given, and a sentinel
  # would need its own expansion at each call site.
  find "$root/tests" -name '*.bats' -type f | sed "s#^$root/##" | sort
  exit 0
fi
# A tag `tests/nightly.txt` names belongs to the scheduled full run: this
# selection is the one a push pays for, and those suites cost more than a push
# should. Their row is still a claim, so a path they claim alone selects nothing
# here instead of falling open to every suite. The `all` branch above is every
# suite and is not filtered.
nightly=$root/tests/nightly.txt
[ -f "$nightly" ] || nightly=/dev/null
for tag in $tags; do
  grep -qxF -- "$tag" "$nightly" && continue
  printf 'tests/%s.bats\n' "$tag"
done
