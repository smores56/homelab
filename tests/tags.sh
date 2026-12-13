#!/bin/sh
# tests/tags.sh maps changed paths to the suites that cover them: one suite
# path per line, or nothing. A path no row claims selects every suite, so a new
# file can never fall through to a green run that tested nothing.
#
# usage: tests/tags.sh [<path>...]
#        tests/tags.sh --changed [--base <ref>] [--guarded <file>]
#        tests/tags.sh --full
#        ... | tests/tags.sh
#
# Rows live in tests/tags.tsv: a tag names tests/<tag>.bats, `all` runs every
# suite, `none` runs none, and a suite's row names its own file. Every row a
# path matches counts, in any order, so one path can select several suites.
#
# --full is the tree's own enumeration, for a caller that has no diff to read
# (a dispatch, the nightly): it prints every suite and reads nothing.
#
# --guarded exists because the one CI job computes the diff twice -- once to
# decide which folded checks run, and once inside the selector below -- and two
# computations that quietly disagree is how a diff has a folded check skipped:
# the caller's list says a path is there, this script's says it is not, and the
# suite that reads it never runs. The mode cross-checks the caller's file
# against this script's own recomputation and refuses the run when they differ.
# A plain --changed stays the gate's path: the guard costs a second diff and is
# for the caller that already has one.
set -uf

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
tab=$(printf '\t')
base=origin/main
changed=false
full=false
guarded=''
paths=''

while [ $# -gt 0 ]; do
  case $1 in
    --changed) changed=true ;;
    --full) full=true ;;
    --base)
      base=${2:?--base needs a ref}
      shift
      ;;
    --guarded)
      guarded=${2:-}
      [ -n "$guarded" ] || {
        printf 'usage: %s [--changed [--base <ref>] [--guarded <file>]] [<path>...]\n' "$0" >&2
        exit 2
      }
      shift
      ;;
    -*)
      printf 'usage: %s [--changed [--base <ref>] [--guarded <file>]] [--full] [<path>...]\n' "$0" >&2
      exit 2
      ;;
    *) paths="$paths$1
" ;;
  esac
  shift
done

# The guard reads a diff the caller already computed, so it means nothing
# without --changed, and a path that is not a file would make it compare an
# empty list against a real one and call that agreement.
if [ -n "$guarded" ] && ! $changed; then
  printf 'tags: --guarded needs --changed\n' >&2
  exit 2
fi
if [ -n "$guarded" ] && [ ! -f "$guarded" ]; then
  printf 'tags: %s is not a file\n' "$guarded" >&2
  exit 2
fi

# every_suite: the tree's suites by path. The caller runs what it is given, and a
# sentinel would need its own expansion at each call site.
every_suite() {
  # Suites live beside the package they own. `user/` is another gate.
  git -C "$root" ls-files --cached --others --exclude-standard |
    awk '/\.bats$/ && $0 !~ /^user\//' | sort
}

# suite_path <tag>: the .bats file the row for <tag> names. The tag is a
# logical name, not a path: a moved suite changes one token in its row.
suite_path() {
  awk -F'\t' -v tag="$1" '
    $1 == tag {
      n = split($2, pattern, " ")
      for (i = 1; i <= n; i++)
        if (pattern[i] ~ /\.bats$/) { print pattern[i]; exit }
    }
  ' "$root/tests/tags.tsv"
}

work=$(mktemp) || exit 1
# shellcheck disable=SC2064 # $work and ${work2:-} are expanded now, on purpose
trap 'rm -f "$work" "${work2:-}"' EXIT HUP INT TERM

if $full; then
  every_suite
  exit 0
fi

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
    if [ -n "$guarded" ]; then
      work2=$(mktemp) || exit 1
      # A blank line is not a path: the caller writes this file from `git diff`
      # and may leave one, and the selector's own half strips them below.
      sed '/^$/d' "$guarded" | sort -u >"$work"
      printf '%s\n' "$paths" | sed '/^$/d' | sort -u >"$work2"
      if ! cmp -s "$work" "$work2"; then
        printf "tags: the caller's diff and the selector's diff disagree\n" >&2
        comm -23 "$work" "$work2" | sed 's/^/caller-only /' >&2
        comm -13 "$work" "$work2" | sed 's/^/selector-only /' >&2
        exit 1
      fi
    fi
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

printf '%s\n' "$paths" >"$work"

# A domain row (user/) owns its paths outright: the machine gate has a separate
# tree and must not run a suite because a broad pattern such as the docs row's
# `*.md` also matched a path in the domain. The user row states the rule; this
# enforces it before any other row can add a tag. The check is separate from the
# row loop so it does not depend on where the domain row sits in the table.
is_domain() {
  case $1 in user) return 0 ;; esac
  return 1
}

while IFS= read -r path; do
  [ -n "$path" ] || continue
  domain=false
  while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
    case $tag in '' | '#'*) continue ;; esac
    is_domain "$tag" || continue
    # shellcheck disable=SC2086 # a row lists its patterns space-separated
    matches "$path" $patterns && domain=true
  done <"$root/tests/tags.tsv"
  $domain && continue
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
  every_suite
  exit 0
fi
for tag in $tags; do
  path=$(suite_path "$tag")
  [ -n "$path" ] && printf '%s\n' "$path"
done
