# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The sudo key file is the image's second authorised-keys list, and the two may
# never mix: the touch option is fixed at enrollment, so the login credential is
# no-touch-required and the sudo credential asks for the tap. A plain
# ssh-ed25519 line here would let sudo accept a key that never asks for a touch,
# so two shapes are checked below: every line is an sk line, and no line carries
# the `no-touch-required` option text. Neither check proves the credential is
# touch-required, and nothing read from the file could: the public half does not
# record a touch policy, and pam_rssh at the pinned commit (infra/lib/pins.env,
# e8dd046) rebuilds the signed message with sig.flags but never reads the
# user-presence bit, so a credential minted with `-O no-touch-required` looks
# identical here. The only proof of the property is the cover-the-sensor drill
# in hosts/server/runbook.md, which fails exactly when the credential
# signs without a tap. An empty file is allowed and expected until the owner
# enrolls the keys: pam_rssh finds no matching key, returns PAM_AUTH_ERR, and the
# password is the way in until the public halves are committed.
sudo_keys=hosts/server/rootfs/etc/ssh/sudo_authorized_keys
check "the image ships the sudo key file" test -e "$sudo_keys"
if grep -qvE '^sk-ssh-ed25519@openssh\.com [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' "$sudo_keys"; then
  bad "every sudo key line is an sk-ssh-ed25519 line"
else
  ok "every sudo key line is an sk-ssh-ed25519 line"
fi
if grep -q 'no-touch-required' "$sudo_keys"; then
  bad "no sudo key line carries the no-touch-required option"
else
  ok "no sudo key line carries the no-touch-required option"
fi
# The build refuses the missing file, and the mode is the build's business:
# /etc/ssh is world-readable, and the sudo list names credentials that unlock
# root.
check "the build refuses a missing sudo key file" has 'test -e /etc/ssh/sudo_authorized_keys' hosts/server/Containerfile
check "the sudo key file is installed 0600" has 'chmod 0600 /etc/ssh/sudo_authorized_keys' hosts/server/Containerfile

# The SELinux half. The targeted policy grants sudo_t no access to the forwarded
# agent socket, which would cost the tap if sudo ran as sudo_t. It does not, and
# no local SELinux policy ships: sudo runs unconfined on this base (sudo_exec_t,
# process stays unconfined_t), so `sudo_t` does not resolve and an unconfined
# domain already holds the permission the agent socket needs. A module here would
# be dead code that fails to link; the AVC drill in hosts/server/runbook.md is
# the tripwire if a future base confines sudo.
# The permission to grant then is connectto, not connect: an AF_UNIX stream
# connect is checked as CONNECTTO on the peer socket's label, and `connect` only
# against the caller's own socket, which sudodomain already allows -- a rule
# asking for connect grants nothing and looks like a policy that never loaded.
check "the one local policy module is the model map" \
  test "$(find hosts/server/rootfs/usr/share/selinux -name '*.cil' -printf '%f\n')" = homelab.cil
check "no policy loader unit ships" \
  test ! -e hosts/server/units/systemd/selinux-sudo-rssh.service
check "no policy loader script ships" \
  test ! -e infra/scripts/selinux-sudo-rssh-load.sh
check "the image wires no policy loader" lacks 'selinux-sudo-rssh' hosts/server/Containerfile

# The two boot units converge the image's policy store instead of writing it on
# every boot (SDLC #1374): the image bakes homelab at 400 and the Caddy port
# labels, and a healthy boot leaves /etc/selinux byte-identical to the /usr/etc
# default -- the bytes bootc compares against the staged image's at staging
# before it calls a deployment soft-reboot capable. The finalizer relinks the
# file either way, so the mtime is not the evidence. A unit that ran the write
# itself would rebuild the store every boot and undo that, so the writes live in
# the one helper and both units only name it with their mode.
check "the module unit converges rather than installs" \
  has 'ExecStart=/usr/libexec/selinux-policy-converge module' \
  hosts/server/units/systemd/selinux-nvidia-map.service
check "the port unit converges rather than labels" \
  has 'ExecStart=/usr/libexec/selinux-policy-converge ports' \
  hosts/server/units/systemd/selinux-caddy-proxy.service
check "the image installs the converge helper" \
  has 'hosts/server/scripts/selinux-policy-converge.sh' hosts/server/Containerfile
check "the converge helper is executable" test -x hosts/server/scripts/selinux-policy-converge.sh
if grep -rqE '^Exec[A-Za-z]*=.*(semodule[[:space:]].*(-i|-r)([[:space:]]|$)|semanage[[:space:]]+port[[:space:]].*(-a|-m)([[:space:]]|$))' \
  hosts/server/units/systemd/; then
  bad "no boot unit writes the policy store unconditionally"
else
  ok "no boot unit writes the policy store unconditionally"
fi

# The retired TOTP stack may not leave a trace: the skill moved to a touch, and a
# leftover usersfile, enrollment script or package reference would be state
# nothing reads and the runbooks would still describe. A checker names the
# patterns it refuses, so the checkers are outside the scan for the same reason
# the server's own is: the laptop's sudo stack asserts the module is absent.
check "the enrollment script is gone" test ! -e infra/scripts/enroll-yubikey-totp.sh
if git grep -qF -e 'pam_oath' -e 'users.oath' -e 'HOTP/T30' -- . \
  ':(exclude)hosts/server/check.sh' ':(exclude)hosts/server/check/*' \
  ':(exclude)hosts/server/Containerfile' ':(exclude)hosts/laptop/check.sh' \
  ':(exclude)hosts/laptop/check/*'; then
  bad "no TOTP artifact is left anywhere"
else
  ok "no TOTP artifact is left anywhere"
fi
# The retired tenant account must not come back. systemd-sysusers never removes
# an account, so a stale entry would allocate the id again on the next boot and
# hand the old tree to whoever holds it; a dataset row or a readiness instance
# would make a reader believe a tenant still exists.
check "no sysusers entry creates the retired tenant" \
  test ! -e hosts/server/rootfs/etc/sysusers.d/apps.conf
check "the storage table names no tenant dataset" lacks 'state/apps' hosts/server/scripts/storage-layout.sh
check "the storage table names no tenant owner" lacks 'apps:apps' hosts/server/scripts/storage-layout.sh
check "the image enables no tenant readiness instance" lacks 'zfs-ready@state-apps' hosts/server/Containerfile
check "the deploy wait list names no tenant readiness instance" \
  lacks 'zfs-ready@state-apps' hosts/server/rootfs/usr/share/homelab/deploy-units.txt

# Neither the old PIN database nor a usersfile may enter the repository: anything
# the agent account can read is a factor an agent holds.
if git ls-files -- . ':(exclude)user/**' | grep -qE 'sudopin|users\.oath|\.db$'; then
  bad "no PIN database or usersfile is tracked"
else
  ok "no PIN database or usersfile is tracked"
fi
if grep -rIlE "\$6\$[./A-Za-z0-9]{8,}\$" image ignition hosts/server secrets 2>/dev/null | grep -q .; then
  bad "no sha512crypt hash is tracked in the image or ignition tree"
else
  ok "no sha512crypt hash is tracked in the image or ignition tree"
fi

# The policy is two halves in infra/lib/containers and the image renders them, so the
# probes read what a host would: the document the renderer produces from the
# contract and this host's registry table. A stale copy in the host tree has
# nowhere to be, which is what infra/scripts/check/lib-drift.sh holds.
policy=$(mktemp)
trap 'rm -f "$policy"' EXIT
./infra/lib/containers/render-policy.sh server >"$policy"
probe "policy rejects by default" jq -e '.default[0].type == "reject"' "$policy"
# An empty docker scope is the transport default and shadows the global reject
# for every registry reference, so it must not exist.
probe "no docker transport-wide accept" jq -e '.transports.docker[""] == null' "$policy"
check "firewalld is enabled in the image" has "firewalld.service" hosts/server/Containerfile
probe "policy trusts the smortress key by path" jq -e \
  '.transports.docker["ghcr.io/smores56/homelab"][0].keyPath == "/etc/pki/containers/homelab.pub"' \
  "$policy"
probe "policy keeps the old repository for rollback" jq -e \
  '.transports.docker["ghcr.io/smores56/homelab-platform"][0].keyPath == "/etc/pki/containers/homelab.pub"' \
  "$policy"
check "signature attachments enabled for our repo" has 'use-sigstore-attachments: true' \
  infra/lib/containers/registries.d/ghcr.io-homelab.yaml

if [[ -f infra/lib/containers/cosign.pub ]]; then
  check "operator public key is PEM" has 'BEGIN PUBLIC KEY' infra/lib/containers/cosign.pub
else
  printf 'warn %s\n' "infra/lib/containers/cosign.pub is not provisioned yet (hosts/server/runbook.md, "Sign and publish the image")"
fi
if grep -rIl --exclude-dir=.git --exclude-dir=check \
  -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' -e 'AGE-SECRET-KEY-1[A-Z0-9]{10,}' \
  -e 'tskey-[A-Za-z0-9]{20,}' \
  image ignition hosts/server secrets .github scripts docs 2>/dev/null | grep -q .; then
  bad "no private key, age identity or tailscale key in the tree"
else
  ok "no private key, age identity or tailscale key in the tree"
fi

if git ls-files -- 'ignition/*.ign' 'hosts/server/ignition/operator/*' 2>/dev/null | grep -q .; then
  bad "no rendered Ignition or operator value is tracked"
else
  ok "no rendered Ignition or operator value is tracked"
fi

# Quadlets: table image references, loopback-only publication, dependency
# wiring. The table is the one place a reference is decided, including the
# infrastructure row. `AutoUpdate=registry` is what moves a tag (SDLC #1282).
# shellcheck source=../../infra/scripts/quadlet-images.sh disable=SC1091
source "$repo/infra/scripts/quadlet-images.sh"
shopt -s nullglob
quadlets=(hosts/server/units/quadlet/*.container apps/materia/components/*/*.container)
if ((${#quadlets[@]} == 0)); then
  bad "at least one Quadlet pattern exists"
fi
for q in "${quadlets[@]}"; do
  while IFS= read -r line; do
    ref=${line#Image=}
    if app_image_matches "$ref"; then
      ok "$q image is a table reference"
    else
      bad "$q image is a table reference: $ref"
    fi
  done < <(grep -E '^Image=' "$q" || true)
  while IFS= read -r line; do
    port=${line#PublishPort=}
    if [[ $port =~ ^(127\.0\.0\.1|\[::1\]):[0-9]+:[0-9]+(/tcp|/udp)?$ ]]; then
      ok "$q publishes on loopback: $port"
    elif [[ $port == *0.0.0.0* || $port == *'[::]'* || $port == ::* || $port =~ ^[0-9]+:[0-9]+ ]]; then
      bad "$q publishes a wildcard or unspecified address: $port"
    elif [[ $port =~ ^100\.(6[4-9]|[7-9][0-9]|1[0-2][0-7])\.[0-9]{1,3}\.[0-9]{1,3}:[0-9]+:[0-9]+ ]] ||
      [[ $port =~ ^\[fd7a:115c:a1e0:[0-9a-f:]*\]:[0-9]+:[0-9]+ ]]; then
      ok "$q publishes on a Tailscale address: $port"
    else
      bad "$q publishes outside loopback and the Tailscale ranges: $port"
    fi
  done < <(grep -E '^PublishPort=' "$q" || true)
  # Runtime Podman secrets come from the Materia component vault and are
  # installed as `materia-<name>`; only boot-plane file mounts under
  # /run/homelab/secrets still wait for the decrypt unit. A container naming a
  # pre-Materia Podman secret or the retired quadlet-secrets unit is a finding.
  if grep -q '^Volume=/run/homelab/secrets' "$q"; then
    check "$q requires the decrypt unit" grep -qE '^Requires=.*sops-decrypt\.service' "$q"
    check "$q starts after the decrypt unit" grep -qE '^After=.*sops-decrypt\.service' "$q"
  fi
  if grep -q '^Secret=' "$q"; then
    check "$q mounts only Materia vault secrets" \
      bash -c "! grep -E '^Secret=' '$q' | grep -qvE '^Secret=materia-[A-Za-z0-9-]+(,|$)'"
    check "$q no longer requires quadlet-secrets" lacks 'quadlet-secrets.service' "$q"
  fi
  # The generator's RequiresMountsFor is satisfied by an empty directory; the
  # readiness instance is what checks /proc/self/mountinfo. Every volume that is
  # a dataset in the storage table must therefore have its instance required
  # here; a volume outside every mounted tree has none.
  while IFS= read -r volume; do
    instance=${mount_to_instance[$volume]:-}
    [[ -n $instance ]] || continue
    check "$q requires zfs-ready@$instance" grep -qE "^Requires=.*zfs-ready@$instance\.service" "$q"
  done < <(sed -n 's|^Volume=\([^:]*\).*|\1|p' "$q" | sort -u)
  # The cache lifecycle root has no per-dataset row yet (SDLC #1380 T2), so its
  # readiness is a prefix rule rather than a table lookup: every consumer of a
  # path under /var/lib/cache must require the cache probe.
  while IFS= read -r volume; do
    case $volume in
      /var/lib/cache | /var/lib/cache/*)
        check "$q requires zfs-ready@cache" grep -qE '^Requires=.*zfs-ready@cache\.service' "$q"
        ;;
    esac
  done < <(sed -n 's|^Volume=\([^:]*\).*|\1|p' "$q" | sort -u)
done

# The mount mode follows the dataset's mutability, not the consumer: a raw tree
# an application must not write is mounted read-only, an ad-hoc /srv path is
# refused rather than escaping the table, and a volume hidden in PodmanArgs is
# a finding because the table cannot see it (SDLC #1213).
while IFS= read -r finding; do
  bad "$finding"
done < <(for dir in hosts/server/units/quadlet apps/materia/components/*; do
  dataset_mount_findings "$dir"
done)

# The mount rule above reads only Quadlet Volume= lines. A systemd unit writes
# through ReadWritePaths=, StateDirectory=, CacheDirectory=, WorkingDirectory=,
# the podman argv of ExecStart, and a script through its own --volume flags, and
# every one of those paths must land in a declared root: a dataset mount, a
# lifecycle mount, a host_write_roots entry or /var/home. This is enumeration,
# not protection -- a computed path stays invisible (features/write-path).
while IFS= read -r finding; do
  bad "$finding"
done < <(unit_write_findings hosts/server/units/quadlet hosts/server/units/systemd infra/lib/systemd/units)
while IFS= read -r finding; do
  bad "$finding"
done < <(script_write_findings hosts/server/scripts)

# The operator's session state (features/home-state). `/var/home` has no dataset
# and no quota, so the class is what bounds it: every row lands under the pooled
# state root, a path the class refuses cannot be a row, and a row present on this
# machine is measured against its bound. A user unit's XDG state root must have a
# declared row beneath it -- a root with none is the unlisted path the capture
# would miss. A host without either tree has nothing to measure, which is the CI
# case, not a skip: the class shape above still runs.
#
# HOME_STATE_ROOT and HOME_STATE_UNITS_DIR root a test's scratch home and unit
# directory, exactly as STORAGE_MOUNT_ROOT roots the dataset tables; nothing on
# the host sets either.
home_state_units_dir=${HOME_STATE_UNITS_DIR:-hosts/server/rootfs/usr/lib/systemd/user}
for hpath in "${!home_state[@]}"; do
  hrefusal=$(home_state_refusal "$hpath")
  if [[ -n $hrefusal ]]; then
    bad "home_state names $hpath, which is $hrefusal"
    continue
  fi
  case $(home_state_capture_for "$hpath") in
    /var/lib/state/home/*) ok "home_state captures $hpath under the state root" ;;
    *) bad "home_state captures $hpath outside /var/lib/state/home" ;;
  esac
  [[ -e $hpath ]] || continue
  if hbytes=$(du -sb -- "$hpath" 2>/dev/null | cut -f1) && [[ -n $hbytes ]]; then
    hfinding=$(home_state_finding "$hpath" "$hbytes")
    if [[ -n $hfinding ]]; then
      bad "$hfinding"
    else
      ok "$hpath is within its $(home_state_bound_for "$hpath") bound"
    fi
  fi
done
unset hpath hrefusal hbytes hfinding

# Every user unit's XDG roots name the parent of the heap, so the row is beneath
# the root rather than equal to it. A root with no row under it is the unlisted
# path the capture would miss.
for hunit in "$home_state_units_dir"/*.service; do
  [[ -e $hunit ]] || continue
  while IFS= read -r hline; do
    hroot=${hline#Environment=}
    hroot=${hroot#*=}
    hroot=${hroot//%h/$home_state_root}
    if home_state_covered_by "$hroot"; then
      ok "$hunit: $hroot has a declared home_state path"
    else
      bad "$(home_state_finding "$hroot")"
    fi
  done < <(grep -E '^Environment=XDG_(CACHE|DATA)_HOME=' "$hunit" || true)
done
unset hunit hline hroot home_state_units_dir

check "readiness unit exists" has 'ExecStart=/usr/libexec/zfs-ready %i' 'hosts/server/units/systemd/zfs-ready@.service'
# T3 merged the state datasets into one root, so every state key shares the
# `state` probe: a unit that still requires `zfs-ready@state-<name>` waits on an
# instance the table cannot produce, and the consumer fails to start. The volume
# loop above reads only units/quadlet, so the system units get their own sweep.
declare -A ready_instances=()
for _key in "${dataset_order[@]}"; do
  ready_instances[$(readiness_instance "$_key")]=1
done
for _key in "${lifecycle_ready[@]}"; do
  ready_instances[$_key]=1
done
unset _key
while IFS= read -r unit; do
  while IFS= read -r named; do
    if [[ -n ${ready_instances[$named]:-} ]]; then
      ok "$unit requires zfs-ready@$named, a table instance"
    else
      bad "$unit requires zfs-ready@$named, which no dataset key produces"
    fi
  done < <(grep -oE 'zfs-ready@[A-Za-z0-9_-]+' "$unit" | sed 's/zfs-ready@//' | sort -u)
done < <(ls hosts/server/units/systemd/*.service)
check "image enables the cache readiness probe" has 'zfs-ready@cache.service' hosts/server/Containerfile
check "image enables the cache quota unit" has 'cache-quota.service' hosts/server/Containerfile
# /usr/local is a symlink into /var on bootc: a helper installed there does not
# exist at runtime, which is how the first install failed with 203/EXEC.
check "no unit runs from /usr/local" lacks '/usr/local/libexec' hosts/server/units/systemd/

# systemd units have no HOME; restic must be told where its cache lives. The
# directive creates the directory and the variable names it, so a rename that
# moved one left restic writing a cache the sandbox never opened.
for u in hosts/server/units/systemd/restic-backup@.service hosts/server/units/systemd/restic-verify.service hosts/server/units/systemd/restic-init.service; do
  check "$u creates the cache directory" has 'CacheDirectory=restic' "$u"
  check "$u points RESTIC_CACHE_DIR at that cache" has 'Environment=RESTIC_CACHE_DIR=/var/cache/restic' "$u"
done
check "the engine's default cache is the units' cache" \
  has 'cache_dir=${RESTIC_CACHE_DIR:-/var/cache/restic}' hosts/server/scripts/restic-plane-common.sh
for key in "${dataset_order[@]}"; do
  instance=$(readiness_instance "$key")
  check "image enables zfs-ready@$instance" has "zfs-ready@$instance.service" hosts/server/Containerfile
done
check "decrypt unit is ordered after local-fs" has 'After=local-fs.target' hosts/server/units/systemd/sops-decrypt.service
# The pool name is the table's, and the image and the boot check each spell it a
# second time: a rename that misses one leaves a scrub timer on a pool that no
# longer exists and a boot check that passes a pool nobody probed.
check "the image scrubs the table's pool" has "zfs-scrub-weekly@$pool.timer" hosts/server/Containerfile
check "the data check reads the table's pool" has "zpool list -H -o health $pool" infra/lib/greenboot/check/wanted.d/10-data.sh
check "zpool unit follows the data cryptsetup unit" has 'After=systemd-cryptsetup@data.service' hosts/server/units/systemd/zpool.service
check "zpool unit requires the data formatting oneshot" has 'Requires=data-init.service' hosts/server/units/systemd/zpool.service
check "the data formatting oneshot runs before the pool" has 'Before=zpool.service' hosts/server/units/systemd/data-init.service
check "the data formatting oneshot is installed" has 'ExecStart=/usr/libexec/init-data-luks' hosts/server/units/systemd/data-init.service
check "the image enables the data formatting oneshot" has 'data-init.service' hosts/server/Containerfile
check "the image installs the data formatting helper" has 'hosts/server/scripts/init-data-luks.sh' hosts/server/Containerfile
check "the data key is generated on the host" has 'head -c 64 /dev/urandom' hosts/server/scripts/init-data-luks.sh
check "the data key is root-only" has 'chmod 0400 "$keyfile.new"' hosts/server/scripts/init-data-luks.sh
check "the data partition is formatted by the oneshot" has 'cryptsetup luksFormat' hosts/server/scripts/init-data-luks.sh
check "the data crypttab entry stays out of the initramfs" lacks 'x-initrd.attach' hosts/server/scripts/init-data-luks.sh
check "the data crypttab entry cannot block boot" has 'luks,discard,nofail' hosts/server/scripts/init-data-luks.sh
check "HDD unlock cannot block boot" has 'ExecStart=-/usr/libexec/open-hdd' hosts/server/units/systemd/cryptsetup-hdd.service

# Restic plane (T3). A mount unit that is not installed, a retention filter
# missing one tag, or a job ordered before its dataset is ready all fail
# silently on the host, so the shape is asserted here.
for m in var-lib-restic-ssd.mount var-lib-restic-hdd.mount; do
  check "Restic mount unit $m exists" test -s "hosts/server/units/systemd/$m"
  check "image enables $m" has "$m" hosts/server/Containerfile
done
check "SSD mount is keyed by the wiped disk label" has 'What=/dev/disk/by-label/restic-ssd' hosts/server/units/systemd/var-lib-restic-ssd.mount
check "SSD mount cannot block boot" has 'nofail' hosts/server/units/systemd/var-lib-restic-ssd.mount
check "HDD mount is keyed by its UUID" has 'What=/dev/disk/by-uuid/973b7492-bb88-43c7-bac3-772384e45220' hosts/server/units/systemd/var-lib-restic-hdd.mount
check "HDD mount cannot block boot" has 'noexec,nofail' hosts/server/units/systemd/var-lib-restic-hdd.mount
check "HDD mount bounds the device wait" has 'JobTimeoutSec=45' hosts/server/units/systemd/var-lib-restic-hdd.mount
check "HDD mount bounds the mount command" has 'TimeoutSec=30' hosts/server/units/systemd/var-lib-restic-hdd.mount

backup_after=$(sed -e :a -e '/\\$/N; s/\\\n/ /; ta' 'hosts/server/units/systemd/restic-backup@.service' | grep '^After=')
# T4 probes each raw group, so the readiness instance comes from the operative
# rows, not the lifecycle roots: the raw root has no instance of its own.
for key in "${dataset_order[@]}"; do
  instance=$(readiness_instance "$key")
  if [[ $backup_after == *"zfs-ready@$instance.service"* ]]; then
    ok "backup driver is ordered after zfs-ready@$instance"
  else
    bad "backup driver is ordered after zfs-ready@$instance"
  fi
done
check "backup driver requires the decrypt unit" grep -qE '^Requires=.*sops-decrypt\.service' 'hosts/server/units/systemd/restic-backup@.service'
check "backup driver opens the run before the services" has 'ExecStartPre=/usr/libexec/run-lifecycle begin %i' 'hosts/server/units/systemd/restic-backup@.service'
check "backup driver closes the run on a stop" has 'ExecStopPost=/usr/libexec/run-lifecycle stop %i' 'hosts/server/units/systemd/restic-backup@.service'
check "backup driver pages a failed service" has 'OnFailure=deploy-page@%n.service' 'hosts/server/units/systemd/restic-backup@.service'
check "the driver marks each service complete" has 'run_lifecycle_bin' hosts/server/scripts/restic-backup.sh
check "the driver stages each recorded path's run snapshot" has 'stage_run_roots' hosts/server/scripts/restic-backup.sh
check "the verifier iterates the service table" has 'services_for_scope' hosts/server/scripts/restic-verify.sh
check "the verifier requires the recorded run tag" has 'run:' hosts/server/scripts/restic-verify.sh
check "verifier requires the decrypt unit" grep -qE '^Requires=.*sops-decrypt\.service' hosts/server/units/systemd/restic-verify.service
check "init requires the decrypt unit" grep -qE '^Requires=.*sops-decrypt\.service' hosts/server/units/systemd/restic-init.service

# The five drivers, named rather than globbed: the plane's drivers and its shared
# engine are all `restic-*.sh` now, and the engine unlocks a stuck lock on purpose
# (rc 11), which is the recovery this section refuses in a scheduled run.
restic_drivers=(
  hosts/server/scripts/restic-backup.sh
  hosts/server/scripts/restic-verify.sh
  hosts/server/scripts/restic-init.sh
  hosts/server/scripts/restic-restore-drill.sh
  hosts/server/scripts/restic-feeds-drill.sh
)
retention_ok=1
while IFS= read -r retention_line; do
  [[ $retention_line == *--keep-* ]] || continue
  if [[ $retention_line != *'--tag "unit:'* || $retention_line != *',verified'* ]]; then
    retention_ok=0
  fi
done < <(sed -e :a -e '/\\$/N; s/\\\n/ /; ta' hosts/server/scripts/restic-backup.sh)
check "retention requires both unit and verified tags" test "$retention_ok" -eq 1
check "no wildcard retention bucket" lacks '--keep-last' hosts/server/scripts/restic-backup.sh
check "no time-window retention bucket" lacks '--keep-within' hosts/server/scripts/restic-backup.sh
if grep -qE '(^|[[:space:]])unlock([[:space:]]|$)' "${restic_drivers[@]}"; then
  bad "no routine restic unlock"
else
  ok "no routine restic unlock"
fi
if grep -qE -- 'forget .*\*|rm -rf[^#]*(/var/lib/restic|/var/lib/homelab/restic)' "${restic_drivers[@]}"; then
  bad "no bulk deletion of snapshots or repository roots"
else
  ok "no bulk deletion of snapshots or repository roots"
fi
check "failed snapshots are reaped by recorded ID" grep -q 'pending_reap' hosts/server/scripts/restic-backup.sh
if grep -qE -- '--password[= ]' "${restic_drivers[@]}"; then
  bad "no restic password on a command line"
else
  ok "no restic password on a command line"
fi
check "all plane state lives under /var/lib/homelab" has '/var/lib/homelab/restic' hosts/server/scripts/restic-plane-common.sh
check "state directories are created 0700" has 'install -d -m 0700' hosts/server/scripts/restic-plane-common.sh
check "R2 uses the new repository path" has 'homelab-restic/smortress' hosts/server/scripts/restic-plane-common.sh
check "the plane never names the legacy R2 bucket" lacks 'restic-backup' hosts/server/scripts/restic-plane-common.sh
# Each of these is started from exactly one place: the image's enable block while
# the image ships it, or -- once the extension ships it (SDLC #1239) -- the
# tmpfiles symlink deploy.sh asserts, because the image cannot enable a unit it
# no longer has. A unit in neither place fails here.
for unit in restic-backup-ssd.timer restic-backup-hdd.timer \
  restic-backup-r2.timer restic-verify.timer \
  restic-init.service; do
  if payload_ships "$sysext_manifest" "/usr/lib/systemd/system/$unit"; then
    ok "the extension ships $unit"
  else
    check "image enables $unit" has "$unit" hosts/server/Containerfile
  fi
done
check "R2 timer is daily at midnight" has 'OnCalendar=*-*-* 00:00:00' hosts/server/units/systemd/restic-backup-r2.timer
check "local backups run hourly" has 'OnCalendar=*-*-* *:05:00' hosts/server/units/systemd/restic-backup-ssd.timer
check "the verifier runs after the hourly driver" has 'OnCalendar=*-*-* *:40:00' hosts/server/units/systemd/restic-verify.timer

check "ignition sets both image references" test "$(count '@DERIVED_IMAGE@' hosts/server/ignition/smortress.bu)" -ge 2
check "ignition uses the unverified first stage" has 'ostree-unverified-registry:@DERIVED_IMAGE@' hosts/server/ignition/smortress.bu
check "ignition uses the signed second stage" has 'ostree-image-signed:docker://@DERIVED_IMAGE@' hosts/server/ignition/smortress.bu
check "root unlock is Tang+TPM2 threshold 2" has 'threshold: 2' hosts/server/ignition/smortress.bu
check "root clevis enables tpm2" has 'tpm2: true' hosts/server/ignition/smortress.bu
check "root clevis configures Tang" has "url: '@TANG_URL@'" hosts/server/ignition/smortress.bu
check "root clevis pins the Tang thumbprint" has "thumbprint: '@TANG_THUMBPRINT@'" hosts/server/ignition/smortress.bu
# Design #701: no secret enters Ignition or the installer media. An inline or
# local key_file is a LUKS keyslot keyed from the config; the recovery
# passphrases are added on the host after the install instead. The data
# partition is created here unformatted and formatted by the first-boot oneshot.
check "ignition carries no LUKS key file" lacks 'key_file:' hosts/server/ignition/smortress.bu
check "ignition carries no root recovery passphrase" lacks 'ROOT_RECOVERY_PASSPHRASE' hosts/server/ignition/smortress.bu
check "ignition carries no data recovery passphrase" lacks 'DATA_RECOVERY_PASSPHRASE' hosts/server/ignition/smortress.bu
check "ignition labels the root LUKS volume" has 'label: luks-root' hosts/server/ignition/smortress.bu
check "ignition does not format the data partition" lacks 'device: /dev/disk/by-partlabel/luks-data' hosts/server/ignition/smortress.bu
check "ignition still creates the data partition" has '- label: luks-data' hosts/server/ignition/smortress.bu
check "ignition has no mutable git checkout" lacks 'git clone' hosts/server/ignition/smortress.bu
check "ignition installs the verification policy" has '/etc/containers/policy.json' hosts/server/ignition/smortress.bu
check "ignition creates the autorebase marker directory" has '/etc/ucore-autorebase' hosts/server/ignition/smortress.bu
check "stage 1 runs only before the marker" has 'ConditionPathExists=!/etc/ucore-autorebase/unverified' hosts/server/ignition/smortress.bu
check "stage 2 runs only after stage 1" has 'ConditionPathExists=/etc/ucore-autorebase/unverified' hosts/server/ignition/smortress.bu
check "ignition has no git pull" lacks 'git pull' hosts/server/ignition/smortress.bu

operators=$(python3 -c 'import json; print("\n".join(json.load(open("secrets/index.json")).get("operator", [])))' 2>/dev/null || true)
for cipher in secrets/*.yaml secrets/*.json; do
  [[ -f $cipher ]] || continue
  name=$(basename "$cipher")
  case $name in index.json | index.bundles.json) continue ;; esac
  grep -qxF -- "$name" <<<"$operators" && continue
  if [[ $name == *.json ]]; then
    check "$name is SOPS-encrypted" grep -q '"sops"' "$cipher"
  else
    check "$name is SOPS-encrypted" grep -q '^sops:' "$cipher"
  fi
  check "$name is ciphertext" grep -q 'ENC\[' "$cipher"
  if grep -q 'sops-decrypt-ok' "$cipher"; then bad "$name leaks plaintext"; else ok "$name has no plaintext canary"; fi
  if [[ $name == *.json ]]; then
    check "$name is a declared bundle" grep -qE "[[:space:]]${name//./\\.}[[:space:]]" hosts/server/rootfs/usr/share/homelab/secrets.manifest
  fi
done
# The reverse direction matters just as much: the boot decrypt fails closed on
# the first manifest entry without its ciphertext, and every unit that requires
# sops-decrypt goes down with it.
while read -r name bundle; do
  check "$name has committed ciphertext" test -s "secrets/$bundle"
done < <(awk '!/^[[:space:]]*(#|$)/ && NF >= 7 { print $1, $2 }' hosts/server/rootfs/usr/share/homelab/secrets.manifest)

# The ciphertext moved from the image to /var: a rotation is an operator write and
# a restart of the decrypt unit, not an OS image and a reboot. The baked set is
# only the seed for a host that has none yet.
check "the boot decrypt reads the host ciphertext" \
  has 'SMORTRESS_SECRETS_SRC:-/var/lib/homelab/secrets' hosts/server/scripts/sops-decrypt.sh
check "the boot decrypt seeds the host copy first" \
  has 'ExecStartPre=/usr/libexec/secrets-seed' hosts/server/units/systemd/sops-decrypt.service

# The manifest is metadata, not a secret, so the image owns it and the seed
# refreshes the /etc copy on every run. It must NOT ship under /etc: bootc merges
# /etc once per deployment and keeps what the host already had, which is how the
# 2026-11-22 incident stranded a host manifest behind the ciphertext set. The
# seed reads the bootc-owned path, and the /etc path stays the decrypt's default
# so a rollback to an image that only read /etc still finds a manifest.
check "the manifest ships at the bootc-owned path" \
  test -s hosts/server/rootfs/usr/share/homelab/secrets.manifest
check "no manifest ships under /etc" no_file_exists hosts/server/rootfs/etc/homelab/secrets.manifest
check "the build makes the manifest world-readable" \
  has 'chmod 0644 /etc/pki/containers/homelab.pub /usr/share/homelab/secrets.manifest' \
  hosts/server/Containerfile
check "the seed reads the bootc-owned manifest" \
  has 'SMORTRESS_SECRETS_IMAGE_MANIFEST:-/usr/share/homelab/secrets.manifest' \
  hosts/server/scripts/secrets-seed.sh
check "the seed refreshes the manifest the decrypt reads" \
  has 'HOMELAB_SECRETS_MANIFEST:-/etc/homelab/secrets.manifest' \
  hosts/server/scripts/secrets-seed.sh
check "the boot decrypt still reads the /etc copy" \
  has 'HOMELAB_SECRETS_MANIFEST:-/etc/homelab/secrets.manifest' hosts/server/scripts/sops-decrypt.sh

# The capture's GitHub credential moved into the Materia vault with the other
# runtime secrets; the boot manifest and decrypt plane must no longer carry it.
check "the GitHub token is retired from the boot manifest" \
  lacks 'agent-github-token.yaml' hosts/server/rootfs/usr/share/homelab/secrets.manifest
check "the GitHub token is declared by the host-jobs component" \
  grep -qF 'Secrets = ["agent-github-token"]' apps/materia/components/host-jobs/MANIFEST.toml
check "the Materia vault declarations and consumers are isolated" \
  python3 infra/scripts/materia-vault.py check
