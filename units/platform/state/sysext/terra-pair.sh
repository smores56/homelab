#!/usr/bin/env bash
# Resolve a host layer's signed package set into a sysext payload (SDLC #1265).
#
#   units/platform/state/sysext/terra-pair.sh --releasever 45 --arch x86_64 \
#     --packages units/hosts/laptop/state/sysext/layers/laptop-session-apps/packages.txt \
#     --payload <dir> --nevra <file>
#
#   units/platform/state/sysext/terra-pair.sh --releasever 45 --arch x86_64 \
#     --packages .../laptop-desktop-runtime/packages.txt \
#     --closure-dir .../layers --resolve --image-packages <file> \
#     --payload <dir> --nevra <file>
#
# The release repos and Terra's nightly snapshot resolve current NEVRAs, so the
# packages are resolved at build time rather than pinned. Each RPM's signature
# is the authenticity check: Terra's key comes from Terra's own source, the way
# the image build fetched it, and Fedora's packages use the release image's
# keys. The sha256 the extraction re-verifies is the bytes that signature
# vouched for.
#
# Runs where dnf5 and rpm do: the publish workflow runs it inside the Fedora
# release image the host boots. Extraction is units/platform/state/sysext/rpm-payload.sh's,
# which is what keeps the payload to /usr and /opt. The package names are read
# from the layer's own table, so what ships is what the layer declares.
#
# The closure owner (the layer with `closure = true`, laptop-desktop-runtime)
# is invoked with --resolve, --closure-dir and --image-packages: it resolves the
# dependency closure of every sibling layer's package table and extracts the
# transitive packages that neither a layer lists directly nor the target bootc
# image already provides (its base and explicit image packages). Sibling layers
# extract only their own directly listed RPMs, so the layers' file lists stay
# strictly disjoint and no dependency is duplicated from the image.
#
# <nevra> is the resolved set on one line: the publish compares it with the
# published one and builds nothing when they match.
set -euo pipefail

usage() {
  printf 'usage: %s --releasever <n> --arch <arch> --packages <file> --payload <dir> --nevra <file> [--resolve] [--closure-dir <dir>] [--image-packages <file>]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'sysext-terra-pair: %s\n' "$*" >&2
  exit 2
}

releasever='' arch='' packages='' payload='' nevra='' closure_dir='' image_packages='' resolve=0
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
    --closure-dir)
      closure_dir=${2:-}
      shift 2
      ;;
    --image-packages)
      image_packages=${2:-}
      shift 2
      ;;
    --resolve)
      resolve=1
      shift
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
if [[ -n $closure_dir ]]; then
  [[ -d $closure_dir ]] || die "no closure directory: $closure_dir"
fi
if ((resolve)); then
  [[ -n $image_packages && -r $image_packages ]] ||
    die "resolution needs the image's package list: --image-packages"
fi
for tool in dnf5 rpm rpmkeys sha256sum curl install; do
  command -v "$tool" >/dev/null || die "missing $tool"
done

read_table() {
  local file=$1 name
  while IFS= read -r name; do
    case $name in '' | '#'*) continue ;; esac
    printf '%s\n' "$name"
  done <"$file"
}

declare -A image_owned=()
if [[ -n $image_packages ]]; then
  while IFS= read -r name; do
    [[ -n $name ]] || continue
    image_owned[$name]=1
  done < <(read_table "$image_packages")
fi

own_names=()
while IFS= read -r name; do
  [[ -n $name ]] || continue
  own_names+=("$name")
done < <(read_table "$packages")
((${#own_names[@]})) || die "no package in $packages"

closure_names=()
if [[ -n $closure_dir ]]; then
  own_real=$(realpath -- "$packages")
  while IFS= read -r table; do
    [[ -n $table ]] || continue
    [[ $(realpath -- "$table") == "$own_real" ]] && continue
    while IFS= read -r name; do
      [[ -n $name ]] || continue
      closure_names+=("$name")
    done < <(read_table "$table")
  done < <(find "$closure_dir" -mindepth 2 -maxdepth 2 -name packages.txt -type f | LC_ALL=C sort)
fi

download_names=("${own_names[@]}")
for name in "${closure_names[@]}"; do
  duplicate=0
  for existing in "${download_names[@]}"; do
    [[ $existing == "$name" ]] && duplicate=1 && break
  done
  ((duplicate)) || download_names+=("$name")
done

is_in() {
  local needle=$1 item
  shift
  for item in "$@"; do
    [[ $item == "$needle" ]] && return 0
  done
  return 1
}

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

download_args=(
  -y --setopt=install_weak_deps=False --releasever "$releasever"
  download --arch "$arch" --arch noarch --destdir "$work"
)
((resolve)) && download_args+=(--resolve)
dnf5 "${download_args[@]}" "${download_names[@]}"

install -d "$payload/usr" "$(dirname -- "$nevra")"
resolved=()
declare -A seen=()
extract_rpm() {
  local rpmfile=$1 name=$2
  local signature sha
  # "digests signatures OK" and nothing less: an unsigned build is a package
  # Terra did not sign, and no trusted key says the same thing in words.
  signature=$(rpmkeys --checksig "$rpmfile" 2>&1 || true)
  [[ $signature == *'signatures OK'* ]] || die "not signed (or no trusted key): $signature"
  sha=$(sha256sum -- "$rpmfile" | cut -d' ' -f1)
  local extract=$work/extract/$name
  "$(dirname -- "${BASH_SOURCE[0]}")/rpm-payload.sh" --rpm "$rpmfile" --sha256 "$sha" \
    --out "$extract"
  if [[ -d $extract/usr ]]; then
    cp -a -- "$extract/usr/." "$payload/usr/"
  fi
  if [[ -d $extract/opt ]]; then
    install -d "$payload/opt"
    cp -a -- "$extract/opt/." "$payload/opt/"
  fi
  local nevra_value
  nevra_value=$(rpm -qp --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}' "$rpmfile")
  # The DDI's ARCHITECTURE is the builder's `uname -m` (units/platform/state/sysext/build.sh), so a
  # package resolved for another architecture would produce an extension that never
  # merges -- silently, because the merge only compares strings. A noarch package
  # is architecture-independent and merges on every host.
  [[ $nevra_value == *."$arch" || $nevra_value == *.noarch ]] ||
    die "$name resolved for $nevra_value on this $arch run"
  resolved+=("$nevra_value")
  seen[$name]=1
}

# Direct packages listed by this layer, in the table's order.
for name in "${own_names[@]}"; do
  shopt -s nullglob
  rpms=("$work/$name"-[0-9]*.rpm)
  shopt -u nullglob
  ((${#rpms[@]} == 1)) || die "expected one $name RPM, found ${#rpms[@]}"
  extract_rpm "${rpms[0]}" "$name"
done

# The closure owner also extracts transitive dependency packages: any resolved
# RPM that no layer table names directly. A package named by another table is
# owned there and never duplicated here.
if [[ -n $closure_dir ]]; then
  extra=()
  for rpmfile in "$work"/*.rpm; do
    [[ -f $rpmfile ]] || continue
    pkgname=$(rpm -qp --qf '%{NAME}' "$rpmfile")
    [[ -n ${seen[$pkgname]-} ]] && continue
    is_in "$pkgname" "${closure_names[@]}" && continue
    [[ -n ${image_owned[$pkgname]-} ]] && continue
    extra+=("$rpmfile")
  done
  mapfile -t extra < <(printf '%s\n' "${extra[@]}" | LC_ALL=C sort)
  for rpmfile in "${extra[@]}"; do
    [[ -n $rpmfile ]] || continue
    pkgname=$(rpm -qp --qf '%{NAME}' "$rpmfile")
    [[ -n ${seen[$pkgname]-} ]] && continue
    extract_rpm "$rpmfile" "$pkgname"
  done
fi

printf '%s\n' "${resolved[*]}" >"$nevra"
printf 'sysext-terra-pair: %s\n' "$(cat "$nevra")"
