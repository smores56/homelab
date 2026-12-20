#!/usr/bin/env bash
# Extract a signed RPM's /usr and /opt trees into a sysext payload directory.
#
#   units/hosts/laptop/state/sysext/rpm-payload.sh --rpm <file> --sha256 <hex> --out <dir> [--key <file>] [--exclude <path>]...
#   units/hosts/laptop/state/sysext/rpm-payload.sh --url <url> --sha256 <hex> --out <dir> [--key <file>] [--exclude <path>]...
#
# A sysext merges /usr and /opt only, so /opt is a sysext hierarchy too: a
# package's /etc, /var or /run files are dropped rather than silently lost at
# merge time. The sha256 and the RPM signature are checked before anything is
# extracted, and rpm2cpio/cpio is the extractor because it preserves modes and
# symlinks; `install -D`, which the repository-row stager uses, would
# dereference them. `--key` imports a vendor public key into a private rpmdb
# first, so a package from outside the host's repository keys verifies without
# touching the build environment's keyring.
#
# The caller composes the rest of the payload (the repository's fallback config
# overlays an RPM's own copy) and the DDI build labels the resulting tree.
set -euo pipefail

usage() {
  printf 'usage: %s (--rpm <file> | --url <url>) --sha256 <hex> --out <dir> [--key <file>] [--exclude <path>]...\n' \
    "${0##*/}" >&2
}

die() {
  printf 'sysext-rpm-payload: %s\n' "$*" >&2
  exit 2
}

rpm='' url='' sha='' out='' key=''
excludes=()
while (($#)); do
  case $1 in
    --rpm)
      rpm=${2:-}
      shift 2
      ;;
    --url)
      url=${2:-}
      shift 2
      ;;
    --sha256)
      sha=${2:-}
      shift 2
      ;;
    --out)
      out=${2:-}
      shift 2
      ;;
    --key)
      key=${2:-}
      shift 2
      ;;
    --exclude)
      excludes+=("${2:-}")
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $sha && -n $out ]] || {
  usage
  exit 2
}
[[ -n $rpm || -n $url ]] || {
  usage
  exit 2
}
[[ -z $rpm || -z $url ]] || die '--rpm and --url are one at a time'
[[ $sha =~ ^[0-9a-f]{64}$ ]] || die "not a sha256: $sha"
[[ -z $key || -r $key ]] || die "cannot read key: $key"
out=${out%/}
for exclude in "${excludes[@]}"; do
  [[ $exclude == /usr/* || $exclude == /opt/* ]] ||
    die "exclude is not under /usr or /opt: $exclude"
done
for tool in sha256sum rpmkeys rpm2cpio cpio; do
  command -v "$tool" >/dev/null || die "missing $tool"
done
[[ -z $url ]] || command -v curl >/dev/null || die 'missing curl'

work=$(mktemp -d "${TMPDIR:-/tmp}/rpm-payload.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

if [[ -z $rpm ]]; then
  rpm=$work/pkg.rpm
  curl -fsSL --retry 3 --connect-timeout 10 --max-time 600 -o "$rpm" "$url"
fi
[[ -r $rpm ]] || die "cannot read $rpm"
actual=$(sha256sum -- "$rpm" | cut -d' ' -f1)
[[ $actual == "$sha" ]] || die "sha256 mismatch: wanted $sha, got $actual"

# rpmkeys reports "digests signatures OK" only when a trusted key verified the
# signature; "digests OK" is an unsigned package, and a missing key says so.
if [[ -n $key ]]; then
  install -d "$work/rpmdb"
  rpmkeys --dbpath "$work/rpmdb" --import "$key" >/dev/null ||
    die "cannot import key: $key"
  signature=$(rpmkeys --dbpath "$work/rpmdb" --checksig "$rpm" 2>&1 || true)
else
  signature=$(rpmkeys --checksig "$rpm" 2>&1 || true)
fi
[[ $signature == *'signatures OK'* ]] || die "not signed (or no trusted key): $signature"

root=$work/root
install -d "$root"
(
  cd "$root"
  rpm2cpio "$rpm" | cpio -idm --no-absolute-filenames --quiet
)

trees=()
for tree in usr opt; do
  if [[ -d $root/$tree ]]; then
    trees+=("$tree")
  fi
done
((${#trees[@]})) || die "no /usr or /opt tree in $rpm"

install -d "$out"
for tree in "${trees[@]}"; do
  [[ ! -e $out/$tree ]] || die "the output already carries a /$tree tree: $out/$tree"
done
for tree in "${trees[@]}"; do
  cp -a -- "$root/$tree" "$out/$tree"
done
for exclude in "${excludes[@]}"; do
  rm -rf -- "$out$exclude"
done

entries=0
for tree in "${trees[@]}"; do
  entries=$((entries + $(find "$out/$tree" -mindepth 1 | wc -l)))
done
printf 'sysext-rpm-payload: %s -> %s (%s entries)\n' \
  "$(basename -- "$rpm")" "$out" "$entries"
