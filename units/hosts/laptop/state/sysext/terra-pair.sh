#!/usr/bin/env bash
# Resolve the laptop's signed package set into a sysext payload (SDLC #1265).
#
#   units/hosts/laptop/state/sysext/terra-pair.sh --releasever 45 --arch x86_64 \
#     --packages units/hosts/laptop/state/sysext/packages.txt \
#     --payload <dir> --nevra <file>
#
# The release repos and Terra's nightly snapshot resolve current NEVRAs, so the
# packages are resolved at build time rather than pinned. Each RPM's signature
# is the authenticity check: Terra's key comes from Terra's own source, the way
# the image build fetches it, and Fedora's packages use the release image's
# keys. The sha256 the extraction re-verifies is the bytes that signature
# vouched for.
#
# Runs where dnf5 and rpm do: the publish workflow runs it inside the Fedora
# release image the host boots. Extraction is units/hosts/laptop/state/sysext/rpm-payload.sh's, which
# is what keeps the payload to /usr and /opt. The package names are read from the
# host's own table, so what ships is what the host declares.
#
# <nevra> is the resolved set on one line, in the table's order: the publish
# compares it with the published one and builds nothing when they match.
set -euo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../../../.." && pwd)

usage() {
  printf 'usage: %s --releasever <n> --arch <arch> --packages <file> --payload <dir> --nevra <file>\n' \
    "${0##*/}" >&2
}

die() {
  printf 'sysext-terra-pair: %s\n' "$*" >&2
  exit 2
}

releasever='' arch='' packages='' payload='' nevra=''
while (($#)); do
  case $1 in
    --releasever)
      releasever=${2:-}
      shift 2
      ;;
    --arch)
      arch=${2:-}
      shift 2
      ;;
    --packages)
      packages=${2:-}
      shift 2
      ;;
    --payload)
      payload=${2:-}
      shift 2
      ;;
    --nevra)
      nevra=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $releasever && -n $arch && -n $packages && -n $payload && -n $nevra ]] || {
  usage
  exit 2
}
[[ -r $packages ]] || die "no package table: $packages"
for tool in dnf5 rpm rpmkeys sha256sum curl install; do
  command -v "$tool" >/dev/null || die "missing $tool"
done

names=()
while IFS= read -r name; do
  case $name in '' | '#'*) continue ;; esac
  names+=("$name")
done <"$packages"
((${#names[@]})) || die "no package in $packages"

# Terra's repository file points gpgkey at a file its own gpg-keys package
# installs, so the key is fetched before anything can read the repository -- the
# same two files the image build takes from the same source.
repository=$(mktemp -d "${TMPDIR:-/tmp}/terra-repo.XXXXXX")
work=$(mktemp -d "${TMPDIR:-/tmp}/terra-pair.XXXXXX")
# rm -rf, not find -delete: a cleanup that can fail would replace the exit status
# this script's caller reads.
trap 'rm -rf -- "$work" "$repository"' EXIT
base=https://raw.githubusercontent.com/terrapkg/packages/f$releasever
curl -fsS --location --proto '=https' --retry 3 --connect-timeout 10 --max-time 60 \
  -o "$repository/terra.repo" "$base/anda/terra/release/terra.repo"
curl -fsS --location --proto '=https' --retry 3 --connect-timeout 10 --max-time 60 \
  -o "$repository/key" "$base/anda/terra/gpg-keys/RPM-GPG-KEY-terra$releasever"
install -m 0644 -- "$repository/terra.repo" /etc/yum.repos.d/terra.repo
install -m 0644 -- "$repository/key" "/etc/pki/rpm-gpg/RPM-GPG-KEY-terra$releasever"
rpm --import "$repository/key"
# The table carries Fedora packages as well as Terra's (the desktop apps and
# their preview stack). Import the release key the base image ships the same way
# the image build does, or the signature check below rejects every Fedora RPM.
fedora_key="/usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-$releasever-$(uname -m)"
[[ -r $fedora_key ]] || die "no Fedora release key: $fedora_key"
rpm --import "$fedora_key"

# The listed packages only: the dependency closure is the image's, resolved by
# its own dnf5 from the same table, so downloading it here would ship a second
# copy of files the merge must not shadow.
dnf5 -y --setopt=install_weak_deps=False --releasever "$releasever" \
  download --arch "$arch" --arch noarch --destdir "$work" "${names[@]}"

install -d "$payload/usr" "$(dirname -- "$nevra")"
resolved=()
for name in "${names[@]}"; do
  shopt -s nullglob
  rpms=("$work/$name"-[0-9]*.rpm)
  shopt -u nullglob
  ((${#rpms[@]} == 1)) || die "expected one $name RPM, found ${#rpms[@]}"
  rpmfile=${rpms[0]}
  # "digests signatures OK" and nothing less: an unsigned build is a package
  # Terra did not sign, and no trusted key says the same thing in words.
  signature=$(rpmkeys --checksig "$rpmfile" 2>&1 || true)
  [[ $signature == *'signatures OK'* ]] || die "not signed (or no trusted key): $signature"
  sha=$(sha256sum -- "$rpmfile" | cut -d' ' -f1)
  "$repo/units/hosts/laptop/state/sysext/rpm-payload.sh" --rpm "$rpmfile" --sha256 "$sha" \
    --out "$work/extract/$name"
  if [[ -d $work/extract/$name/usr ]]; then
    cp -a -- "$work/extract/$name/usr/." "$payload/usr/"
  fi
  if [[ -d $work/extract/$name/opt ]]; then
    install -d "$payload/opt"
    cp -a -- "$work/extract/$name/opt/." "$payload/opt/"
  fi
  resolved+=("$(rpm -qp --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}' "$rpmfile")")
  # The DDI's ARCHITECTURE is the builder's `uname -m` (units/hosts/laptop/state/sysext/build.sh), so a
  # package resolved for another architecture would produce an extension that never
  # merges -- silently, because the merge only compares strings. A noarch package
  # is architecture-independent and merges on every host.
  [[ ${resolved[-1]} == *."$arch" || ${resolved[-1]} == *.noarch ]] ||
    die "$name resolved for ${resolved[-1]} on this $arch run"
done

printf '%s\n' "${resolved[*]}" >"$nevra"
printf 'sysext-terra-pair: %s\n' "$(cat "$nevra")"
