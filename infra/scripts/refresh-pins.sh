#!/usr/bin/env bash
# Resolve the moving upstream references behind one host's pins file.
#
#   infra/scripts/refresh-pins.sh [server|edge|laptop]            # print <tag>@<digest>
#   infra/scripts/refresh-pins.sh [server|edge|laptop] --check    # report drift: 0 current, 1 drift, 2 error
#   infra/scripts/refresh-pins.sh [server|edge|laptop] --write    # move the pins that may move
#
# One program with one meaning per flag, whichever host is named: no flag prints
# what the references resolve to today, `--check` reads and reports and never
# writes a file, and `--write` is the only mode that edits a pins file.
#
# No host pins its base. units/platform/state/pins.env tracks a uCore stream tag and
# hosts/laptop/pins.env the fedora-bootc release tag; each build resolves that
# tag and records the digest in the image's
# org.opencontainers.image.base.digest label, so there is no base pin to refresh
# and nothing here writes one -- quay and ghcr collect the manifests behind a
# pinned digest within hours, and writing it down is what used to rot a build
# into `manifest unknown`. The digest printed below answers "what would the next
# build get today" and is information only: a build that cannot resolve the tag
# fails where this script only reports.
#
# The one pin a refresh moves is the laptop's NymVPN release, and it is the only
# question `--check` can answer with drift. That tag carries the daemon, the CLI
# and the SOCKS5 proxy as a tarball per architecture, hashed from the release's
# own checksums.txt, which is what the Containerfile verifies the tarball
# against: a release page that changes under the pin breaks the build instead of
# slipping a binary in. Nym signs no Linux asset, so that hash is reproducibility,
# not authenticity: read the release notes before running --write.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)

host=''
mode=print
for arg in "$@"; do
  case $arg in
    --check | --write)
      if [[ $mode != print ]]; then
        echo "refresh-pins.sh: --check and --write are one at a time" >&2
        exit 2
      fi
      mode=${arg#--}
      ;;
    server | edge | laptop)
      if [[ -n $host ]]; then
        echo "refresh-pins.sh: one host at a time (already $host)" >&2
        exit 2
      fi
      host=$arg
      ;;
    -h | --help)
      sed -n '2,6p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "usage: refresh-pins.sh [server|edge|laptop] [--check|--write]" >&2
      exit 2
      ;;
  esac
done
host=${host:-server}

# Everything that differs between the hosts is named here: which pins file holds
# the base, and -- below -- which mover, if any, a refresh may rewrite.
case $host in
  server | edge)
    pins_file=$repo/units/platform/state/pins.env
    ;;
  laptop)
    pins_file=$repo/hosts/laptop/pins.env
    ;;
esac
pins_name=${pins_file#"$repo"/}
# shellcheck source=/dev/null
source "$pins_file"

case $host in
  server) base_var=UCORE_IMAGE ;;
  edge) base_var=EDGE_IMAGE ;;
  laptop) base_var=BASE_IMAGE ;;
esac
base=${!base_var}

# The base is a stream tag on every host. `:latest` tracks a release nobody
# chose and a digest rots, so both are refused here as the build refuses them.
case $base in
  *:latest)
    echo "refresh-pins.sh: $base_var must be a stream tag, not :latest: $base" >&2
    exit 2
    ;;
  *@sha256:*)
    echo "refresh-pins.sh: $base_var must be a stream tag, not a digest: $base" >&2
    exit 2
    ;;
  *:*) ;;
  *)
    echo "refresh-pins.sh: $base_var is not a tagged reference: $base" >&2
    exit 2
    ;;
esac
# The laptop follows the Fedora release its image runs (FEDORA_VERSION); a tag
# that drifts from that knob would track a release nobody chose.
if [[ $host == laptop ]] && [[ $base != "quay.io/fedora/fedora-bootc:${FEDORA_VERSION}" ]]; then
  echo "refresh-pins.sh: BASE_IMAGE is not the fedora-bootc:${FEDORA_VERSION} release tag: $base" >&2
  exit 2
fi

# --- the base, informationally ---------------------------------------------

# skopeo reads the digest the tag resolves to right now. A host without it still
# has nothing to refresh -- the base is the tag -- so this degrades to the tag
# alone instead of failing the watchers.
digest=''
if command -v skopeo >/dev/null 2>&1; then
  if ! digest=$(skopeo inspect --format '{{.Digest}}' "docker://$base"); then
    echo "refresh-pins.sh: cannot read $base from the registry; a build would fail here too" >&2
    exit 2
  fi
  if [[ ! $digest =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "refresh-pins.sh: the registry returned no usable digest for $base: $digest" >&2
    exit 2
  fi
else
  echo "refresh-pins.sh: skopeo is not installed; install skopeo to read $base's digest" >&2
  echo "refresh-pins.sh: the base is a tag ($base); no pin needs refreshing" >&2
fi

# --- the movers ------------------------------------------------------------

# The NymVPN release: some stable tags carry an F-Droid APK alone and a
# prerelease is never a candidate, so the assets decide -- the newest release
# with a Linux core tarball wins. Only the laptop carries this pin.
nym_latest=''
if [[ $host == laptop ]]; then
  for tool in curl jq; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "refresh-pins.sh: $tool is not installed" >&2
      exit 2
    fi
  done

  nym_repo=nymtech/nym-vpn-client
  curl_opts=(--fail --silent --show-error --location --proto '=https'
    --retry 3 --connect-timeout 10 --max-time 300)
  api=(-H 'Accept: application/vnd.github+json')
  if [[ -n ${GITHUB_TOKEN:-} ]]; then
    api+=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
  fi

  if ! releases=$(curl "${curl_opts[@]}" "${api[@]}" \
    "https://api.github.com/repos/${nym_repo}/releases?per_page=30"); then
    echo "refresh-pins.sh: cannot list ${nym_repo} releases" >&2
    exit 2
  fi
  nym_tag=$(printf '%s' "$releases" | jq -r '
      .[]
      | select(.draft | not)
      | select(.prerelease | not)
      | select(.tag_name | test("^nym-vpn-v[0-9]+\\.[0-9]+\\.[0-9]+$"))
      | select([.assets[].name] | any(test("_linux_x86_64\\.tar\\.gz$")))
      | [.tag_name, .published_at] | @tsv' |
    sort -k2,2r | head -n1 | cut -f1)
  if [[ ! $nym_tag =~ ^nym-vpn-v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "refresh-pins.sh: no stable ${nym_repo} release carries a Linux tarball" >&2
    exit 2
  fi
  nym_latest=${nym_tag#nym-vpn-v}

  # A yanked release must not rewrite the pin backwards; the bump is reviewed by
  # a human anyway, so refuse instead of guessing.
  if [[ $NYM_VERSION != "$nym_latest" ]] &&
    [[ $(printf '%s\n%s\n' "$NYM_VERSION" "$nym_latest" | sort -V | tail -n1) == "$NYM_VERSION" ]]; then
    echo "refresh-pins.sh: pinned ${NYM_VERSION} is newer than ${nym_latest}; not downgrading" >&2
    exit 2
  fi

  if ! sums=$(curl "${curl_opts[@]}" \
    "https://github.com/${nym_repo}/releases/download/${nym_tag}/checksums.txt"); then
    echo "refresh-pins.sh: cannot read ${nym_tag} checksums.txt" >&2
    exit 2
  fi
  hash_of() {
    printf '%s\n' "$sums" | awk -v want="$1" '$2 == want { print $1 }'
  }
  nym_amd=$(hash_of "nym-vpn-core-v${nym_latest}_linux_x86_64.tar.gz")
  nym_arm=$(hash_of "nym-vpn-core-v${nym_latest}_linux_aarch64.tar.gz")
  for hash in "$nym_amd" "$nym_arm"; do
    if [[ ! $hash =~ ^[0-9a-f]{64}$ ]]; then
      echo "refresh-pins.sh: ${nym_tag} checksums.txt has no usable hash for a core tarball" >&2
      exit 2
    fi
  done
fi

drift=false
[[ $host == laptop && $NYM_VERSION != "$nym_latest" ]] && drift=true

# --- modes -----------------------------------------------------------------

case $mode in
  print)
    if [[ -z $digest ]]; then
      printf '%s\n' "$base"
    else
      printf '%s@%s\n' "$base" "$digest"
    fi
    ;;
  check)
    # Drift is a question only a pin can answer: a base tag is current by
    # construction, so a host with no mover has nothing to report.
    if [[ $host != laptop ]]; then
      printf '%s: current (base %s resolves to %s)\n' "$pins_name" "$base" "${digest:-unresolved}"
      exit 0
    fi
    if ! $drift; then
      printf '%s: current (nym %s; base %s resolves to %s)\n' \
        "$pins_name" "$NYM_VERSION" "$base" "${digest:-unresolved}"
      exit 0
    fi
    printf '%s: newer NymVPN release available\n  pinned:  %s\n  current: %s\n' \
      "$pins_name" "$NYM_VERSION" "$nym_latest"
    exit 1
    ;;
  write)
    if [[ $host != laptop ]]; then
      echo "refresh-pins.sh: $pins_name tracks the tag; nothing to write" >&2
      exit 0
    fi
    if ! $drift; then
      printf '%s: unchanged (nym %s)\n' "$pins_name" "$NYM_VERSION"
      exit 0
    fi
    # sed cannot create a line, so a pins.env missing a key would "succeed"
    # while writing nothing.
    for key in NYM_VERSION NYM_SHA256_AMD64 NYM_SHA256_ARM64; do
      if ! grep -q "^${key}=" "$pins_file"; then
        echo "refresh-pins.sh: $pins_name has no ${key} line" >&2
        exit 2
      fi
    done
    sed -i -e "s|^NYM_VERSION=.*|NYM_VERSION=$nym_latest|" \
      -e "s|^NYM_SHA256_AMD64=.*|NYM_SHA256_AMD64=$nym_amd|" \
      -e "s|^NYM_SHA256_ARM64=.*|NYM_SHA256_ARM64=$nym_arm|" \
      "$pins_file"
    printf '%s: NYM_VERSION=%s\n' "$pins_name" "$nym_latest"
    ;;
esac
