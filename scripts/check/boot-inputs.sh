#!/usr/bin/env bash
# Hash the inputs a host image is built from (SDLC #1333, T3).
#
#   scripts/check/boot-inputs.sh --host <host> [--base <digest>] [--list]
#
# The boot set is publish-scope.sh's: the sources the host Containerfile copies,
# minus the payload rows the build prunes back out, plus the build inputs. This
# hashes the bytes of that set, the resolved base digest and the host, so a
# build at the same inputs publishes the same `org.smores.boot-inputs` label and
# the push step can leave `:latest` alone. A comment edit changes a file's bytes
# and therefore the hash; that is a real image change.
#
# --list prints the file list instead of the digest, for the tests and a human.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
host=server
base=''
list=false
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --base)
      base=${2:-}
      shift 2
      ;;
    --list)
      list=true
      shift
      ;;
    -h | --help)
      sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      printf 'boot-inputs: unknown argument: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done

case $host in
  server | edge | laptop | tang) ;;
  *)
    printf 'boot-inputs: unknown host: %s\n' "$host" >&2
    exit 2
    ;;
esac

# The boot set is the classifier's derivation, not a second list.
patterns=()
excludes=()
while IFS=$'\t' read -r kind pattern; do
  [[ $kind == boot ]] || continue
  [[ -n $pattern ]] || continue
  if [[ $pattern == '!'* ]]; then
    excludes+=("${pattern#!}")
  else
    patterns+=("$pattern")
  fi
done < <("$repo/scripts/check/publish-scope.sh" --sets --host "$host")

((${#patterns[@]})) || {
  printf 'boot-inputs: the classifier derived no boot set for %s\n' "$host" >&2
  exit 2
}

files=()
while IFS= read -r file; do
  hit=false
  for pattern in "${patterns[@]}"; do
    # shellcheck disable=SC2254  # the pattern is a glob by design
    case $file in $pattern) hit=true ;; esac
  done
  $hit || continue
  for pattern in "${excludes[@]}"; do
    # shellcheck disable=SC2254  # the pattern is a glob by design
    case $file in $pattern) hit=false ;; esac
  done
  $hit && files+=("$file")
done < <(git -C "$repo" ls-files | LC_ALL=C sort)

# The edge and the laptop copy a baseline DDI the publish job builds before the
# image; it is an input like any other, and it is not tracked, so it is added by
# path when the run produced one.
if [[ -f $repo/build/baseline/$host.sysext.raw ]]; then
  files+=("build/baseline/$host.sysext.raw")
fi

if $list; then
  printf '%s\n' "${files[@]}"
  exit 0
fi

{
  printf 'host=%s\n' "$host"
  printf 'base=%s\n' "$base"
  for file in "${files[@]}"; do
    if [[ $file == /* ]]; then
      digest=$(sha256sum "$file")
    else
      digest=$(sha256sum "$repo/$file")
    fi
    printf '%s\t%s\n' "${digest%% *}" "$file"
  done
} | sha256sum | awk '{print $1}'
