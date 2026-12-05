#!/usr/bin/env bash
# Build, inspect, and preflight the throwaway system extension used by the T1
# spike (SDLC #1234). It ships in no image: it exists to prove the merge
# mechanics before a single workload unit moves.
#
#   scripts/sysext-spike.sh check
#   scripts/sysext-spike.sh build [--out DIR] [--name NAME]
#   scripts/sysext-spike.sh inspect <ddi.raw>
#
# `build` generates a self-signed key and certificate in DIR; they are throwaway.
# The host proof merges with `--image-policy=root=verity`, which checks the
# verity hash and ignores the signature. That is a weaker check on a throwaway
# key and never the policy of a real merge, which is `root=signed` (SDLC #1344).
set -euo pipefail

usage() {
  printf 'usage: %s check|build [--out DIR] [--name NAME]|inspect <ddi.raw>\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-spike: %s\n' "$*" >&2
  exit 2
}

preflight() {
  local missing=0 tool
  for tool in systemd-repart openssl mkfs.erofs; do
    command -v "$tool" >/dev/null && continue
    printf 'sysext-spike: %s is missing\n' "$tool" >&2
    if [[ $tool == mkfs.erofs ]]; then
      printf 'install: sudo dnf install --transient erofs-utils (bootc) or sudo apt-get install erofs-utils (CI)\n' >&2
    fi
    missing=1
  done
  ((missing == 0)) || return 2
}

fixture() { # <src> <name>
  local src=$1 name=$2
  install -d "$src/usr/lib/systemd/system" "$src/usr/lib/extension-release.d"
  cat >"$src/usr/lib/systemd/system/sysext-spike.service" <<'EOF'
[Unit]
Description=sysext spike (T1)

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/true

[Install]
WantedBy=multi-user.target
EOF
  # The release file must match the image name and the host os-release. uCore is
  # Fedora; a host whose ID differs edits this line for the spike.
  printf 'ID=fedora\nVERSION_ID=45\n' \
    >"$src/usr/lib/extension-release.d/extension-release.$name"
}

build_ddi() { # <out> <name>
  local out=$1 name=$2 src key cert
  src=$out/src
  key=$out/sysext-key.pem
  cert=$out/sysext-cert.pem
  install -d "$out"
  fixture "$src" "$name"
  if [[ ! -s $key || ! -s $cert ]]; then
    openssl req -x509 -newkey rsa:2048 -keyout "$key" -out "$cert" -days 1 -nodes \
      -subj '/CN=sysext-spike' >/dev/null 2>&1
  fi
  systemd-repart --make-ddi=sysext --copy-source="$src" \
    --private-key="$key" --certificate="$cert" "$out/$name.sysext.raw"
  printf '%s\n' "$out/$name.sysext.raw"
}

inspect_ddi() { # <raw>
  local raw=$1
  [[ -s $raw ]] || die "no such image: $raw"
  sfdisk -d "$raw" | grep -E 'root|verity'
}

cmd=${1:-}
shift || true
case $cmd in
  check) preflight ;;
  build)
    out=.
    name=spike
    while (($#)); do
      case $1 in
        --out)
          [[ $# -ge 2 ]] || die '--out needs a directory'
          out=$2
          shift
          ;;
        --name)
          [[ $# -ge 2 ]] || die '--name needs a name'
          name=$2
          shift
          ;;
        *) die "unknown argument: $1" ;;
      esac
      shift
    done
    preflight
    build_ddi "$out" "$name"
    ;;
  inspect)
    (($# == 1)) || die 'inspect needs exactly one image'
    inspect_ddi "$1"
    ;;
  *)
    usage
    exit 2
    ;;
esac
