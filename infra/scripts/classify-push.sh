#!/usr/bin/env bash
# Which artifacts a push publishes (SDLC #1333, T2a).
#
# The caller's job condition is this program's answer, so it lives here rather
# than in a step body: a push is a diff, and the range `BEFORE..SHA` is
# classified by infra/scripts/check/publish-scope.sh. Every other event is not a diff.
# A dispatch names the artifact it wants; a schedule has no push behind it at
# all (the laptop's extension refresh runs four times a day on the pair's
# cadence). Both take the caller's own artifact as it is.
#
# A push with no usable range publishes both artifacts: one extra build is
# cheaper than a stale host.
#
# usage:
#   infra/scripts/classify-push.sh
#
# Reads GITHUB_EVENT_NAME, HOST, ARTIFACT, BEFORE and SHA, and writes `image=`
# and `sysext=` to $GITHUB_OUTPUT when a step sets one, to stdout otherwise.
set -uo pipefail

die() {
  printf 'classify-push: %s\n' "$*" >&2
  exit 2
}

her=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
classifier=$her/check/publish-scope.sh
[[ -r $classifier ]] || die "missing $classifier"

event=${GITHUB_EVENT_NAME:-}
host=${HOST:-}
artifact=${ARTIFACT:-}
before=${BEFORE:-}
sha=${SHA:-}
tmp=$(mktemp) || die 'cannot create a temp file'
trap 'rm -f -- "$tmp"' EXIT HUP INT TERM

image=false
sysext=false
# by_artifact: the two booleans the caller's own artifact selects.
by_artifact() {
  case $artifact in
    image) image=true ;;
    sysext) sysext=true ;;
    both)
      image=true
      sysext=true
      ;;
    *) die "unknown artifact: $artifact" ;;
  esac
}

if [[ $event != push ]]; then
  printf '::notice::classify-push: a %s publishes the artifact it names\n' \
    "${event:-unknown event}" >&2
  by_artifact
else
  [[ -n $host ]] || die 'HOST is unset'
  [[ -n $sha ]] || die 'SHA is unset'
  if [[ -z $before || $before =~ ^0+$ ]] || ! git cat-file -e "$before^{commit}" 2>/dev/null; then
    # A force push or a new branch: the closest ancestor this checkout can read
    # is the merge-base with main.
    before=$(git merge-base origin/main "$sha" 2>/dev/null || true)
  fi
  if [[ -z $before || $before == "$sha" ]]; then
    # A merge-base that is the pushed commit is not a range: checkout points
    # origin/main at the tip, and classifying the empty diff would publish
    # nothing at all.
    printf '::notice::classify-push: no usable push range; publishing both artifacts\n' >&2
    image=true
    sysext=true
  else
    # --no-renames: a renamed boot file is a deletion and an addition, and the
    # old path is what the published image still ships.
    git diff --no-renames --name-only "$before" "$sha" >"$tmp" ||
      die "cannot diff $before..$sha"
    counts=$("$classifier" --host "$host" --paths "$tmp" --json |
      jq -c '.counts') || die "the classifier failed for $before..$sha"
    image=$(jq -r '(.boot + .both) > 0' <<<"$counts")
    sysext=$(jq -r '(.runtime + .both) > 0' <<<"$counts")
  fi
fi

if [[ -n ${GITHUB_OUTPUT:-} ]]; then
  printf 'image=%s\nsysext=%s\n' "$image" "$sysext" >>"$GITHUB_OUTPUT"
else
  printf 'image=%s\nsysext=%s\n' "$image" "$sysext"
fi
