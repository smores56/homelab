#!/usr/bin/env bash
# Hash the inputs a host image is built from (SDLC #1333, T3).
#
#   infra/scripts/boot-inputs.sh --host <host> [--base <digest>] [--arg NAME=VALUE]... [--list]
#
# The boot set is the classifier's verdict, not a second list: every tracked path
# goes through infra/scripts/check/publish-scope.sh, and the ones it calls boot or both
# are hashed. A matcher of its own would be a second copy of the split, and the
# two would drift the first day one of them was edited.
#
# A resolved base digest and every resolved build argument (--arg) change the
# image's bytes without changing a tracked file, so the label carries them: the
# base is pinned by digest per build, and a release the build resolves (the PAM
# module's tag) changes them too.
#
# --list prints the file list instead of the digest, for the tests and a human.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
host=server
base=''
list=false
args=()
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
    --arg)
      [[ ${2:-} == *=* ]] || {
        printf 'boot-inputs: --arg takes NAME=VALUE\n' >&2
        exit 2
      }
      args+=("$2")
      shift 2
      ;;
    --list)
      list=true
      shift
      ;;
    -h | --help)
      sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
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

files=()
while IFS=$'\t' read -r scope path; do
  [[ $scope == boot || $scope == both ]] || continue
  files+=("$path")
done < <(git -C "$repo" ls-files | LC_ALL=C sort |
  "$repo/infra/scripts/check/publish-scope.sh" --host "$host" --paths -)

# The edge copies a baseline DDI the publish job builds before the image; it is
# an input like any other, and it is not tracked, so it is added by path when
# the run produced one.
if [[ -f $repo/build/baseline/$host.sysext.raw ]]; then
  files+=("build/baseline/$host.sysext.raw")
fi

((${#files[@]})) || {
  printf 'boot-inputs: the classifier calls no tracked path boot for %s\n' "$host" >&2
  exit 2
}

if $list; then
  printf '%s\n' "${files[@]}"
  exit 0
fi

{
  printf 'host=%s\n' "$host"
  printf 'base=%s\n' "$base"
  for arg in "${args[@]}"; do
    printf 'arg=%s\n' "$arg"
  done
  for file in "${files[@]}"; do
    if [[ $file == /* ]]; then
      path=$file
    else
      path=$repo/$file
    fi
    # A tracked symlink is an image input by its target string, not by the
    # file it points at: the laptop's /etc/umbriel/config.toml points into
    # /usr, which is dangling in a checkout but exists in the built image.
    # Hashing the target string also keeps the label stable across hosts.
    if [[ -L $path ]]; then
      digest=$(readlink -n -- "$path" | sha256sum)
    else
      digest=$(sha256sum "$path")
    fi
    printf '%s\t%s\n' "${digest%% *}" "$file"
  done
} | sha256sum | awk '{print $1}'
