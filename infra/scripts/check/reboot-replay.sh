#!/usr/bin/env bash
# The classifier's routing, frozen over the last sixty pushes (SDLC #1333, T5).
#
# infra/scripts/check/publish-scope.sh derives each host's boot and runtime sets from
# the tree, so the answer to "what does this push publish" changes whenever the
# tree does. Most such changes are deliberate, and a split that moves on purpose
# is exactly what nobody notices when it moves by accident: a unit added to the
# payload, a COPY tightened, a program that starts reading a file it did not.
# This replay is the tripwire. It freezes, per push, every path the push changed
# and the scope the classifier gave it for each host, and it fails when today's
# classifier answers differently.
#
# usage:
#   infra/scripts/check/reboot-replay.sh [--golden <file>]     # verify the frozen file
#   infra/scripts/check/reboot-replay.sh --write [--commits <n>] [--ref <ref>]
#
# --write is the only way the answer changes: it reads the last <n> (60)
# first-parent commits of <ref> (origin/main) and rewrites the golden file from
# them. Run it in the same change that moves the split, so the reviewer sees the
# verdicts move with the reason.
#
# The push range is `commit^..commit`: a first-parent commit's parent is the tip
# the push started from, which is the range the classifier routes.
#
# --golden points the verification at a doctored copy, so a suite can prove the
# replay fails rather than trusting that it would.
set -uo pipefail

usage() {
  printf 'usage: %s [--golden <file>] | %s --write [--commits <n>] [--ref <ref>]\n' \
    "${0##*/}" "${0##*/}" >&2
}

die() {
  printf 'reboot-replay: %s\n' "$*" >&2
  exit 2
}

her=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(CDPATH='' cd -- "$her/../../.." && pwd)
cd "$root" || die "cannot enter $root"
classifier=infra/scripts/check/publish-scope.sh
hosts=(server edge laptop tang)

write=0
commits=60
ref=origin/main
golden=tests/fixtures/reboot-replay.tsv
while (($#)); do
  case $1 in
    --write)
      write=1
      shift
      ;;
    --commits)
      [[ ${2:-} =~ ^[1-9][0-9]*$ ]] || {
        usage
        die '--commits takes a count'
      }
      commits=$2
      shift 2
      ;;
    --ref)
      [[ -n ${2:-} ]] || {
        usage
        die '--ref takes a ref'
      }
      ref=$2
      shift 2
      ;;
    --golden)
      [[ -n ${2:-} ]] || {
        usage
        die '--golden takes a file'
      }
      golden=$2
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      usage
      die "unknown argument: $1"
      ;;
  esac
done
((write)) || [[ -r $golden ]] || die "cannot read $golden"

tmp=$(mktemp -d) || die 'cannot create a temp dir'
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM

# scopes <paths file> <out>: one line per host, the classifier's scope for every
# path in the input order. The four files line up with the path list, so a
# paste of them is one row per path.
scopes() {
  local paths=$1 out=$2 host
  for host in "${hosts[@]}"; do
    "$classifier" --host "$host" --paths "$paths" --json |
      jq -r '.paths[].scope' >"$out.$host" ||
      die "the classifier failed for $host"
  done
}

frozen_header() {
  cat <<'HEADER'
# The classifier's routing, frozen over the pushes this file names (SDLC #1333,
# T5). One row per (commit, path) a push changed, with the scope
# infra/scripts/check/publish-scope.sh gives that path for each host: boot, runtime,
# both or neither.
#
# A deliberate change to the split moves these verdicts, and the move is part of
# the change: refresh the file with
#
#   infra/scripts/check/reboot-replay.sh --write
#
# Nothing else writes it, so a reclassification nobody meant fails
# infra/scripts/tests/reboot-replay.bats.
HEADER
  printf 'commit\tserver\tedge\tlaptop\ttang\tpath\n'
}

if ((write)); then
  {
    frozen_header
    while read -r commit; do
      git diff --no-renames --name-only "$commit^" "$commit" >"$tmp/paths" ||
        die "cannot diff $commit"
      [[ -s $tmp/paths ]] || continue
      scopes "$tmp/paths" "$tmp/scope"
      paste "$tmp/scope.server" "$tmp/scope.edge" "$tmp/scope.laptop" \
        "$tmp/scope.tang" "$tmp/paths" |
        awk -v c="$commit" 'BEGIN { OFS = "\t" } { print c, $1, $2, $3, $4, $5 }'
    done < <(git rev-list --first-parent -n "$commits" "$ref") ||
      die "cannot read $commits commits of $ref"
  } >"$tmp/golden" || die 'cannot write the golden file'
  mv "$tmp/golden" "$golden" || die "cannot replace $golden"
  printf 'reboot-replay: wrote %s from %s commits of %s\n' "$golden" "$commits" "$ref"
  exit 0
fi

violations=0
mismatch() {
  printf 'FAIL %s\n' "$*"
  violations=$((violations + 1))
}

# Every path the file names, classified once per host: the verdict belongs to
# the path, so four classifier runs answer every row.
awk -F'\t' '!/^#/ && $1 != "commit" { print $6 }' "$golden" |
  LC_ALL=C sort -u >"$tmp/paths"
[[ -s $tmp/paths ]] || die "$golden names no paths"
scopes "$tmp/paths" "$tmp/scope"
paste "$tmp/paths" "$tmp/scope.server" "$tmp/scope.edge" "$tmp/scope.laptop" \
  "$tmp/scope.tang" >"$tmp/today"

# The frozen rows, normalized to the same shape, path first and sorted the same
# way. sort -u keeps a path listed with two verdicts as two rows, which is
# itself a failure, and the join then reports it as one.
awk -F'\t' -v OFS='\t' '!/^#/ && $1 != "commit" { print $6, $2, $3, $4, $5 }' "$golden" |
  LC_ALL=C sort -u >"$tmp/frozen"
[[ -s $tmp/frozen ]] || die "$golden holds no rows"

join -t "$(printf '\t')" -a1 -a2 -e MISSING -o 0,1.2,1.3,1.4,1.5,2.2,2.3,2.4,2.5 \
  "$tmp/frozen" "$tmp/today" >"$tmp/joined"
while IFS=$'\t' read -r path s e l t s2 e2 l2 t2; do
  [[ $s == "$s2" && $e == "$e2" && $l == "$l2" && $t == "$t2" ]] && continue
  mismatch "$path: server $s -> $s2, edge $e -> $e2, laptop $l -> $l2, tang $t -> $t2"
done <"$tmp/joined"

# The push itself: a commit that changed a different path set is a history this
# file was not written from.
while read -r commit; do
  if ! git cat-file -e "$commit^{commit}" 2>/dev/null; then
    mismatch "$commit is not in this history"
    continue
  fi
  git diff --no-renames --name-only "$commit^" "$commit" | LC_ALL=C sort >"$tmp/actual"
  awk -F'\t' -v c="$commit" '$1 == c { print $6 }' "$golden" | LC_ALL=C sort >"$tmp/was"
  cmp -s "$tmp/was" "$tmp/actual" && continue
  mismatch "$commit changed a different path set:"
  diff "$tmp/was" "$tmp/actual" | sed -n 's/^[<>] /  /p'
done < <(awk -F'\t' '!/^#/ && $1 != "commit" { print $1 }' "$golden" | uniq)

printf 'reboot-replay: %s commits, %s path rows, %s distinct paths, %s violations\n' \
  "$(awk -F'\t' '!/^#/ && $1 != "commit" { print $1 }' "$golden" | uniq | wc -l)" \
  "$(awk -F'\t' '!/^#/ && $1 != "commit" && NF == 6' "$golden" | wc -l)" \
  "$(wc -l <"$tmp/paths")" "$violations"
((violations == 0))
