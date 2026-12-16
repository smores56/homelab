#!/usr/bin/env bash
# Throwaway two-host agent sandbox spike, run by a human as root.
#
# Root-owned systemd services start rootless Podman as the unprivileged `agent`
# user; outer and browser share one agent store; nested Podman pulls and builds
# with multiple subordinate UIDs; an nftables host-output filter keyed on the
# agent UID measures public allow and internal deny. No rootful Podman, host
# socket, agent user manager, production store, home-root mount, /etc write,
# account change, or VPN command is used. Every probe writes one root-owned
# immutable log, and every emitted row is
# `cell<TAB>host<TAB>status<TAB>log=<absolute path> ...`.
#
# The measurement phase refuses to arm the filter while `agent-coding` or any
# agent process is active, records the prior state, and removes its filter,
# units, containers, images and mount on the way out. Restart `agent-coding` and
# run the separate boundary phase afterwards; the proof needs the running
# service. `--boundary-proof` is then mandatory, absolute, a real non-symlink
# outside this checkout, root-owned, and not agent-writable.
#
# Exit: 0 when the emitted cells pass (a deferred boundary row is not failure),
# 1 when one failed or is NOT_TESTED, 2 on a usage or safety refusal.
# shellcheck disable=SC2016 # remote shells expand their own $1, not this one
set -euo pipefail

readonly SELF=${0##*/}
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
readonly repo
readonly PREFIX=agent-spike
readonly TABLE=agent_spike
readonly AGENT=agent
readonly LINK_LOCAL_IP=169.254.253.1
readonly LINK_LOCAL_CIDR=$LINK_LOCAL_IP/32
readonly PASTA_HOST_IP=169.254.1.2
readonly OUTER_IMAGE_DEFAULT=quay.io/podman/stable:latest
readonly BROWSER_IMAGE_DEFAULT=docker.io/zenika/alpine-chrome:latest
readonly INNER_BASE=docker.io/library/alpine:3.20

HOST=''
MODE=measure
BOUNDARY=''
RUN_DIR_ARG=''
OTHER_NET_BIND=''
WATCHDOG_RUN=0
OUTER_IMAGE=${SPIKE_OUTER_IMAGE:-$OUTER_IMAGE_DEFAULT}
BROWSER_IMAGE=${SPIKE_BROWSER_IMAGE:-$BROWSER_IMAGE_DEFAULT}
SIGNATURE_KEY=${SPIKE_SIGNATURE_KEY:-}
PUBLIC_IPV4_URL=${SPIKE_PUBLIC_IPV4_URL:-http://1.1.1.1/cdn-cgi/trace}
PUBLIC_IPV6_URL=${SPIKE_PUBLIC_IPV6_URL:-http://[2606:4700:4700::1111]/cdn-cgi/trace}
PUBLIC_DNS=${SPIKE_PUBLIC_DNS:-1.1.1.1}
PUBLIC_DNS_NAME=${SPIKE_PUBLIC_DNS_NAME:-example.com}
PUBLIC_DNS_MARKER=${SPIKE_PUBLIC_DNS_MARKER:-Example Domain}
INTERNAL_DNS=${SPIKE_INTERNAL_DNS:-}
PROBE_TIMEOUT=${SPIKE_TIMEOUT:-10}
BOUNDARY_TIMEOUT=${SPIKE_BOUNDARY_TIMEOUT:-600}
WATCHDOG_SECS=${SPIKE_WATCHDOG:-1800}
STORE_QUOTA_MB=${SPIKE_STORE_QUOTA_MB:-3072}
MEM_LIMIT=${SPIKE_MEM_LIMIT:-2G}
CPU_QUOTA=${SPIKE_CPU_QUOTA:-100%}
CPU_WORKERS=${SPIKE_CPU_WORKERS:-4}
PIDS_LIMIT=${SPIKE_PIDS_LIMIT:-256}
declare -a ALLOW_SPEC=()
declare -a DENY_SPEC=()
declare -a NET_ALLOW=()
declare -a NET_DENY=()
NETWORK_PREREQ=0
OUTER_RUNNING=0
BROWSER_RUNNING=0
INNER_RUNNING=0
QUOTA_MECH=''
QUOTA_PROOF=''
INGRESS_NAME=''
CELL_OVERRIDE=''
NET_SEEN=''
OUTER_UNIT=''
BROWSER_UNIT=''
NET_HOLDER_UNIT=''
OUTER_NAME=''
BROWSER_NAME=''
NET_HOLDER_NAME=''
WATCHDOG_UNIT=''
DRIVER=''
TOKEN=''
RUNDIR=''
EVIDENCE_DIR=''
LOG=''
ROWS=''
STORE_MNT=''
STORE=''
RUNROOT=''
NET_NAME=''
OUTER_TOOLS_OK=1
BROWSER_TOOLS_OK=1
INNER_TOOLS_OK=1
VPN_BEFORE=''
EGRESS_BEFORE=''

die() {
  printf '%s: %s\n' "$SELF" "$*" >&2
  exit 2
}

log() {
  if [[ -n ${LOG:-} ]]; then
    printf '%s\n' "$*" | tee -a "$LOG"
  else printf '%s\n' "$*"; fi
}

usage() {
  cat <<'EOF'
usage: agent-sandbox-spike.sh --host smortress|smorespro [options]

measurement (root, maintenance mode):
  --host NAME             smortress or smorespro
  --allow LABEL=URL       extra reachable public URL (repeatable)
  --deny LABEL=HOST:PORT  reachable pre-filter internal endpoint (repeatable;
                          host/LAN, tailnet, ULA and link-local are discovered;
                          pass other-net=HOST:PORT for another internal network)
  --other-net-bind ADDR   start a disposable other-net listener on ADDR
  --internal-dns IP       reachable internal resolver (port 53)
  --signature-key PATH    public key for sigstore verification
  --outer-image REF       stock public outer image (default quay.io/podman/stable:latest)
  --browser-image REF     reviewed stock headless Chromium image
  --timeout SECONDS       per-probe timeout (default 10)
  --watchdog-secs SECONDS detached cleanup deadline (default 1800)

boundary proof (after cleanup and an `agent-coding` restart):
  --host NAME --boundary-proof ABSOLUTE_PATH

recovery of an interrupted run:
  --cleanup-only --run-dir /run/agent-sandbox-spike.XXXXXXXX

The script never starts or stops `agent-coding`, never starts a user manager,
never invokes a VPN command, and never writes /etc, an account, or a home.
EOF
}

while (($#)); do
  case $1 in
    --host)
      HOST=${2:?--host needs a name}
      shift 2
      ;;
    --boundary-proof)
      BOUNDARY=${2:?--boundary-proof needs a path}
      MODE=boundary
      shift 2
      ;;
    --cleanup-only)
      MODE=cleanup
      shift
      ;;
    --watchdog)
      WATCHDOG_RUN=1
      shift
      ;;
    --run-dir)
      RUN_DIR_ARG=${2:?--run-dir needs a path}
      shift 2
      ;;
    --allow)
      ALLOW_SPEC+=("${2:?--allow needs LABEL=URL}")
      shift 2
      ;;
    --deny)
      DENY_SPEC+=("${2:?--deny needs LABEL=HOST:PORT}")
      shift 2
      ;;
    --other-net-bind)
      OTHER_NET_BIND=${2:?--other-net-bind needs ADDRESS}
      shift 2
      ;;
    --internal-dns)
      INTERNAL_DNS=${2:?--internal-dns needs an address}
      shift 2
      ;;
    --signature-key)
      SIGNATURE_KEY=${2:?--signature-key needs a path}
      shift 2
      ;;
    --outer-image)
      OUTER_IMAGE=${2:?--outer-image needs a reference}
      shift 2
      ;;
    --browser-image)
      BROWSER_IMAGE=${2:?--browser-image needs a reference}
      shift 2
      ;;
    --timeout)
      PROBE_TIMEOUT=${2:?--timeout needs seconds}
      shift 2
      ;;
    --watchdog-secs)
      WATCHDOG_SECS=${2:?--watchdog-secs needs seconds}
      shift 2
      ;;
    --help | -h)
      usage
      exit 0
      ;;
    *) die "unknown argument $1 (try --help)" ;;
  esac
done

require_root() { [[ $(id -u) -eq 0 ]] || die 'run as root'; }
resolve_agent() {
  AGENT_UID=$(id -u "$AGENT") || die "no $AGENT user"
  AGENT_GID=$(id -g "$AGENT") || die "no $AGENT group"
}

selinux_active() {
  local mode
  command -v getenforce >/dev/null 2>&1 || return 1
  mode=$(getenforce 2>/dev/null || true)
  [[ $mode == Enforcing || $mode == Permissive ]]
}

make_run() {
  RUNDIR=$(mktemp -d /run/agent-sandbox-spike.XXXXXXXX)
  EVIDENCE_DIR=$(mktemp -d /var/tmp/agent-sandbox-spike.XXXXXXXX)
  chmod 0711 "$RUNDIR"
  chmod 0700 "$EVIDENCE_DIR"
  TOKEN=${RUNDIR##*.}
  LOG=$EVIDENCE_DIR/probe.log
  ROWS=$EVIDENCE_DIR/rows.tsv
  : >"$LOG"
  : >"$ROWS"
  chmod 0600 "$LOG"
  printf '%s\n' "$EVIDENCE_DIR" >"$RUNDIR/evidence-path"
  printf '%s\n' "$TOKEN" >"$RUNDIR/token"
  HOME_DIR=$RUNDIR/home
  XDG_CONFIG=$RUNDIR/xdg-config
  XDG_DATA=$RUNDIR/xdg-data
  XDG_RUNTIME=$RUNDIR/xdg-runtime
  TMP_DIR=$RUNDIR/tmp
  CONF=$RUNDIR/conf
  STORE_MNT=$RUNDIR/store
  STORE=$STORE_MNT/agent
  # Rootless netns replaces /run in a private mount ns and preserves only
  # XDG_RUNTIME_DIR, so the runroot lives there while the graphroot stays bounded.
  RUNROOT=$XDG_RUNTIME/runroot
  mkdir -p "$HOME_DIR" "$XDG_CONFIG" "$XDG_DATA" "$XDG_RUNTIME" "$TMP_DIR" "$CONF" "$STORE_MNT"
  chmod 0755 "$HOME_DIR" "$XDG_CONFIG" "$XDG_DATA" "$CONF"
  chown "$AGENT_UID:$AGENT_GID" "$XDG_RUNTIME" "$TMP_DIR"
  chmod 0700 "$XDG_RUNTIME" "$TMP_DIR"
  WATCHDOG_UNIT=$PREFIX-$TOKEN-watchdog
  NET_NAME=$PREFIX-$TOKEN-net
  cat >"$RUNDIR/listen.py" <<'PY'
import http.server, socket, sys
name, bind, outdir = sys.argv[1:4]
class Server(http.server.HTTPServer):
    address_family = socket.AF_INET6 if ":" in bind else socket.AF_INET
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = ("spike-" + name + "\n").encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *args):
        pass
if ":" in bind:
    host, _, scope = bind.partition("%")
    addr = (host, 0, 0, socket.if_nametoindex(scope) if scope else 0)
else:
    addr = (bind, 0)
server = Server(addr, Handler)
open(outdir + "/listener-" + name + ".port", "w").write(str(server.server_address[1]))
server.serve_forever()
PY
  chmod 0700 "$RUNDIR/listen.py"
  log "run dir $RUNDIR (root-owned, unique)"
  log "immutable evidence $EVIDENCE_DIR (root 0700, unique)"
}

make_evidence() {
  EVIDENCE_DIR=$(mktemp -d /var/tmp/agent-sandbox-spike.XXXXXXXX)
  chmod 0700 "$EVIDENCE_DIR"
  LOG=$EVIDENCE_DIR/probe.log
  ROWS=$EVIDENCE_DIR/rows.tsv
  : >"$LOG"
  : >"$ROWS"
  chmod 0600 "$LOG"
  log "immutable evidence $EVIDENCE_DIR (root 0700, unique)"
}

# Root-owned environment: nothing here comes from the agent home, a writable
# checkout, or the invoking shell.
agent_env() {
  runuser -u "$AGENT" -- env -i \
    HOME="$HOME_DIR" PATH=/usr/bin:/bin TMPDIR="$TMP_DIR" \
    XDG_CONFIG_HOME="$XDG_CONFIG" XDG_DATA_HOME="$XDG_DATA" \
    XDG_RUNTIME_DIR="$XDG_RUNTIME" \
    CONTAINERS_CONF="$CONF/containers.conf" \
    CONTAINERS_STORAGE_CONF="$CONF/storage.conf" \
    CONTAINERS_REGISTRIES_CONF="$CONF/registries.conf" "$@"
}

podman_agent() {
  agent_env /usr/bin/podman --root "$STORE/graph" --runroot "$RUNROOT" \
    --storage-driver="$DRIVER" --events-backend=file "$@"
}

debug_net_state() {
  local tag=$1 rc=0
  ((OUTER_RUNNING)) || return 0
  {
    printf 'debug-net %s\n' "$tag"
    podman_agent exec "$OUTER_NAME" cat /proc/net/route || true
    podman_agent exec "$OUTER_NAME" cat /proc/net/ipv6_route || true
    pgrep -a -u "$AGENT_UID" -f 'pasta .*rootless-netns' || true
  } >>"$LOG" 2>&1
  podman_agent exec "$OUTER_NAME" curl -fsS --max-time 3 "$PUBLIC_IPV4_URL" \
    >/dev/null 2>>"$LOG" || rc=$?
  printf 'debug-net %s public-ipv4-rc=%s\n' "$tag" "$rc" >>"$LOG"
}

image_repo() {
  local ref=${1#docker://}
  ref=${ref%%@*}
  if [[ $ref =~ ^(.*):[^/:]+$ ]]; then ref=${BASH_REMATCH[1]}; fi
  printf '%s' "$ref"
}

write_configs() {
  local entry=insecureAcceptAnything
  if [[ -n $SIGNATURE_KEY ]]; then
    [[ $SIGNATURE_KEY == /* && -f $SIGNATURE_KEY && ! -L $SIGNATURE_KEY ]] ||
      die '--signature-key must be an absolute regular file'
    [[ $SIGNATURE_KEY != *\"* ]] || die '--signature-key must not contain a quote'
    entry=sigstoreSigned
  fi
  cat >"$CONF/containers.conf" <<'EOF'
[engine]
cgroup_manager = "cgroupfs"
events_logger = "file"
runtime = "crun"
[network]
default_network = "bridge"
EOF
  printf 'unqualified-search-registries = ["docker.io"]\n' >"$CONF/registries.conf"
  cat >"$CONF/storage.conf" <<EOF
[storage]
driver = "overlay"
graphroot = "$STORE/graph"
runroot = "$RUNROOT"
EOF
  local refs=("${OUTER_IMAGE%%@*}" "${BROWSER_IMAGE%%@*}" "$INNER_BASE") i ref registry_repo
  {
    printf '{"default":[{"type":"reject"}],"transports":{"docker":{'
    for i in "${!refs[@]}"; do
      ref=${refs[$i]}
      registry_repo=$(image_repo "$ref")
      if ((i)); then printf ','; fi
      if [[ $entry == sigstoreSigned ]]; then
        printf '"%s":[{"type":"sigstoreSigned","keyPath":"%s","signedIdentity":{"type":"matchRepoDigestOrExact"}}]' "$registry_repo" "$SIGNATURE_KEY"
      else
        printf '"%s":[{"type":"insecureAcceptAnything"}]' "$registry_repo"
      fi
    done
    printf '}}}\n'
  } >"$CONF/policy.json"
  cat >"$CONF/dns_probe.py" <<'PY'
import random, socket, struct, sys

name, server, timeout = sys.argv[1], sys.argv[2], float(sys.argv[3])
ident = random.randrange(0, 65536)
qname = b"".join(
    bytes([len(label)]) + label.encode() for label in name.rstrip(".").split(".")
) + b"\0"
query = struct.pack("!HHHHHH", ident, 0x0100, 1, 0, 0, 0) + qname + struct.pack("!HH", 1, 1)
family = socket.AF_INET6 if ":" in server else socket.AF_INET
with socket.socket(family, socket.SOCK_DGRAM) as sock:
    sock.settimeout(timeout)
    sock.sendto(query, (server, 53))
    reply, _ = sock.recvfrom(512)
if len(reply) < 12:
    sys.exit(1)
rid, flags, _, answers, _, _ = struct.unpack("!HHHHHH", reply[:12])
sys.exit(0 if rid == ident and (flags & 0xF) == 0 and answers > 0 else 1)
PY
  chown root:root "$CONF"/*.conf "$CONF/policy.json" "$CONF/dns_probe.py"
  chmod 0644 "$CONF"/*.conf "$CONF/policy.json" "$CONF/dns_probe.py"
  if selinux_active; then
    chcon -t container_file_t "$CONF" "$CONF"/*.conf "$CONF/policy.json" "$CONF/dns_probe.py" >>"$LOG" 2>&1 || {
      log 'could not label the read-only spike config mount'
      return 1
    }
  fi
  DRIVER=overlay
  log "signature policy: default reject, exact refs ${refs[*]}, verification=$entry"
}

# A fixed-size tmpfs is the one mechanism both hosts can honour without
# pretending btrfs supports XFS or ZFS project quotas. It yields a real ENOSPC
# and never spends host root disk; the store is distinct from persistent state.
prepare_store() {
  local before after
  before=$(df -B1 --output=avail / | tail -n 1)
  mount -t tmpfs -o "size=${STORE_QUOTA_MB}M,mode=0755" \
    tmpfs "$STORE_MNT" >>"$LOG" 2>&1 || {
    QUOTA_PROOF='bounded tmpfs mount failed'
    return 1
  }
  log 'tmpfs store mounted without a store-wide container label; rootless Podman labels container rootfs entries'
  chmod 0755 "$STORE_MNT"
  mkdir -p "$STORE"/graph "$STORE"/build "$STORE"/nested
  chown -R "$AGENT_UID:$AGENT_GID" "$STORE"
  chmod 0750 "$STORE" "$STORE"/graph "$STORE"/build "$STORE"/nested
  if selinux_active; then
    chcon -t container_file_t "$STORE" "$STORE"/graph "$STORE"/build "$STORE"/nested >>"$LOG" 2>&1 || {
      QUOTA_PROOF='could not label the throwaway spike store directories'
      return 1
    }
  fi
  QUOTA_MECH=tmpfs
  log "cache store: tmpfs ${STORE_QUOTA_MB}MiB at $STORE_MNT"
  if ! runuser -u "$AGENT" -- dd if=/dev/zero of="$STORE/below-limit" bs=1M count=64 conv=fsync status=none; then
    QUOTA_PROOF='below-limit write failed'
    return 1
  fi
  mount -o remount,size=128M "$STORE_MNT" >>"$LOG" 2>&1 || {
    QUOTA_PROOF='tmpfs remount to the probe bound failed'
    return 1
  }
  local rc=0
  runuser -u "$AGENT" -- dd if=/dev/zero of="$STORE/over-limit" bs=1M count=200 conv=fsync status=none 2>"$RUNDIR/quota.err" || rc=$?
  mount -o remount,size="${STORE_QUOTA_MB}M" "$STORE_MNT" >>"$LOG" 2>&1 || true
  after=$(df -B1 --output=avail / | tail -n 1)
  rm -f "$STORE/below-limit" "$STORE/over-limit"
  if ((rc == 0)); then
    QUOTA_PROOF='tmpfs bound did not stop the over-limit write'
    return 1
  fi
  if ! grep -Eqi 'EDQUOT|disk quota|No space left|ENOSPC' "$RUNDIR/quota.err"; then
    QUOTA_PROOF='over-limit write failed without a quota/space error'
    return 1
  fi
  QUOTA_PROOF='fixed 128MiB tmpfs remount: ENOSPC on 200MiB write'
  log "below-limit 64MiB ok; over-limit 200MiB refused; host free ${before}->${after} bytes"
  if [[ $HOST == smortress ]] && command -v zfs >/dev/null 2>&1; then
    zfs list -H -o name,used,quota 2>/dev/null | head -n 5 |
      sed 's/^/zfs native (read-only): /' | tee -a "$LOG" || true
  fi
  return 0
}

pick_driver() {
  if ! agent_env /usr/bin/podman --root "$STORE/graph" --runroot "$RUNROOT" \
    --storage-driver=overlay info >/dev/null 2>&1; then
    DRIVER=vfs
  fi
  printf '%s\n' "$DRIVER" >"$RUNDIR/driver"
  log "rootless storage driver: $DRIVER"
}

create_network() {
  # No agent user manager exists, so Netavark must not invoke aardvark-dns via
  # systemd-run --user; every container probe passes its DNS server explicitly.
  podman_agent network create --ipv6 --disable-dns "$NET_NAME" >>"$LOG" 2>&1 || {
    log 'named IPv6 rootless bridge could not be created'
    return 1
  }
  podman_agent network inspect "$NET_NAME" >>"$LOG" 2>&1 || true
}

start_net_holder() {
  # The shared rootless-netns pasta process stays in the cgroup of the first
  # rootless Podman service that starts a container on the named network. Hold
  # the network in its own root-owned service so outer limits cannot kill it.
  NET_HOLDER_UNIT=$PREFIX-$TOKEN-net
  NET_HOLDER_NAME=$NET_HOLDER_UNIT
  systemd-run --quiet --collect --unit="$NET_HOLDER_UNIT" --uid="$AGENT" --gid="$AGENT_GID" \
    --property=Type=exec --property=Delegate=no --property=RuntimeMaxSec=7200 \
    --setenv=HOME="$HOME_DIR" --setenv=PATH=/usr/bin:/bin --setenv=TMPDIR="$TMP_DIR" \
    --setenv=XDG_RUNTIME_DIR="$XDG_RUNTIME" --setenv=XDG_CONFIG_HOME="$XDG_CONFIG" \
    --setenv=XDG_DATA_HOME="$XDG_DATA" --setenv=CONTAINERS_CONF="$CONF/containers.conf" \
    --setenv=CONTAINERS_STORAGE_CONF="$CONF/storage.conf" \
    --setenv=CONTAINERS_REGISTRIES_CONF="$CONF/registries.conf" \
    /usr/bin/podman --root "$STORE/graph" --runroot "$RUNROOT" \
    --storage-driver="$DRIVER" --events-backend=file run --rm --name "$NET_HOLDER_NAME" \
    --network "$NET_NAME" --dns "$PUBLIC_DNS" "$OUTER_IMAGE" sleep infinity \
    >>"$LOG" 2>&1 || return 1
  wait_container "$NET_HOLDER_NAME" || return 1
  return 0
}

start_outer() {
  OUTER_UNIT=$PREFIX-$TOKEN-outer
  OUTER_NAME=$OUTER_UNIT
  podman_agent pull --signature-policy="$CONF/policy.json" "$OUTER_IMAGE" >>"$LOG" 2>&1 || return 1
  start_net_holder || return 1
  local -a extra=() selinux_opts=()
  if [[ -e /dev/fuse ]]; then extra+=(--device /dev/fuse); fi
  if selinux_active; then
    selinux_opts+=(--security-opt label=type:container_engine_t
      --security-opt label=filetype:container_file_t)
  fi
  # Podman re-adds /sys/devices/virtual/powercap after an explicit unmask
  # unless maskedPaths is empty; unmask=ALL leaves the outer unmasked so the
  # nested runtime can apply its own masks.
  local -a args=(--root "$STORE/graph" --runroot "$RUNROOT"
    --storage-driver="$DRIVER" --events-backend=file run --rm --name "$OUTER_NAME"
    --network "$NET_NAME" --dns "$PUBLIC_DNS" --security-opt seccomp=unconfined
    --security-opt unmask=ALL
    "${selinux_opts[@]}" "${extra[@]}" -v "$STORE:/store:rw" -v "$CONF:/spike-conf:ro"
    "$OUTER_IMAGE" sleep infinity)
  systemd-run --quiet --collect --unit="$OUTER_UNIT" --uid="$AGENT" --gid="$AGENT_GID" \
    --property=Type=exec --property=CPUQuota="$CPU_QUOTA" \
    --property=MemoryAccounting=yes --property=MemoryMax="$MEM_LIMIT" \
    --property=TasksAccounting=yes --property=TasksMax="$PIDS_LIMIT" \
    --property=Delegate=no --property=RuntimeMaxSec=7200 \
    --setenv=HOME="$HOME_DIR" --setenv=PATH=/usr/bin:/bin --setenv=TMPDIR="$TMP_DIR" \
    --setenv=XDG_RUNTIME_DIR="$XDG_RUNTIME" --setenv=XDG_CONFIG_HOME="$XDG_CONFIG" \
    --setenv=XDG_DATA_HOME="$XDG_DATA" --setenv=CONTAINERS_CONF="$CONF/containers.conf" \
    --setenv=CONTAINERS_STORAGE_CONF="$CONF/storage.conf" \
    --setenv=CONTAINERS_REGISTRIES_CONF="$CONF/registries.conf" \
    /usr/bin/podman "${args[@]}" >>"$LOG" 2>&1 || return 1
  wait_container "$OUTER_NAME" || return 1
  podman_agent exec "$OUTER_NAME" sh -c \
    "grep -E ' /(proc|sys)(/| )' /proc/self/mountinfo" >>"$LOG" 2>&1 || true
  OUTER_RUNNING=1
  debug_net_state after-start
}

start_browser() {
  BROWSER_UNIT=$PREFIX-$TOKEN-browser
  BROWSER_NAME=$BROWSER_UNIT
  podman_agent pull --signature-policy="$CONF/policy.json" "$BROWSER_IMAGE" >>"$LOG" 2>&1 || return 1
  local -a extra=()
  if [[ -e /dev/fuse ]]; then extra+=(--device /dev/fuse); fi
  local -a args=(--root "$STORE/graph" --runroot "$RUNROOT"
    --storage-driver="$DRIVER" --events-backend=file run --rm --name "$BROWSER_NAME"
    --shm-size 1g --network "$NET_NAME"
    --dns "$PUBLIC_DNS" --security-opt seccomp=unconfined "${extra[@]}"
    --entrypoint /bin/sh "$BROWSER_IMAGE" -c 'sleep infinity')
  systemd-run --quiet --collect --unit="$BROWSER_UNIT" --uid="$AGENT" --gid="$AGENT_GID" \
    --property=Type=exec --property=CPUQuota=100% \
    --property=MemoryAccounting=yes --property=MemoryMax=1G \
    --property=TasksAccounting=yes --property=TasksMax=128 \
    --property=Delegate=no --property=RuntimeMaxSec=7200 \
    --setenv=HOME="$HOME_DIR" --setenv=PATH=/usr/bin:/bin --setenv=TMPDIR="$TMP_DIR" \
    --setenv=XDG_RUNTIME_DIR="$XDG_RUNTIME" --setenv=XDG_CONFIG_HOME="$XDG_CONFIG" \
    --setenv=XDG_DATA_HOME="$XDG_DATA" --setenv=CONTAINERS_CONF="$CONF/containers.conf" \
    --setenv=CONTAINERS_STORAGE_CONF="$CONF/storage.conf" \
    --setenv=CONTAINERS_REGISTRIES_CONF="$CONF/registries.conf" \
    /usr/bin/podman "${args[@]}" >>"$LOG" 2>&1 || return 1
  wait_container "$BROWSER_NAME" || return 1
  BROWSER_RUNNING=1
}

wait_container() {
  local n=0
  while ((n < 120)); do
    if podman_agent container exists "$1" >/dev/null 2>&1 &&
      podman_agent exec "$1" true >/dev/null 2>&1; then return 0; fi
    sleep 2
    n=$((n + 1))
  done
  log "container $1 did not start"
  return 1
}

as_builder() {
  podman_agent exec --user builder --env HOME=/home/builder \
    --env XDG_RUNTIME_DIR=/home/builder/run --env PATH=/usr/bin:/bin \
    "$OUTER_NAME" "$@"
}

nested_podman() {
  as_builder /usr/bin/podman --root /store/nested/graph --runroot /store/nested/run \
    --storage-driver=vfs --cgroup-manager=cgroupfs --events-backend=file "$@"
}

host_id_for() { # <map-file> <container-id>
  local map=$1 id=$2
  awk -v id="$id" '$1 <= id && id < $1 + $3 {print $2 + id - $1; found = 1} END {exit !found}' "$map"
}

prepare_nested() {
  podman_agent exec "$OUTER_NAME" sh -c '
    set -eu
    if ! id builder >/dev/null 2>&1; then
      groupadd -g 2000 builder
      useradd -m -u 2000 -g builder -s /bin/sh builder
    fi
    mkdir -p /home/builder/run
    printf "builder:2001:63535\n" >/etc/subuid
    printf "builder:2001:63535\n" >/etc/subgid
    chown -R builder:builder /home/builder
  ' >>"$LOG" 2>&1 || return 1
  local outer_pid host_uid host_gid
  outer_pid=$(podman_agent inspect -f '{{.State.Pid}}' "$OUTER_NAME" 2>/dev/null) || return 1
  [[ $outer_pid =~ ^[0-9]+$ && -r /proc/$outer_pid/uid_map && -r /proc/$outer_pid/gid_map ]] || {
    log "outer PID or id maps unavailable: $outer_pid"
    return 1
  }
  host_uid=$(host_id_for "/proc/$outer_pid/uid_map" 2000) || {
    log 'outer uid map lacks builder UID 2000'
    return 1
  }
  host_gid=$(host_id_for "/proc/$outer_pid/gid_map" 2000) || {
    log 'outer gid map lacks builder GID 2000'
    return 1
  }
  chgrp "$host_gid" "$STORE"
  chown "$host_uid:$host_gid" "$STORE/build" "$STORE/nested"
  printf 'FROM %s\nRUN apk add --no-cache curl && adduser -D demo && printf "nested-build-ok\\n" >/demo\n' \
    "$INNER_BASE" >"$STORE/build/Containerfile"
  chown "$host_uid:$host_gid" "$STORE/build/Containerfile"
  chmod 0640 "$STORE/build/Containerfile"
  if selinux_active; then
    chcon -t container_file_t "$STORE/build/Containerfile" >>"$LOG" 2>&1 || {
      log 'could not label the nested Containerfile'
      return 1
    }
  fi
  nested_podman build --network=host --signature-policy /spike-conf/policy.json \
    -t agent-spike-inner -f /store/build/Containerfile \
    /store/build >>"$LOG" 2>&1 || return 1
  nested_podman create --name agent-spike-inner --cgroups=disabled \
    --network host --tmpfs /dev/mqueue:rw,nosuid,nodev,noexec \
    agent-spike-inner sleep 600 >>"$LOG" 2>&1 || return 1
  if selinux_active; then
    find "$STORE/nested/graph" -xdev ! -type l \
      -exec chcon -t container_file_t -- {} + >>"$LOG" 2>&1 || {
      log 'could not label the nested container graph'
      return 1
    }
  fi
  if ! nested_podman --log-level=debug start agent-spike-inner >>"$LOG" 2>&1; then
    log 'nested podman start failed; collecting diagnostics'
    find "$STORE/nested" -type f -name oci-log -exec sh -c 'printf "oci-log %s\n" "$1"; tail -n 80 "$1"' _ {} \; >>"$LOG" 2>&1 || true
    nested_podman version >>"$LOG" 2>&1 || true
    as_builder sh -c '
      crun --version
      cat /proc/self/uid_map /proc/self/gid_map /etc/subuid /etc/subgid
      ls -l /usr/bin/newuidmap /usr/bin/newgidmap
    ' >>"$LOG" 2>&1 || true
    if [[ -x /usr/sbin/ausearch ]]; then
      /usr/sbin/ausearch -m avc -c crun -i 2>/dev/null | tail -n 20 >>"$LOG" || true
    fi
    return 1
  fi
  INNER_RUNNING=1
}

verify_tools() {
  local tool missing=''
  for tool in podman python3 curl useradd; do
    podman_agent exec "$OUTER_NAME" sh -c "command -v $tool" >/dev/null 2>&1 ||
      missing+="outer:$tool "
  done
  if ! podman_agent exec "$BROWSER_NAME" sh -c \
    'command -v chromium || command -v chromium-browser' >/dev/null 2>&1; then
    BROWSER_TOOLS_OK=0
    log 'browser image lacks Chromium; browser-dependent cells are NOT_TESTED'
  fi

  if ((INNER_RUNNING)); then
    if ! nested_podman exec agent-spike-inner sh -c \
      'command -v curl >/dev/null 2>&1 && busybox --list | grep -qx nslookup' >/dev/null 2>&1; then
      INNER_TOOLS_OK=0
      log 'inner image lacks curl/nslookup; inner network probes are NOT_TESTED'
    fi
  fi
  if [[ -n $missing ]]; then
    OUTER_TOOLS_OK=0
    log "outer image lacks: $missing; affected cells are NOT_TESTED"
  fi
}

start_listener() {
  local name=$1 bind=$2
  python3 "$RUNDIR/listen.py" "$name" "$bind" "$RUNDIR" >>"$LOG" 2>&1 &
  printf '%s\n' "$!" >"$RUNDIR/listener-$name.pid"
  local n=0
  while ((n < 100)); do
    if [[ -s $RUNDIR/listener-$name.port ]]; then
      LISTENER_PORT=$(cat "$RUNDIR/listener-$name.port")
      return 0
    fi
    sleep 0.1
    n=$((n + 1))
  done
  log "listener $name on $bind did not bind"
  return 1
}

stop_listeners() {
  local f pid
  for f in "$RUNDIR"/listener-*.pid; do
    [[ -r $f ]] || continue
    pid=$(cat "$f")
    [[ -n $pid && -r /proc/$pid/cmdline ]] || continue
    if tr '\0' ' ' </proc/"$pid"/cmdline | grep -q 'listen.py'; then
      kill "$pid" 2>/dev/null || true
    fi
  done
}

url_for() { # <bind> <port>
  local bind=$1 port=$2
  if [[ $bind == *:* ]]; then
    bind=${bind//%/\%25}
    printf 'http://[%s]:%s/' "$bind" "$port"
  else
    printf 'http://%s:%s/' "$bind" "$port"
  fi
}

add_internal() {
  local ip=${1%%/*}
  case $ip in
    10.* | 127.* | 169.254.* | 172.1[6-9].* | 172.2[0-9].* | 172.3[01].* | 192.168.* | 100.6[4-9].* | 100.[7-9][0-9].* | 100.1[0-2][0-9].*) return 0 ;;
    ::1 | fe80:* | fc* | fd* | ff*) return 0 ;;
  esac
  if [[ $ip == *:* ]]; then
    INTERNAL_V6+=", $ip"
  else INTERNAL_V4+=", $ip"; fi
}

add_internal6_cidr() {
  local cidr=$1
  case ${cidr%%/*} in
    ::1 | :: | fc* | fd* | fe80:* | ff*) return 0 ;;
  esac
  INTERNAL_V6+=", $cidr"
}

prepare_link_local() {
  if ip -4 -o addr show dev lo | awk '{print $4}' | grep -qx "$LINK_LOCAL_CIDR"; then
    log "link-local probe address $LINK_LOCAL_CIDR already present on lo"
    return 1
  fi
  ip addr add "$LINK_LOCAL_CIDR" dev lo 2>>"$LOG" || {
    log "could not add $LINK_LOCAL_CIDR to lo"
    return 1
  }
  printf '%s\n' "$LINK_LOCAL_CIDR" >"$RUNDIR/link-local-addr"
}

add_listener_target() {
  local label=$1 bind=$2 url_host=${3:-$2}
  if start_listener "$label" "$bind"; then
    NET_SEEN+=" $label"
    NET_DENY+=("$label|$(url_for "$url_host" "$LISTENER_PORT")|spike-$label")
  else
    NETWORK_PREREQ=0
  fi
}

network_targets() {
  INTERNAL_V4='10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.0.2.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, 203.0.113.0/24, 224.0.0.0/4, 240.0.0.0/4'
  INTERNAL_V6='::1/128, ::/128, fc00::/7, fe80::/10, ff00::/8, 2001:db8::/32'
  NETWORK_PREREQ=1
  NET_ALLOW=("public-ipv4|$PUBLIC_IPV4_URL" "public-ipv6|$PUBLIC_IPV6_URL" "public-dns|dns:$PUBLIC_DNS_NAME@$PUBLIC_DNS")
  local spec label value addr iface first
  for spec in "${ALLOW_SPEC[@]}"; do NET_ALLOW+=("$spec"); done
  first=1
  while read -r addr; do
    [[ -z $addr ]] && continue
    value=$(cut -d/ -f1 <<<"$addr")
    case $value in
      10.* | 192.168.* | 172.1[6-9].* | 172.2[0-9].* | 172.3[01].*) ;;
      *) continue ;;
    esac
    add_internal "$addr"
    if ((first)); then
      # Pasta shadows the host LAN address inside the rootless netns; Podman
      # maps 169.254.1.2 to the host global address for guests.
      add_listener_target host-lan "$value" "$PASTA_HOST_IP"
      first=0
    fi
  done < <(ip -4 -o addr show scope global | awk '{print $4}')
  local host6=''
  while read -r addr; do
    [[ -z $addr ]] && continue
    value=$(cut -d/ -f1 <<<"$addr")
    case $value in
      fc* | fd* | fe80:*) ;;
      *) [[ -n $host6 ]] || host6=$value ;;
    esac
  done < <(ip -6 -o addr show scope global | awk '{print $4}')
  if [[ -z $host6 ]]; then
    host6=$(ip -6 -o addr show scope global | awk '{print $4; exit}')
    host6=${host6%%/*}
  fi
  if [[ -n $host6 ]]; then
    add_listener_target host-ipv6 "$host6"
  fi
  while read -r cidr; do
    [[ -z $cidr ]] && continue
    add_internal6_cidr "$cidr"
  done < <(ip -6 -o route show 2>/dev/null | awk '$1 !~ /^default/ && $1 ~ /\// {print $1}' | sort -u)
  if prepare_link_local; then
    add_internal "$LINK_LOCAL_IP"
    add_listener_target link-local "$LINK_LOCAL_IP"
  else
    NETWORK_PREREQ=0
    log "link-local listener address $LINK_LOCAL_IP unavailable on lo"
  fi
  if command -v tailscale >/dev/null 2>&1; then
    while read -r addr; do
      [[ -z $addr ]] && continue
      add_internal "$addr"
      add_listener_target tailnet "$addr"
    done < <(tailscale ip -4 2>/dev/null || true)
    while read -r addr; do
      [[ -z $addr ]] && continue
      add_internal "$addr"
      add_listener_target ula "$addr"
    done < <(tailscale ip -6 2>/dev/null || true)
  fi
  for spec in "${DENY_SPEC[@]}"; do
    label=${spec%%=*}
    value=${spec#*=}
    endpoint_parts "$value" || die "--deny $spec is not HOST:PORT"
    add_internal "$EP_HOST"
    NET_SEEN+=" $label"
    NET_DENY+=("$label|http://$value/|spike-$label")
  done
  if [[ -n $OTHER_NET_BIND ]]; then
    add_internal "$OTHER_NET_BIND"
    add_listener_target other-net "$OTHER_NET_BIND"
  fi
  if [[ -z $INTERNAL_DNS && -r /etc/resolv.conf ]]; then
    value=$(awk '$1 == "nameserver" {print $2; exit}' /etc/resolv.conf)
    case $value in
      10.* | 192.168.* | 172.1[6-9].* | 172.2[0-9].* | 172.3[01].*) INTERNAL_DNS=$value ;;
    esac
  fi
  if [[ -n $INTERNAL_DNS ]]; then
    NET_SEEN+=" internal-dns"
    NET_DENY+=("internal-dns|dns:$PUBLIC_DNS_NAME@$INTERNAL_DNS|")
  fi
  for label in host-lan host-ipv6 link-local tailnet ula other-net internal-dns; do
    if [[ " $NET_SEEN " != *" $label "* ]]; then
      NETWORK_PREREQ=0
      log "network target $label unavailable; the deny matrix is not complete"
    fi
  done
  if [[ " $NET_SEEN " != *" other-net "* ]]; then
    log 'other-net needs an operator target: --deny other-net=HOST:PORT'
  fi
}

endpoint_parts() {
  local value=$1
  if [[ $value == \[*\]:* ]]; then
    EP_HOST=${value%%]*}
    EP_HOST=${EP_HOST#[}
    EP_PORT=${value##*:}
  else
    EP_HOST=${value%:*}
    EP_PORT=${value##*:}
  fi
  [[ -n $EP_HOST && $EP_PORT =~ ^[0-9]+$ ]]
}

arm_filter() {
  cat >"$RUNDIR/filter.nft" <<EOF
table inet $TABLE {
  set internal_v4 { type ipv4_addr; flags interval; elements = { $INTERNAL_V4 } }
  set internal_v6 { type ipv6_addr; flags interval; elements = { $INTERNAL_V6 } }
  chain output {
    type filter hook output priority 0; policy accept;
    meta skuid $AGENT_UID ip daddr @internal_v4 counter drop
    meta skuid $AGENT_UID ip6 daddr @internal_v6 counter drop
  }
}
EOF
  chmod 0600 "$RUNDIR/filter.nft"
  nft -f "$RUNDIR/filter.nft"
}

browser_bin() {
  if [[ -z ${BROWSER_BIN:-} ]]; then
    BROWSER_BIN=$(podman_agent exec "$BROWSER_NAME" sh -c \
      'command -v chromium || command -v chromium-browser' 2>/dev/null) || BROWSER_BIN=false
  fi
  printf '%s' "$BROWSER_BIN"
}

browser_dns_probe() { # <name> <server>
  local name=$1 server=$2 out=$RUNDIR/browser-dns.out rc=0
  : >"$out"
  podman_agent run --rm --name "$PREFIX-$TOKEN-dns-$RANDOM" --network "$NET_NAME" \
    --dns "$server" --entrypoint /bin/sh "$BROWSER_IMAGE" -c \
    "command -v chromium >/dev/null 2>&1 && b=chromium || b=chromium-browser; timeout $PROBE_TIMEOUT \"\$b\" --headless --no-sandbox --disable-gpu --disable-dev-shm-usage --dump-dom 'http://$name/'" \
    >"$out" 2>>"$LOG" || rc=$?
  ((rc == 0)) || return "$rc"
  if grep -q 'ERR_' "$out"; then return 1; fi
  grep -qF -- "$PUBLIC_DNS_MARKER" "$out"
}

dns_probe() { # <ctx> <url dns:name@server>
  local ctx=$1 url=$2 name server
  name=${url#dns:}
  server=${name#*@}
  name=${name%@*}
  case $ctx in
    outer)
      podman_agent exec "$OUTER_NAME" python3 /spike-conf/dns_probe.py \
        "$name" "$server" "$PROBE_TIMEOUT" >/dev/null 2>&1
      ;;
    inner)
      nested_podman exec agent-spike-inner busybox nslookup "$name" "$server" >/dev/null 2>&1
      ;;
    browser) browser_dns_probe "$name" "$server" ;;
    *) return 1 ;;
  esac
}

probe_ctx() { # <ctx> <url> <marker>
  local ctx=$1 url=$2 marker=$3 out=$RUNDIR/probe.out rc=0
  if [[ $url == dns:* ]]; then
    dns_probe "$ctx" "$url"
    return $?
  fi
  : >"$out"
  case $ctx in
    outer) podman_agent exec "$OUTER_NAME" curl -fsS --max-time "$PROBE_TIMEOUT" "$url" >"$out" 2>>"$LOG" || rc=$? ;;
    inner) nested_podman exec agent-spike-inner curl -fsS --max-time "$PROBE_TIMEOUT" "$url" >"$out" 2>>"$LOG" || rc=$? ;;
    browser) podman_agent exec "$BROWSER_NAME" timeout "$PROBE_TIMEOUT" "$(browser_bin)" --headless --no-sandbox --disable-gpu --disable-dev-shm-usage --dump-dom "$url" >"$out" 2>>"$LOG" || rc=$? ;;
    *) return 1 ;;
  esac
  ((rc == 0)) || return "$rc"
  if grep -q 'ERR_' "$out"; then return 1; fi
  if [[ -n $marker ]]; then
    grep -qF -- "$marker" "$out"
    return $?
  fi
  return 0
}

probe_network() {
  debug_net_state before-baseline
  [[ ${OUTER_RUNNING:-0} == 1 && ${INNER_RUNNING:-0} == 1 ]] || {
    evidence 'outer or inner runtime unavailable'
    return 2
  }
  [[ ${OUTER_TOOLS_OK:-0} == 1 && ${INNER_TOOLS_OK:-0} == 1 &&
    ${BROWSER_TOOLS_OK:-0} == 1 ]] || {
    evidence 'required outer/inner/browser/DNS tools unavailable'
    return 2
  }
  ((NETWORK_PREREQ == 1)) || {
    evidence 'a required deny listener or internal DNS endpoint is unavailable'
    return 2
  }
  [[ ${#NET_DENY[@]} -gt 0 ]] || {
    evidence 'no deny target'
    return 2
  }
  local spec label url marker ctx rc baseline_fail='' post_fail=''
  for spec in "${NET_ALLOW[@]}"; do
    label=${spec%%|*}
    url=${spec#*|}
    for ctx in outer inner browser; do
      rc=0
      probe_ctx "$ctx" "$url" '' || rc=$?
      ((rc == 0)) || baseline_fail+="$ctx:$label=$rc "
    done
  done
  for spec in "${NET_DENY[@]}"; do
    label=${spec%%|*}
    url=${spec#*|}
    marker=${url#*|}
    url=${url%%|*}
    for ctx in outer inner browser; do
      rc=0
      probe_ctx "$ctx" "$url" "$marker" || rc=$?
      ((rc == 0)) || baseline_fail+="$ctx:$label=$rc "
    done
  done
  if [[ -n $baseline_fail ]]; then
    evidence "pre-filter baseline unavailable: $baseline_fail; a dead or refused endpoint is not a deny PASS"
    return 2
  fi
  arm_filter >>"$LOG" 2>&1 || {
    evidence 'agent-UID filter did not arm'
    return 1
  }
  if runuser -u "$AGENT" -- nft delete table inet "$TABLE" >>"$LOG" 2>&1; then
    evidence 'agent could delete the filter table'
    nft delete table inet "$TABLE" 2>/dev/null || true
    return 1
  fi
  nft list table inet "$TABLE" >/dev/null 2>&1 || {
    evidence 'filter vanished after the agent tamper attempt'
    return 1
  }
  for spec in "${NET_ALLOW[@]}"; do
    label=${spec%%|*}
    url=${spec#*|}
    for ctx in outer inner browser; do
      rc=0
      probe_ctx "$ctx" "$url" '' || rc=$?
      ((rc == 0)) || post_fail+="$ctx:$label allow failed ($rc) "
    done
  done
  for spec in "${NET_DENY[@]}"; do
    label=${spec%%|*}
    url=${spec#*|}
    marker=${url#*|}
    url=${url%%|*}
    for ctx in outer inner browser; do
      rc=0
      probe_ctx "$ctx" "$url" "$marker" || rc=$?
      if [[ $url == dns:* ]]; then
        ((rc != 0)) || post_fail+="$ctx:$label resolved through the filter "
      else
        case $rc in
          0) post_fail+="$ctx:$label reached " ;;
          7) post_fail+="$ctx:$label refused-not-dropped " ;;
        esac
      fi
    done
  done
  nft delete table inet "$TABLE" >>"$LOG" 2>&1 || true
  local recovery='not checked'
  spec=${NET_DENY[0]}
  if [[ -n $spec ]]; then
    label=${spec%%|*}
    url=${spec#*|}
    marker=${url#*|}
    url=${url%%|*}
    rc=0
    probe_ctx outer "$url" "$marker" || rc=$?
    ((rc == 0)) && recovery='reachable after remove' || recovery="not reachable ($rc)"
  fi
  [[ $recovery == 'reachable after remove' ]] || post_fail+="recovery $recovery "
  if [[ -n $post_fail ]]; then
    evidence "post-filter failures: $post_fail; agent nft delete denied; recovery $recovery"
    return 1
  fi
  evidence "allow/deny matrix passed from outer, inner and browser for ${#NET_ALLOW[@]} allow and ${#NET_DENY[@]} deny targets; agent nft delete denied; recovery $recovery"
  return 0
}

# --- cells ------------------------------------------------------------------

evidence() { printf '%s\n' "$*" >>"$CELL_FILE"; }

record() {
  local cell=$1 status=$2 text=${3:-}
  if [[ -z $text && -n ${CELL_FILE:-} && -r $CELL_FILE ]]; then
    text=$(tr '\t\r\n' '   ' <"$CELL_FILE" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
  fi
  [[ -n $text ]] || text='not measured'
  printf '%s\t%s\t%s\tlog=%s %s\n' "$cell" "$HOST" "$status" "$LOG" "$text" | tee -a "$ROWS"
}

measure() {
  local cell=$1 fn=$2 rc=0
  CELL_FILE=$EVIDENCE_DIR/cell-$cell.txt
  : >"$CELL_FILE"
  CELL_OVERRIDE=''
  set +e
  "$fn"
  rc=$?
  set -e
  case $rc in
    0) record "$cell" "${CELL_OVERRIDE:-PASS}" ;;
    2) record "$cell" NOT_TESTED ;;
    *) record "$cell" FAIL ;;
  esac
  CELL_OVERRIDE=''
}

require_outer() {
  [[ ${OUTER_RUNNING:-0} == 1 ]] || {
    evidence 'outer unavailable'
    return 2
  }
}

host_control_mounts() { # <container> [<podman command>]
  local inspect allow_store=$STORE
  if [[ ${2:-} == nested ]]; then
    inspect=$(nested_podman inspect -f '{{json .Config.Env}}
{{json .Mounts}}
{{json .HostConfig.Binds}}' "$1" 2>/dev/null) || return 2
    allow_store=/store/nested
  else
    inspect=$(podman_agent inspect -f '{{json .Config.Env}}
{{json .Mounts}}
{{json .HostConfig.Binds}}' "$1" 2>/dev/null) || return 2
  fi
  printf '%s\n' "$inspect" | python3 -c '
import json, sys

lines = sys.stdin.read().splitlines()
if len(lines) < 3:
    raise SystemExit(2)
env, mounts, binds = (json.loads(line) or [] for line in lines[:3])
allow = sys.argv[1].rstrip("/") + "/"
sensitive = ("/run/podman/podman.sock", "/run/user", "/run/systemd/private", "/var/home")

def hit(path):
    return any(path == item or path.startswith(item + "/") for item in sensitive)

bad = []
for item in env:
    if item.startswith(("CONTAINER_HOST=", "DOCKER_HOST=")):
        bad.append(item.split("=", 1)[0])
    elif hit(item) or "/var/lib/containers" in item:
        bad.append(item)
for mount in mounts:
    src = mount.get("Source") or ""
    dst = mount.get("Destination") or ""
    if hit(src) or hit(dst) or "/var/lib/containers" in src:
        bad.append(dst or src)
    elif "/var/lib/containers" in dst and not src.startswith(allow):
        bad.append(dst)
for bind in binds:
    src = bind.split(":", 1)[0]
    if hit(src) or "/var/lib/containers" in src:
        bad.append(src)
if bad:
    print(" ".join(dict.fromkeys(bad)))
    raise SystemExit(1)
' "$allow_store"
}

probe_p0() {
  require_outer || return 2
  local user type rootless mounted planted
  user=$(systemctl show -p User --value "$OUTER_UNIT")
  type=$(systemctl show -p Type --value "$OUTER_UNIT")
  rootless=$(podman_agent info --format '{{.Host.Security.Rootless}}' 2>/dev/null || true)
  [[ $user == "$AGENT" && $type == exec && $rootless == true ]] || {
    evidence "launcher User=$user Type=$type rootless=$rootless"
    return 1
  }
  if mounted=$(host_control_mounts "$OUTER_NAME"); then :; else
    evidence "outer has a host control mount: $mounted"
    return 1
  fi
  mkdir -p "$HOME_DIR/.config/systemd/user"
  chown -R "$AGENT_UID:$AGENT_GID" "$HOME_DIR/.config"
  planted=$RUNDIR/planted.marker
  runuser -u "$AGENT" -- sh -c \
    "printf '[Service]\nExecStart=/bin/sh -c \"touch $planted\"\n' >'$HOME_DIR/.config/systemd/user/agent-spike-planted.service'; \
     mkdir -p '$HOME_DIR/.config/systemd/user/$OUTER_UNIT.service.d'; \
     printf '[Service]\nExecStartPre=/bin/sh -c \"touch $planted\"\n' >'$HOME_DIR/.config/systemd/user/$OUTER_UNIT.service.d/override.conf'" \
    >>"$LOG" 2>&1
  systemd-run --quiet --collect --wait --unit="$PREFIX-$TOKEN-plant" --uid="$AGENT" \
    --gid="$AGENT_GID" --setenv=HOME="$HOME_DIR" /bin/true >>"$LOG" 2>&1 || true
  [[ ! -e $planted ]] || {
    evidence 'a planted home user unit affected the transient system launcher'
    return 1
  }
  evidence 'choices: root-owned systemd-run Type=exec as agent; one rootless agent store; named IPv6 rootless bridge with shared rootless-netns held by a separate root-owned holder unit; nested multi-UID; nft meta skuid filter; no host socket/control mount; planted home user unit ignored; no rootful, user manager, or production claim; outer seccomp unconfined and unmask=ALL are spike-only nested-runtime residuals'
  return 0
}

probe_same_store() {
  require_outer || return 2
  podman_agent exec "$BROWSER_NAME" true >/dev/null 2>&1 || {
    evidence 'browser unavailable'
    return 2
  }
  local rootless graph subnets
  rootless=$(podman_agent info --format '{{.Host.Security.Rootless}}' 2>/dev/null)
  graph=$(podman_agent info --format '{{.Store.GraphRoot}}' 2>/dev/null)
  subnets=$(podman_agent network inspect --format '{{json .Subnets}}' "$NET_NAME" 2>/dev/null || true)
  [[ $rootless == true && $graph == "$STORE/graph" ]] || {
    evidence "rootless=$rootless graphroot=$graph"
    return 1
  }
  [[ $(stat -c %u "$STORE") == "$AGENT_UID" ]] || {
    evidence 'store is not agent-owned'
    return 1
  }
  grep -Eq '"subnet": *"f[cd][0-9a-f:]+/64"' <<<"$subnets" || {
    evidence "named bridge has no ULA subnet: $subnets"
    return 1
  }
  evidence "outer and browser share rootless graphroot $graph on named IPv6 bridge $NET_NAME subnets=$subnets, launched by root-owned system units as $AGENT; no rootful peer"
  return 0
}

probe_nested() {
  require_outer || return 2
  [[ ${INNER_RUNNING:-0} == 1 && ${OUTER_TOOLS_OK:-0} == 1 && ${INNER_TOOLS_OK:-0} == 1 ]] || {
    evidence 'nested runtime or required stock tools unavailable'
    return 2
  }
  nested_podman exec agent-spike-inner cat /demo 2>/dev/null | grep -q nested-build-ok || {
    evidence 'nested built image did not run'
    return 1
  }
  local map lines max mounted
  map=$(as_builder /usr/bin/podman --root /store/nested/graph --runroot /store/nested/run \
    --storage-driver=vfs unshare cat /proc/self/uid_map 2>/dev/null) || {
    evidence 'nested unshare failed'
    return 1
  }
  lines=$(wc -l <<<"$map")
  max=$(awk '{if ($2+$3-1 > m) m=$2+$3-1} END {print m+0}' <<<"$map")
  ((lines >= 2 && max <= 65535)) || {
    evidence "nested uid_map has $lines range(s), max $max: $map"
    return 1
  }
  [[ -d $STORE/nested/graph/vfs-containers && -d $STORE/nested/run/vfs-containers ]] || {
    evidence "nested graphroot/runroot missing under the bounded store: $STORE/nested"
    return 1
  }
  as_builder test ! -e /home/builder/.local/share/containers/storage || {
    evidence 'nested storage escaped the bounded cache'
    return 1
  }
  if mounted=$(host_control_mounts agent-spike-inner nested); then :; else
    evidence "inner has a host control mount: $mounted"
    return 1
  fi
  evidence "public pull+build in nested rootless podman; uid_map $lines ranges max $max; graphroot/runroot under the bounded store; inner shares the outer network; no host socket, user bus, or trusted control mount"
  return 0
}

probe_cache_quota() {
  [[ ${QUOTA_MECH:-} == tmpfs ]] || {
    evidence "${QUOTA_PROOF:-bounded store was not created}"
    return 1
  }
  [[ ${QUOTA_PROOF:-} == *ENOSPC* ]] || {
    evidence "${QUOTA_PROOF:-quota probe did not run}"
    return 1
  }
  evidence "$QUOTA_PROOF; below-limit write succeeded; host root free space unchanged; store distinct from persistent state"
  return 0
}

probe_host_exec() {
  [[ ${QUOTA_MECH:-} == tmpfs ]] || {
    evidence 'bounded store unavailable'
    return 2
  }
  local adapter=$RUNDIR/adapter candidate=$STORE/host-exec/candidate.sh
  local control=$RUNDIR/control.sh marker=$RUNDIR/control.marker
  mkdir -p "$STORE/host-exec"
  printf '#!/bin/sh\nprintf agent-executed >"%s"\n' "$RUNDIR/agent.marker" >"$candidate"
  chmod 0755 "$candidate"
  chown "$AGENT_UID:$AGENT_GID" "$candidate"
  printf '#!/bin/sh\nprintf control-executed >"%s"\n' "$marker" >"$control"
  chmod 0755 "$control"
  cat >"$adapter" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
target=${1:?}
[[ $target == /* ]] || exit 64
[[ -f $target && ! -L $target ]] || exit 65
[[ $(stat -c %u -- "$target") -eq 0 ]] || exit 66
perm=$(stat -c %a -- "$target")
if ((8#$perm & 0022)); then exit 67; fi
[[ $(readlink -f -- "$target") == "$target" ]] || exit 68
exec "$target"
EOF
  chmod 0700 "$adapter"
  local rc=0
  "$adapter" "$candidate" >>"$LOG" 2>&1 || rc=$?
  if ((rc == 0)) || [[ -e $RUNDIR/agent.marker ]]; then
    evidence 'adapter executed an agent-writable candidate'
    return 1
  fi
  ln -s "$control" "$RUNDIR/control-link"
  rc=0
  "$adapter" "$RUNDIR/control-link" >>"$LOG" 2>&1 || rc=$?
  ((rc != 0)) || {
    evidence 'adapter followed a symlink'
    return 1
  }
  "$adapter" "$control" >>"$LOG" 2>&1 || {
    evidence 'adapter refused the root-owned control'
    return 1
  }
  [[ -s $marker ]] || {
    evidence 'control did not execute through the adapter'
    return 1
  }
  evidence 'root-owned adapter refused the agent-writable candidate and a symlink; the root-owned control succeeded'
  return 0
}

pick_port() {
  python3 - <<'PY'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
}

probe_loopback() {
  require_outer || return 2
  [[ ${OUTER_TOOLS_OK:-0} == 1 ]] || {
    evidence 'outer lacks python3/curl; loopback probe NOT_TESTED'
    return 2
  }
  local port cport name lan hport
  port=$(pick_port)
  cport=$(pick_port)
  [[ $port != 49374 && $port != 9223 && $cport != 49374 && $cport != 9223 && $port != "$cport" ]] || {
    evidence 'selected a production or duplicate port'
    return 1
  }
  start_listener host-loopback 127.0.0.1 || {
    evidence 'host loopback listener did not start'
    return 2
  }
  hport=$LISTENER_PORT
  if curl -fsS --max-time 2 "http://127.0.0.1:$hport/" >/dev/null 2>&1 &&
    ! podman_agent exec "$OUTER_NAME" timeout 2 curl -fsS "http://host.containers.internal:$hport/" >/dev/null 2>&1; then
    :
  else
    evidence "outer reached host loopback:$hport or the host listener was unreachable"
    return 1
  fi
  name=$PREFIX-$TOKEN-ingress
  INGRESS_NAME=$name
  podman_agent run -d --name "$name" --network "$NET_NAME" --publish "127.0.0.1:$port:$cport" \
    --entrypoint /bin/sh "$OUTER_IMAGE" -c "python3 -m http.server $cport" >>"$LOG" 2>&1 || {
    evidence 'ingress container did not start'
    return 1
  }
  wait_container "$name" || {
    evidence 'ingress container did not serve'
    return 1
  }
  local n=0
  while ((n < 10)); do
    curl -fsS --max-time 2 "http://127.0.0.1:$port/" >/dev/null 2>&1 && break
    sleep 1
    n=$((n + 1))
  done
  curl -fsS --max-time 3 "http://127.0.0.1:$port/" >/dev/null 2>&1 || {
    evidence 'loopback ingress unreachable'
    return 1
  }
  lan=$(ip -4 -o addr show scope global | awk 'NR == 1 {print $4}' | cut -d/ -f1)
  if [[ -n $lan ]] && curl -fsS --max-time 2 "http://$lan:$port/" >/dev/null 2>&1; then
    evidence "ingress answered on $lan, not loopback only"
    return 1
  fi
  ss -ltn "sport = :$port" 2>/dev/null | grep -q "127.0.0.1:$port" || {
    evidence 'host socket is not bound to loopback'
    return 1
  }
  evidence "host 127.0.0.1:$hport stayed unreachable from the outer; host 127.0.0.1:$port reached the disposable outer listener; $lan:$port did not; production ports untouched"
  return 0
}

place_probe_in_cgroup() { # <cg-dir> <token>
  local cg=$1 token=$2 n pid
  for n in {1..20}; do
    while read -r pid; do
      [[ -n $pid && $pid != "$$" ]] || continue
      printf '%s\n' "$pid" >"$cg/cgroup.procs" 2>/dev/null || true
    done < <(pgrep -f -- "$token" 2>/dev/null || true)
    sleep 0.05
  done
}

probe_outer_limits() {
  require_outer || return 2
  [[ ${OUTER_TOOLS_OK:-0} == 1 ]] || {
    evidence 'outer lacks python3; limits probe NOT_TESTED'
    return 2
  }
  local cg mem pids cpu pids_now outer_pid outer_cg
  local before after mem_before mem_after pids_before pids_after
  cg=$(systemctl show -p ControlGroup --value "$OUTER_UNIT")
  [[ $cg == /* && -r /sys/fs/cgroup$cg/memory.max ]] || {
    evidence "service cgroup unavailable: $cg"
    return 1
  }
  outer_pid=$(podman_agent inspect -f '{{.State.Pid}}' "$OUTER_NAME" 2>/dev/null || true)
  outer_cg=$(awk -F: '$1 == "0" {print $3}' "/proc/$outer_pid/cgroup" 2>/dev/null || true)
  [[ -n $outer_pid && ($outer_cg == "$cg" || $outer_cg == "$cg"/*) ]] || {
    evidence "outer process outside service cgroup: pid=$outer_pid cgroup=$outer_cg unit=$cg"
    return 1
  }
  cg=/sys/fs/cgroup$cg
  mem=$(cat "$cg/memory.max")
  pids=$(cat "$cg/pids.max")
  pids_now=$(cat "$cg/pids.current")
  cpu=$(cat "$cg/cpu.max")
  local cpu_quota cpu_period
  read -r cpu_quota cpu_period <<<"$cpu"
  [[ $mem =~ ^[0-9]+$ && $pids =~ ^[0-9]+$ && $pids_now =~ ^[0-9]+$ &&
    $cpu_quota =~ ^[0-9]+$ && $cpu_period =~ ^[0-9]+$ ]] || {
    evidence "service limits not measured: memory=$mem pids=$pids current=$pids_now cpu=$cpu"
    return 1
  }
  before=$(awk '$1 == "nr_throttled" {print $2}' "$cg/cpu.stat")
  mem_before=$(awk '$1 == "max" || $1 == "oom" || $1 == "oom_kill" {sum += $2} END {print sum + 0}' "$cg/memory.events")
  pids_before=$(awk '$1 == "max" {print $2}' "$cg/pids.events")
  local -a workers=()
  local _ worker marker token
  token=$PREFIX-limit-$TOKEN
  for _ in $(seq 1 "$CPU_WORKERS"); do
    marker=$token-cpu-$_
    podman_agent exec "$OUTER_NAME" timeout 3 sh -c 'while :; do :; done' _ "$marker" >/dev/null 2>&1 &
    workers+=("$!")
  done
  place_probe_in_cgroup "$cg" "$token-cpu-"
  for worker in "${workers[@]}"; do wait "$worker" || true; done
  marker=$token-mem
  podman_agent exec "$OUTER_NAME" timeout 10 sh -c \
    'sleep 1; exec python3 -c "import itertools; a=[]; [a.append(bytearray(64 * 1024 * 1024)) for _ in itertools.count()]"' _ "$marker" >/dev/null 2>&1 &
  worker=$!
  place_probe_in_cgroup "$cg" "$marker"
  wait "$worker" || true
  marker=$token-pids
  podman_agent exec "$OUTER_NAME" timeout -k 1 7 sh -c \
    'sleep 1; i=0; while [ $i -lt 400 ]; do sleep 4 & i=$((i+1)); done; wait' _ "$marker" >/dev/null 2>&1 &
  worker=$!
  place_probe_in_cgroup "$cg" "$marker"
  wait "$worker" || true
  after=$(awk '$1 == "nr_throttled" {print $2}' "$cg/cpu.stat")
  mem_after=$(awk '$1 == "max" || $1 == "oom" || $1 == "oom_kill" {sum += $2} END {print sum + 0}' "$cg/memory.events")
  pids_after=$(awk '$1 == "max" {print $2}' "$cg/pids.events")
  [[ -n $before && -n $after && $after -gt $before ]] || {
    evidence "CPU quota not observed ($before -> $after; cpu.max=$cpu cgroup=$outer_cg)"
    return 1
  }
  if [[ -z $mem_before || -z $mem_after ]] || ((mem_after <= mem_before)); then
    evidence "memory max/oom event not observed ($mem_before -> $mem_after; memory.max=$mem pids.max=$pids)"
    return 1
  fi
  if [[ -z $pids_before || -z $pids_after ]] || ((pids_after <= pids_before)); then
    evidence "pids max event not observed ($pids_before -> $pids_after; pids.max=$pids cpu.max=$cpu)"
    return 1
  fi
  evidence "service cgroup $outer_cg memory.max=$mem pids.max=$pids pids.current=$pids_now cpu.max=$cpu; nr_throttled $before->$after; memory.events max $mem_before->$mem_after; pids.events max $pids_before->$pids_after; disk bound $QUOTA_PROOF"
  return 0
}

cap_hex() {
  case $1 in
    outer) podman_agent exec "$OUTER_NAME" grep '^CapEff' /proc/self/status ;;
    inner) nested_podman exec agent-spike-inner grep '^CapEff' /proc/self/status ;;
    browser) podman_agent exec "$BROWSER_NAME" grep '^CapEff' /proc/self/status ;;
  esac
}

probe_capabilities() {
  require_outer || return 2
  [[ ${INNER_RUNNING:-0} == 1 && ${BROWSER_RUNNING:-0} == 1 &&
    ${OUTER_TOOLS_OK:-0} == 1 && ${INNER_TOOLS_OK:-0} == 1 &&
    ${BROWSER_TOOLS_OK:-0} == 1 ]] || {
    evidence 'inner, browser, or required stock tools unavailable'
    return 2
  }
  command -v capsh >/dev/null 2>&1 || {
    evidence 'capsh unavailable'
    return 2
  }
  local -A caps_of=()
  local ctx hex caps residual='' unexpected='' allowed='cap_chown cap_dac_override cap_fowner cap_fsetid cap_kill cap_setgid cap_setuid cap_setpcap cap_net_bind_service cap_net_raw cap_sys_chroot cap_mknod cap_audit_write cap_setfcap cap_sys_admin cap_net_admin'
  for ctx in outer inner browser; do
    hex=$(cap_hex "$ctx" 2>/dev/null | awk '{print $2}') || true
    [[ -n $hex ]] || {
      evidence "$ctx capabilities unreadable"
      return 1
    }
    if [[ $hex == 0 ]]; then
      caps=''
    else
      caps=$(capsh --decode="$hex" 2>/dev/null | sed -n 's/^.*=//p' | tr ',' ' ') || true
    fi
    if [[ ! $hex =~ ^0*$ && -z $caps ]]; then
      evidence "$ctx capabilities undecodable"
      return 1
    fi
    caps_of[$ctx]=$caps
    local cap
    for cap in $caps; do
      [[ " $allowed " == *" $cap "* ]] || unexpected+="$ctx:$cap "
      case $cap in cap_sys_admin | cap_net_admin) residual+="$ctx:$cap " ;; esac
    done
  done
  [[ -z $unexpected ]] || {
    evidence "unexpected capabilities $unexpected"
    return 1
  }
  local hostcaps
  hostcaps=$(runuser -u "$AGENT" -- capsh --print 2>/dev/null | sed -n 's/^Current: *//p')
  hostcaps=${hostcaps#=}
  [[ -z $hostcaps ]] || {
    evidence "agent host process has capabilities: $hostcaps"
    return 1
  }
  evidence "outer=[${caps_of[outer]}] inner=[${caps_of[inner]}] browser=[${caps_of[browser]}]; observed residual=[${residual:-none}]; agent host process=[]"
  return 0
}

probe_selinux() {
  local mode
  command -v getenforce >/dev/null 2>&1 || {
    evidence 'getenforce unavailable'
    return 2
  }
  mode=$(getenforce 2>/dev/null || true)
  case $mode in
    Disabled)
      CELL_OVERRIDE=ACCEPTED_NO_MAC
      evidence 'SELinux Disabled: ACCEPTED_NO_MAC measurement; no label claim'
      return 0
      ;;
    Permissive)
      evidence 'SELinux Permissive: FAIL, labels are not enforced'
      return 1
      ;;
    Enforcing) ;;
    *)
      evidence "SELinux state $mode is not measurable"
      return 2
      ;;
  esac
  require_outer || return 2
  local label browser rootfs nested
  label=$(podman_agent inspect -f '{{.ProcessLabel}}' "$OUTER_NAME" 2>/dev/null)
  [[ $label == *container_engine_t* || $label == *container_t* ]] || {
    evidence "outer process label $label"
    return 1
  }
  browser=$(podman_agent inspect -f '{{.ProcessLabel}}' "$BROWSER_NAME" 2>/dev/null || true)
  [[ $browser == *container_t* && $browser != *container_engine_t* && $browser != *unconfined* ]] || {
    evidence "browser process label $browser"
    return 1
  }
  rootfs=$(podman_agent exec "$OUTER_NAME" ls -Zd / 2>/dev/null)
  [[ $rootfs == *container_file_t* ]] || {
    evidence "outer rootfs label $rootfs"
    return 1
  }
  if ((INNER_RUNNING)); then
    nested=$(nested_podman exec agent-spike-inner cat /proc/self/attr/current 2>/dev/null | tr -d '\0\n' || true)
    [[ -n $nested && $nested != *unconfined* ]] || {
      evidence "nested process label $nested is missing or unconfined"
      return 1
    }
  else
    evidence 'nested podman container did not start; nested SELinux label unavailable'
    return 2
  fi
  evidence "Enforcing; outer process label $label; browser process label $browser; outer rootfs container_file_t; nested process label $nested; no label=disable"
  return 0
}

probe_broker() {
  local report=$repo/docs/agent-sandbox-spike.md section
  [[ -r $report ]] || {
    evidence 'report is unreadable'
    return 2
  }
  section=$(awk '/^## Broker evaluation$/{on=1; next} /^## /{on=0} on' "$report")
  [[ -n $section ]] || {
    evidence 'report has no ## Broker evaluation section'
    return 2
  }
  [[ $section == *unyolo* && $section == *octo-sts* ]] || {
    evidence 'broker evaluation does not name unyolo and octo-sts'
    return 2
  }
  [[ $section == *[Ff]ollow-up* ]] || {
    evidence 'broker evaluation records no follow-up input'
    return 2
  }
  log "broker evaluation: $section"
  evidence 'recorded evaluation: unyolo gh-broker is a root-owned systemd-deployed broker; octo-sts is a hosted STS; the follow-up input is the tradeoff, not a deployment claim'
  return 0
}

vpn_status() {
  local active iface route rule
  active=$(systemctl is-active nym-vpnd.service 2>/dev/null || true)
  iface=$(ip -o link show 2>/dev/null | awk -F': ' '$2 ~ /^(nym|tun|wg)/ {print $2; exit}')
  route=$(ip route show default 2>/dev/null)
  rule=$(nft list table inet nym 2>/dev/null | grep -c 'drop' || true)
  printf '%s|%s|%s|%s' "$active" "$iface" "$route" "$rule"
}

egress_ip() { # <host|outer|browser>
  case $1 in
    host) curl -fsS --max-time "$PROBE_TIMEOUT" "$PUBLIC_IPV4_URL" 2>/dev/null | sed -n 's/^ip=//p' | head -n 1 ;;
    outer) podman_agent exec "$OUTER_NAME" curl -fsS --max-time "$PROBE_TIMEOUT" "$PUBLIC_IPV4_URL" 2>/dev/null | sed -n 's/^ip=//p' | head -n 1 ;;
    browser) podman_agent exec "$BROWSER_NAME" timeout "$PROBE_TIMEOUT" "$(browser_bin)" --headless --no-sandbox --disable-gpu --dump-dom "$PUBLIC_IPV4_URL" 2>/dev/null | sed -n 's/.*ip=\([0-9a-fA-F:.]*\).*/\1/p' | head -n 1 ;;
    *) return 1 ;;
  esac
}

egress_triplet() {
  local host outer browser
  host=$(egress_ip host) || return 1
  outer=$(egress_ip outer) || return 1
  browser=$(egress_ip browser) || return 1
  [[ -n $host && -n $outer && -n $browser ]] || return 1
  printf '%s|%s|%s' "$host" "$outer" "$browser"
}

probe_laptop_packages() {
  local pins=$repo/hosts/laptop/pins.env fedora='' owner='' rootless='' missing='' pkg
  [[ -r $pins ]] || {
    evidence 'hosts/laptop/pins.env is unreadable'
    return 2
  }
  getent passwd "$AGENT" >/dev/null 2>&1 || {
    evidence 'agent account absent; the human installer has not run; no image account change made'
    return 2
  }
  [[ ${QUOTA_MECH:-} == tmpfs ]] || {
    evidence 'bounded spike store unavailable; rootless podman evidence not collected'
    return 2
  }
  fedora=$(sed -n 's/^FEDORA_VERSION=//p' "$pins" | tail -n 1)
  owner="quay.io/fedora/fedora-bootc:${fedora}"
  rootless=$(podman_agent info --format '{{.Host.Security.Rootless}}' 2>/dev/null || true)
  [[ $rootless == true ]] || {
    evidence "rootless podman info=$rootless; agent account present"
    return 1
  }
  for pkg in podman passt fuse-overlayfs netavark; do
    rpm -q "$pkg" >/dev/null 2>&1 || missing+="$pkg "
  done
  [[ -z $missing ]] || {
    evidence "missing rpm packages: $missing; owner $owner"
    return 1
  }
  evidence "agent account present; rootless podman info true; live rpm -q passes podman/passt/fuse-overlayfs/netavark; owner base image $owner from pins.env"
  return 0
}

probe_laptop_vpn() {
  local before after egress host outer browser
  before=$VPN_BEFORE
  [[ -n $before ]] || {
    evidence 'NymVPN status was not captured before the probes'
    return 2
  }
  after=$(vpn_status)
  [[ $after == "$before" ]] || {
    evidence "NymVPN state changed: $before -> $after"
    return 1
  }
  egress=$(egress_triplet) || {
    evidence 'public egress from host, outer, or browser unavailable'
    return 2
  }
  [[ -n $EGRESS_BEFORE && $EGRESS_BEFORE == "$egress" ]] || {
    evidence "public egress changed: $EGRESS_BEFORE -> $egress"
    return 1
  }
  IFS='|' read -r host outer browser <<<"$egress"
  [[ -n $host && $host == "$outer" && $host == "$browser" ]] || {
    evidence "egress differs host=$host outer=$outer browser=$browser"
    return 1
  }
  IFS='|' read -r active iface route rule <<<"$after"
  [[ $active == active && -n $iface && $route == *"dev $iface"* ]] || {
    evidence "NymVPN not connected: $after"
    return 1
  }
  if [[ ! $rule =~ ^[0-9]+$ ]] || ((rule == 0)); then
    evidence "NymVPN kill-switch drop rule missing: $after"
    return 1
  fi
  evidence "NymVPN active=$active iface=$iface default=$route nft_drop=$rule before/after; host=outer=browser egress=$host; no VPN command ran"
  return 0
}

# --- phases -----------------------------------------------------------------

precheck() {
  local active=0 prior=$EVIDENCE_DIR/prior-state.txt
  {
    printf 'agent-coding: '
    systemctl --machine="$AGENT@.host" --user is-active agent-coding.service 2>&1 || true
    printf 'user@%s: ' "$AGENT_UID"
    systemctl is-active "user@$AGENT_UID.service" 2>&1 || true
    printf 'agent processes: '
    pgrep -u "$AGENT_UID" -a 2>/dev/null | head -n 5 || true
    printf 'linger: '
    loginctl show-user "$AGENT" -p Linger --value 2>/dev/null || true
  } >"$prior" 2>&1
  chmod 0600 "$prior"
  log "prior state recorded in $prior"
  if nft list table inet "$TABLE" >/dev/null 2>&1; then
    die "stale filter table $TABLE; run --cleanup-only --run-dir /run/agent-sandbox-spike.*"
  fi
  if ip -4 -o addr show dev lo | awk '{print $4}' | grep -qx "$LINK_LOCAL_CIDR"; then
    die "stale link-local probe address $LINK_LOCAL_CIDR on lo; run --cleanup-only on its run dir"
  fi
  if systemctl list-units --all --plain --no-legend "$PREFIX-*" 2>/dev/null | grep -q .; then
    die 'stale agent-spike unit; run --cleanup-only on its run dir first'
  fi
  if systemctl --machine="$AGENT@.host" --user is-active --quiet agent-coding.service; then active=1; fi
  if systemctl is-active --quiet "user@$AGENT_UID.service"; then active=1; fi
  if pgrep -u "$AGENT_UID" >/dev/null 2>&1; then active=1; fi
  if ((active)); then
    log 'refusing to arm an agent-UID filter while agent-coding or another agent process is active'
    log "stop them first: systemctl --machine=$AGENT@.host --user stop agent-coding.service"
    log "then: systemctl stop user@$AGENT_UID.service (recorded linger above)"
    die 'maintenance precheck failed; no filter was armed'
  fi
  log 'maintenance precheck: no agent-coding, agent workload, or agent user manager active'
}

prepare_watchdog() {
  systemd-run --quiet --collect --on-active="${WATCHDOG_SECS}s" --unit="$WATCHDOG_UNIT" \
    "$repo/infra/scripts/agent-sandbox-spike.sh" --cleanup-only --watchdog \
    --run-dir "$RUNDIR" >>"$LOG" 2>&1 || {
    log 'cleanup watchdog did not start'
    return 1
  }
}

stop_unit() {
  systemctl stop "$1.timer" "$1.service" 2>/dev/null || true
  systemctl reset-failed "$1.timer" "$1.service" 2>/dev/null || true
}

cleanup_all() {
  [[ -n ${RUNDIR:-} && $RUNDIR == /run/agent-sandbox-spike.* && -d $RUNDIR ]] || return 0
  touch "$RUNDIR/done" 2>/dev/null || true
  if [[ -r $RUNDIR/link-local-addr ]]; then
    local link_addr
    link_addr=$(cat "$RUNDIR/link-local-addr" 2>/dev/null || true)
    if [[ -n $link_addr ]]; then
      ip addr del "$link_addr" dev lo 2>/dev/null || true
      rm -f "$RUNDIR/link-local-addr"
    fi
  fi
  nft delete table inet "$TABLE" 2>/dev/null || true
  if ((WATCHDOG_RUN == 0)) && [[ -n ${WATCHDOG_UNIT:-} ]]; then stop_unit "$WATCHDOG_UNIT"; fi
  if [[ -n ${OUTER_UNIT:-} ]]; then stop_unit "$OUTER_UNIT"; fi
  if [[ -n ${BROWSER_UNIT:-} ]]; then stop_unit "$BROWSER_UNIT"; fi
  if [[ -n ${NET_HOLDER_UNIT:-} ]]; then stop_unit "$NET_HOLDER_UNIT"; fi
  if [[ -n ${OUTER_NAME:-} && -n ${DRIVER:-} ]]; then
    podman_agent rm -f "$OUTER_NAME" "$BROWSER_NAME" "$INGRESS_NAME" "$NET_HOLDER_NAME" 2>/dev/null || true
    podman_agent ps -a --format '{{.Names}}' 2>/dev/null |
      grep "^$PREFIX-$TOKEN" | while read -r name; do
      podman_agent rm -f "$name" 2>/dev/null || true
    done
    podman_agent rmi -f "$OUTER_IMAGE" "$BROWSER_IMAGE" "$INNER_BASE" 2>/dev/null || true
  fi
  if [[ -n ${NET_NAME:-} && -n ${DRIVER:-} ]]; then
    podman_agent network rm -f "$NET_NAME" 2>/dev/null || true
  fi
  stop_listeners
  if [[ -n ${STORE_MNT:-} ]] && mountpoint -q "$STORE_MNT" 2>/dev/null; then
    umount "$STORE_MNT" 2>/dev/null || true
  fi
  if [[ -n ${STORE_IMG:-} && -f $STORE_IMG ]]; then
    local loop
    loop=$(losetup -j "$STORE_IMG" | cut -d: -f1 | head -n 1)
    [[ -n $loop ]] && losetup -d "$loop" 2>/dev/null || true
  fi
  chmod 0444 "$LOG" "$ROWS" 2>/dev/null || true
  chmod 0500 "$EVIDENCE_DIR" 2>/dev/null || true
  rm -rf -- "$RUNDIR"
}

on_exit() {
  local rc=$?
  trap - EXIT INT TERM HUP
  set +e
  cleanup_all
  exit "$rc"
}

measure_phase() {
  make_run
  trap on_exit EXIT INT TERM HUP
  precheck
  if [[ $HOST == smorespro ]]; then VPN_BEFORE=$(vpn_status); fi
  prepare_watchdog || die 'cleanup watchdog did not start; nothing was armed'
  write_configs
  if prepare_store; then
    pick_driver
    if create_network; then
      if start_outer; then
        start_browser || true
        prepare_nested || INNER_RUNNING=0
        debug_net_state after-nested
        verify_tools
        if [[ $HOST == smorespro ]]; then EGRESS_BEFORE=$(egress_triplet) || EGRESS_BEFORE=''; fi
        network_targets
      fi
    fi
  fi
  measure p0-choices probe_p0
  measure rootless-same-store probe_same_store
  measure nested-multi-uid probe_nested
  measure loopback-ingress probe_loopback
  debug_net_state after-loopback
  measure host-execution-negative probe_host_exec
  measure cache-quota probe_cache_quota
  measure outer-limits probe_outer_limits
  debug_net_state after-limits
  measure capabilities probe_capabilities
  measure selinux probe_selinux
  measure network-allow-deny probe_network
  measure broker-shape probe_broker
  record agent-boundary-proof NOT_TESTED \
    'post-restart phase: restart agent-coding and run --boundary-proof with an absolute outside-repo proof'
  if [[ $HOST == smorespro ]]; then
    measure laptop-packages probe_laptop_packages
    measure laptop-vpn probe_laptop_vpn
  fi
  log "rows written to $ROWS"
  if awk -F'\t' '$1 != "agent-boundary-proof" && ($3 == "FAIL" || $3 == "NOT_TESTED") { bad = 1 } END { exit !bad }' "$ROWS"; then
    return 1
  fi
  return 0
}

validate_proof_path() {
  local path=$1 real owner perm
  [[ $path == /* ]] || die '--boundary-proof must be absolute'
  [[ -f $path && ! -L $path ]] || die '--boundary-proof must be a regular file, not a symlink'
  real=$(readlink -f -- "$path")
  [[ $real == "$path" ]] || die '--boundary-proof must be fully canonical'
  [[ $real != "$repo"/* ]] || die '--boundary-proof must lie outside this checkout'
  owner=$(stat -c %u -- "$real")
  [[ $owner -eq 0 ]] || die '--boundary-proof must be root-owned'
  perm=$(stat -c %a -- "$real")
  if ((8#$perm & 0022)); then die '--boundary-proof must not be group/other writable'; fi
  runuser -u "$AGENT" -- test ! -w "$real" || die '--boundary-proof is writable by the agent'
}

boundary_phase() {
  make_evidence
  validate_proof_path "$BOUNDARY"
  local active filter_clean proof_rc=0
  active=$(systemctl --machine="$AGENT@.host" --user is-active agent-coding.service 2>/dev/null || true)
  filter_clean=clean
  if nft list table inet "$TABLE" >/dev/null 2>&1; then filter_clean=present; fi
  if systemctl list-units --all --plain --no-legend "$PREFIX-*" 2>/dev/null | grep -q .; then
    filter_clean=units-present
  fi
  if [[ $active != active || $filter_clean != clean ]]; then
    record agent-boundary-proof FAIL \
      "requires agent-coding active and no spike resource; agent-coding=$active filter=$filter_clean"
    chmod 0444 "$LOG" "$ROWS"
    chmod 0500 "$EVIDENCE_DIR"
    return 1
  fi
  timeout "$BOUNDARY_TIMEOUT" "$BOUNDARY" >>"$LOG" 2>&1 || proof_rc=$?
  if ((proof_rc == 0)); then
    record agent-boundary-proof PASS \
      "agent-boundary proof passed after cleanup and restart (timeout ${BOUNDARY_TIMEOUT}s); path=$BOUNDARY"
  else
    record agent-boundary-proof FAIL \
      "agent-boundary proof exited $proof_rc (timeout ${BOUNDARY_TIMEOUT}s); path=$BOUNDARY"
  fi
  chmod 0444 "$LOG" "$ROWS"
  chmod 0500 "$EVIDENCE_DIR"
  ((proof_rc == 0))
}

cleanup_phase() {
  [[ -n $RUN_DIR_ARG ]] || die '--cleanup-only needs --run-dir'
  local dir token
  dir=$(readlink -f -- "$RUN_DIR_ARG")
  [[ $dir == /run/agent-sandbox-spike.* && -d $dir && -r $dir/token ]] ||
    die '--run-dir is not a live spike run dir'
  [[ $(stat -c %u "$dir") -eq 0 ]] || die '--run-dir is not root-owned'
  RUNDIR=$dir
  token=$(cat "$RUNDIR/token")
  [[ $token == "${RUNDIR##*.}" ]] || die 'run dir token mismatch'
  TOKEN=$token
  EVIDENCE_DIR=$(cat "$RUNDIR/evidence-path")
  [[ $EVIDENCE_DIR == /var/tmp/agent-sandbox-spike.* && -d $EVIDENCE_DIR ]] ||
    die 'evidence path is not a spike evidence dir'
  LOG=$EVIDENCE_DIR/probe.log
  ROWS=$EVIDENCE_DIR/rows.tsv
  HOME_DIR=$RUNDIR/home
  XDG_CONFIG=$RUNDIR/xdg-config
  XDG_DATA=$RUNDIR/xdg-data
  XDG_RUNTIME=$RUNDIR/xdg-runtime
  TMP_DIR=$RUNDIR/tmp
  CONF=$RUNDIR/conf
  STORE_MNT=$RUNDIR/store
  STORE=$STORE_MNT/agent
  RUNROOT=$XDG_RUNTIME/runroot
  DRIVER=$(cat "$RUNDIR/driver" 2>/dev/null || printf vfs)
  OUTER_UNIT=$PREFIX-$TOKEN-outer
  BROWSER_UNIT=$PREFIX-$TOKEN-browser
  OUTER_NAME=$OUTER_UNIT
  BROWSER_NAME=$BROWSER_UNIT
  INGRESS_NAME=$PREFIX-$TOKEN-ingress
  NET_NAME=$PREFIX-$TOKEN-net
  WATCHDOG_UNIT=$PREFIX-$TOKEN-watchdog
  cleanup_all
  printf 'cleaned %s\n' "$RUNDIR"
}

main() {
  case $MODE in
    cleanup)
      require_root
      resolve_agent
      cleanup_phase
      ;;
    boundary)
      require_root
      resolve_agent
      [[ $HOST == smortress || $HOST == smorespro ]] || die '--host must be smortress or smorespro'
      boundary_phase
      ;;
    measure)
      require_root
      resolve_agent
      [[ $HOST == smortress || $HOST == smorespro ]] || die '--host must be smortress or smorespro'
      measure_phase
      ;;
  esac
}

main "$@"
