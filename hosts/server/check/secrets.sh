# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The smores account password (design #767, T3). It was an operator file Ignition
# read at install time; bootc never reconciles /var, so the value ships as
# ciphertext instead and is consumed twice -- by the renderer for the install and
# by a boot unit for the reconcile. Both readers must name the same file, the
# manifest entry must stay `value` (chpasswd -e takes the bare hash), and the
# operator file must be gone from every reader: a leftover requirement would make
# a reinstall fail where the design says it must not.
check "the account hash is a manifest value" \
  grep -qE '^smores-password-hash\.yaml[[:space:]]+[^[:space:]]+[[:space:]]+[^[:space:]]+[[:space:]]+root[[:space:]]+root[[:space:]]+0400[[:space:]]+value$' \
  hosts/server/rootfs/usr/share/smortress/secrets.manifest
check "the renderer reads the hash from ciphertext" \
  has 'secrets/boot.json' scripts/render-ignition.sh
if grep -rIl --exclude-dir=check 'hosts/server/ignition/operator/smores-password-hash' \
  scripts hosts/server image docs ignition >/dev/null 2>&1; then
  bad "the operator hash file is required nowhere"
else
  ok "the operator hash file is required nowhere"
fi
check "the password unit exists" test -s hosts/server/units/systemd/smortress-password.service
check "image enables smortress-password.service" has 'smortress-password.service' hosts/server/Containerfile
check "the password unit requires the decrypt unit" \
  grep -qE '^Requires=.*smortress-sops-decrypt\.service' hosts/server/units/systemd/smortress-password.service
check "the password unit is ordered after the decrypt unit" \
  grep -qE '^After=.*smortress-sops-decrypt\.service' hosts/server/units/systemd/smortress-password.service
check "the password unit is skipped without its ciphertext" \
  has 'ConditionPathExists=/run/smortress/secrets/smores-password-hash.yaml' \
  hosts/server/units/systemd/smortress-password.service
# The hash belongs in exactly one place outside /etc/shadow, and never in argv:
# chpasswd reads it on stdin. A value in the unit file would be readable by every
# local user, and an argument would be readable from /proc by any of them.
check "the password unit runs the installed guard" \
  has 'ExecStart=/usr/libexec/smortress-password' hosts/server/units/systemd/smortress-password.service
check "the image installs the password guard" has 'hosts/server/scripts/smortress-password.sh' hosts/server/Containerfile
if grep -vE '^[[:space:]]*#' hosts/server/units/systemd/smortress-password.service | grep -qE 'usermod|chpasswd'; then
  bad "the password unit carries no usermod of its own"
else
  ok "the password unit carries no usermod of its own"
fi
# shellcheck disable=SC2016  # the matched text is the guard's own line
check "the guard applies the hash through chpasswd" \
  has '| chpasswd -e' hosts/server/scripts/smortress-password.sh
check "the hash never reaches argv" lacks 'usermod -p' hosts/server/scripts/smortress-password.sh
check "the guard changes only smores" has 'account=smores' hosts/server/scripts/smortress-password.sh
check "the guard refuses a non-sha512crypt value" \
  has 'does not hold a sha512crypt hash' hosts/server/scripts/smortress-password.sh

check "firewall binds tailscale0" has '<interface name="tailscale0"/>' hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
check "firewall permits ssh only on that zone" has '<service name="ssh"/>' hosts/server/rootfs/etc/firewalld/zones/tailscale.xml
# A wildcard *listener* binds every address; `0.0.0.0` inside a CIDR
# (10.0.0.0/8) is a destination and must not trip this.
#
# A Quadlet `Exec=` or `Environment=` address is inside the container's own
# network namespace and is reachable only through a published port (checked
# above) -- unless the unit joins the host network, where the same address is a
# host listener again and nothing may excuse it.
wildcard_hits=
while IFS= read -r line; do
  [[ -n $line ]] || continue
  if [[ $line == *PublishPort=127.0.0.1* ]]; then
    continue
  fi
  file=${line%%:*}
  if [[ $line =~ :[0-9]+:(Exec|Environment)= ]] && ! grep -q '^Network=host' "$file"; then
    continue
  fi
  wildcard_hits+=$line$'\n'
done < <(grep -rInE '\b0\.0\.0\.0\b|\[::\]' hosts/server/units hosts/server/rootfs 2>/dev/null)
if [[ -n $wildcard_hits ]]; then
  bad "no wildcard listener address in units or rootfs"
else
  ok "no wildcard listener address in units or rootfs"
fi

# Applications (T5). The image ships the Quadlets and the units that make them
# work, and every application image must be our signed mirror at the pinned
# digest: the default-reject policy has no other path to a running container.
# The list is derived, not written out: a network file left out of the delivery
# makes the generator drop the container that requests it, which is how
# opdshelf.network reached the first T5 boot missing. The delivery is this image's
# COPY or a payload row (SDLC #1241), never both: a Quadlet the extension ships is
# read by the generator after the merge and started from its own [Install].
shopt -s nullglob
for q in hosts/server/units/quadlet/*.container hosts/server/units/quadlet/*.network; do
  unit=${q#hosts/server/units/quadlet/}
  [[ $unit == pattern.container ]] && continue
  if payload_ships "/usr/share/containers/systemd/$unit"; then
    ok "the extension ships hosts/server/units/quadlet/$unit"
  else
    check "image installs hosts/server/units/quadlet/$unit" has "hosts/server/units/quadlet/$unit" hosts/server/Containerfile
  fi
done
# crun 1.31 stopped creating the mount point of a mounted secret when the
# container root filesystem is read-only (podman #30301), so every delivery that
# mounts one names the secrets directory as a tmpfs first: a Quadlet with
# `Tmpfs=`, a unit or drop-in with `--tmpfs`. The pairing spans a drop-in and its
# template for the collectors, so the rule is per file that names the secret.
missing_tmpfs=()
while IFS= read -r file; do
  grep -qE 'Tmpfs=/run/secrets|--tmpfs /run/secrets' "$file" || missing_tmpfs+=("$file")
done < <(grep -rlF 'type=mount' hosts/server/units 2>/dev/null)
if ((${#missing_tmpfs[@]})); then
  bad "a mounted secret has a /run/secrets tmpfs in ${missing_tmpfs[*]} (podman #30301: crun cannot create the mount point on a read-only rootfs)"
else
  ok "a mounted secret has a /run/secrets tmpfs in every delivery"
fi
check "quadlets live where the generator scans" has '/usr/share/containers/systemd/' hosts/server/Containerfile
check "the placeholder is installed nowhere in the image" \
  lacks 'pattern.container' hosts/server/Containerfile
for unit in smortress-quadlet-secrets.service smortress-tailscale-serve.service \
  smortress-boot-counter-arm.service; do
  # A unit the payload ships is started by the tmpfiles symlink deploy.sh asserts:
  # the image cannot enable a unit it no longer has (SDLC #1239, #1241).
  if payload_ships "/usr/lib/systemd/system/$unit"; then
    ok "the extension ships $unit"
  else
    check "image enables $unit" has "$unit" hosts/server/Containerfile
  fi
done

# Deploy plane (#798, #1010). A platform deploy ends in a reboot, so the pieces
# that decide whether the new deployment stays are asserted here: the daily
# update and the arm unit that leaves greenboot's counter at rest, plus the list
# of units greenboot's required check reads.
arm_unit=$plane_units/smortress-boot-counter-arm.service
check "the counter arm unit exists" test -s "$arm_unit"
check "the counter arm runs after greenboot's healthcheck" \
  grep -qE '^After=.*greenboot-healthcheck\.service' "$arm_unit"
check "the counter arm needs a green healthcheck" \
  grep -qE '^Requires=.*greenboot-healthcheck\.service' "$arm_unit"
check "the counter arm runs after a writable /boot" \
  grep -qE '^After=.*smortress-boot-rw\.service' "$arm_unit"
check "the counter arm sets the success flag and the counter" \
  grep -qxF 'ExecStart=/usr/bin/grub2-editenv /boot/grub2/grubenv set boot_success=1 boot_counter=3' "$arm_unit"
check "the counter arm clears the GRUB default" \
  grep -qxF 'ExecStartPost=/usr/bin/grub2-editenv /boot/grub2/grubenv unset default' "$arm_unit"

# Every program a unit or a script names under /usr/libexec has to be installed by
# the image, and the set is derived rather than listed: the `smortress-src` loop
# installs only what its COPY line names and strips the `.sh`, so a helper written
# but never listed is a path the image does not have. A program is installed by one
# of the three image deliveries -- the rootfs copy, an explicit `/usr/libexec/<name>`
# destination, or the `.sh` loop -- or by the payload table, which is a fourth and
# a different one: lib/sysext/prune-image.sh takes those programs out of the image
# (SDLC #1239), so the extension's row is not a second copy of an image file but
# the only delivery. The branches are tried in that order, so a program the image
# still installs is judged as an image program and the payload cannot excuse it.
# The operator CLI is staged under the name the runbook uses.
# A comment that names a retired helper is not a dependency on it; a directive or
# a command that names one is. The derivation is a function so the fixture check
# below can hold both halves: the comment passes, the reference still fails.
libexec_programs() { # <paths...>
  grep -rnE --exclude-dir=check \
    '/usr/libexec/[A-Za-z0-9._-]*[A-Za-z0-9_-]' "$@" |
    awk '{ line = $0; sub(/^([^:]*:)?[0-9]+:/, "", line); if (line !~ /^[[:space:]]*#/) print line }' |
    grep -oE '/usr/libexec/[A-Za-z0-9._-]*[A-Za-z0-9_-]' | sed 's|.*/||' | sort -u
}
program_fixture=$(mktemp -d)
printf '# /usr/libexec/ghost-helper was retired with the old plane\n' \
  >"$program_fixture/comment.txt"
if [[ -n $(libexec_programs "$program_fixture/comment.txt") ]]; then
  bad "a comment naming /usr/libexec/<name> is not a dependency" \
    "$(libexec_programs "$program_fixture/comment.txt")"
else
  ok "a comment naming /usr/libexec/<name> is not a dependency"
fi
printf 'ExecStart=/usr/libexec/ghost-helper\n' >"$program_fixture/code.txt"
if [[ $(libexec_programs "$program_fixture/code.txt") == ghost-helper ]]; then
  ok "a real /usr/libexec/<name> reference is still a dependency"
else
  bad "a real /usr/libexec/<name> reference is still a dependency" \
    "$(libexec_programs "$program_fixture/code.txt")"
fi
rm -rf "$program_fixture"
# shellcheck disable=SC2013  # the derived names are paths and contain no blanks
for program in $(libexec_programs hosts/server/units hosts/server/rootfs scripts/*.sh hosts/server/scripts/*.sh); do
  if [[ -f hosts/server/rootfs/usr/libexec/$program ]]; then
    check "the image ships /usr/libexec/$program" test -x "hosts/server/rootfs/usr/libexec/$program"
  elif grep -qF "/usr/libexec/$program" hosts/server/Containerfile; then
    ok "the image installs /usr/libexec/$program"
  elif grep -qF "/usr/libexec/$program" images/agent-runtime/Containerfile; then
    # The agent programs ship in their own image (publish-images).
    ok "the runtime image installs /usr/libexec/$program"
  elif grep -qF "hosts/server/scripts/$program.sh" hosts/server/Containerfile; then
    ok "the image installs /usr/libexec/$program from the host tree"
  elif payload_ships "/usr/libexec/$program"; then
    ok "the extension ships /usr/libexec/$program ($sysext_manifest)"
  else
    check "the image installs /usr/libexec/$program" has "scripts/$program.sh" hosts/server/Containerfile
  fi
done
# `COPY` preserves the mode, so a program committed non-executable is a unit that
# fails with 203/EXEC at the first boot rather than at review time. The
# same holds for every shell helper: the install loop strips the `.sh` and the
# unit runs the result, which is how a helper once shipped 100644 and failed its
# unit with 203/EXEC on the first boot after a deploy.
for program in scripts/*.sh scripts/check/*.sh hosts/server/scripts/*.sh hosts/server/scripts/*/*.sh; do
  check "$program is committed executable" \
    test "$(git ls-files -s "$program" | cut -d' ' -f1)" = 100755
done
check "the loop installs every staged helper 0755" \
  has 'install -m 0755 "$f" "/usr/libexec/$(basename "${f%.sh}")"' hosts/server/Containerfile
# The deploy's own programs: every shell helper goes through the `.sh` loop.
for program in deploy-apps deploy-page; do
  check "the image installs scripts/$program.sh" has "scripts/$program.sh" hosts/server/Containerfile
done
# deploy-apps has no unit of its own: the apps role runs it, and it reaches its
# tools through the library's one resolver.
check "the resolver searches /usr/libexec" has '/usr/libexec' scripts/deploy-apps.sh

# The units the image starts at boot: the counter arm unit and the daily update
# timer.
for unit in smortress-boot-counter-arm.service smortress-platform-update.timer; do
  check "image enables $unit" has "$unit" hosts/server/Containerfile
done
# The converge tick is a timer and a timer-triggered oneshot: enabling the timer
# is the whole delivery, because a timer the image does not enable never fires.
check "the image enables the converge timer" \
  grep -qE '^[[:space:]]*smortress-apps\.timer([[:space:]]|;)' hosts/server/Containerfile
check "the converge timer starts the converge unit" \
  grep -qxF 'Unit=smortress-apps.service' hosts/server/units/systemd/smortress-apps.timer
# Fail-safe: the converge unit may not become a greenboot requirement (asserted
# where the health list is read). A tenant-side fault must cost a page, never a
# rollback of a healthy host image.
check "the converge unit is not ordered into the boot" \
  lacks 'boot-complete.target' hosts/server/units/systemd/smortress-apps.service
check "the converge unit pages on failure" \
  grep -qxF 'OnFailure=smortress-page@%n.service' hosts/server/units/systemd/smortress-apps.service

# The notify document is one `check: url` line per pinger: the helper reads a
# key, so a `value` entry would hand it a bare url and the key it needs would be
# gone.
check "notifications is a manifest document" \
  grep -qE '^notifications\.yaml[[:space:]]+[^[:space:]]+[[:space:]]+[^[:space:]]+[[:space:]]+root[[:space:]]+root[[:space:]]+0400[[:space:]]+document$' \
  hosts/server/rootfs/usr/share/smortress/secrets.manifest

# The health list is only meaningful if every line is active on a healthy host:
# a unit the image does not enable is inactive at every boot, and so is one that
# skips itself through a negated condition (the enrollment unit, after its
# marker). Both are a health check that rolls back every deployment.
units_file=hosts/server/rootfs/usr/share/smortress/deploy-units.txt
check "the health list's unit file ships in the image" test -s "$units_file"
check "the unit list is shipped by the rootfs copy" has 'COPY hosts/server/rootfs/ /' hosts/server/Containerfile
check "the health list requires the decrypt step" grep -qxF 'smortress-sops-decrypt.service' "$units_file"
check "the health list requires the pool" grep -qxF 'smortress-zpool.service' "$units_file"
# The units that hold the deploy secret are the update pair: their ping URL is
# seeded by hand after the first landing, so a failed run there must page rather
# than roll the host back onto an image that cannot deploy.
if grep -vE '^[[:space:]]*#' "$units_file" |
  grep -qE '^smortress-(platform|apps)-update\.(service|timer)[[:space:]]*$'; then
  bad "the health list requires no update unit (their secret is seeded after the first deploy)"
else
  ok "the health list requires no update unit (their secret is seeded after the first deploy)"
fi
# A unit that reads the tenant's plan must not be judged here: both of them exit 1
# on an app definition, and `is-failed` on one would roll a healthy host back for
# an app's fault.
for unit in smortress-tailscale-serve.service smortress-apps-quota.service \
  smortress-apps-ingress-reconcile.service; do
  check "the health list judges no unit that reads the tenant's plan: $unit" lacks "$unit" "$units_file"
done
# The prober is the other half of the same split, and it must fail safe: the
# oneshot reads `inactive` between runs and the timer may be failed for a
# tenant's fault, so either one in this list would roll back a healthy host.
for unit in smortress-apps.service smortress-apps.timer; do
  check "the health list requires no converge unit: $unit" lacks "$unit" "$units_file"
done
while IFS= read -r unit; do
  [[ -n $unit ]] || continue
  pattern="(^|[[:space:]])${unit//./\\.}([[:space:]]|;)"
  check "the health list lists only units the image enables: $unit" grep -qE "$pattern" hosts/server/Containerfile
  if [[ -f hosts/server/units/systemd/$unit ]] &&
    grep -qE '^[[:space:]]*ConditionPathExists[[:space:]]*=[[:space:]]*!' "hosts/server/units/systemd/$unit"; then
    bad "the health list lists no unit that skips itself: $unit"
  else
    ok "the health list lists no unit that skips itself: $unit"
  fi
done < <(awk '!/^[[:space:]]*#/ { print $1 }' "$units_file")
# That loop only judges the list one way: every line must be enabled and must not
# skip itself. Nothing noticed the reverse, so a new long-running daemon could be
# enabled by the image and assert nothing at all. Derive the candidates from the
# image's own enable block and make each one a written decision. A name with no
# file under hosts/server/units/ and no local template is a distro unit: this tree does not
# declare it, so neither its Type nor its activity is ours to read. A
# `ConditionPathExists=!` unit (or a bare oneshot) reads `inactive` on a healthy
# host -- the same reason the list excludes it -- but that exemption is the name
# set `self_skipping` below, never the directive: a directive is how a unit was
# written, while a name in that set is a decision about this host.
#
# The enable block is shell, so read it the way the shell does: a trailing
# backslash joins the next line, `#` ends a comment, `;` and `&&` separate
# commands, and a unit name may be quoted. Matching `systemctl enable \` at end of
# line instead loses the scrub timer, which is enabled on one line with a quoted
# instance, and a quoting filter on the name skips it a second time.
#
# The command is found wherever the shell would find it: `RUN`, `sudo` and `exec`
# in front of `systemctl` are skipped, and so are the options systemctl accepts
# before its subcommand (`--no-reload`, `--now`), because each shape enables a unit
# as surely as the bare form and each one used to leave this set without it. A `#`
# or `;` inside a quoted argument is out of scope, not handled quietly: the split
# above would cut the argument in half, and the Containerfile is linted shell with
# no enable line that quotes one -- a line that did would have to teach this
# parser, which is the review this comment exists to force.
image_enabled_units() { # <Containerfile>
  local line buffer='' segment word word_i
  local -a words
  while IFS= read -r line; do
    line=${line%%#*}
    line=${line//&&/;}
    if [[ $line == *\\ ]]; then
      buffer+="${line%\\} "
      continue
    fi
    buffer+=$line
    while [[ -n $buffer ]]; do
      segment=${buffer%%;*}
      if [[ $segment == "$buffer" ]]; then buffer=; else buffer=${buffer#*;}; fi
      read -r -a words <<<"$segment" || continue
      ((${#words[@]} >= 2)) || continue
      word_i=0
      while ((word_i < ${#words[@]})); do
        case ${words[word_i]} in
          RUN | sudo | exec) word_i=$((word_i + 1)) ;;
          *) break ;;
        esac
      done
      [[ ${words[word_i]-} == systemctl ]] || continue
      word_i=$((word_i + 1))
      while [[ ${words[word_i]-} == -* ]]; do
        word_i=$((word_i + 1))
      done
      [[ ${words[word_i]-} == enable ]] || continue
      for word in "${words[@]:word_i+1}"; do
        word=${word//\"/}
        word=${word//\'/}
        [[ -n $word ]] && printf '%s\n' "$word"
      done
    done
  done <"$1"
}
declare -A enabled=()
while IFS= read -r unit; do
  [[ -n $unit ]] || continue
  enabled[$unit]=1
done < <(image_enabled_units hosts/server/Containerfile)
# A parser that finds nothing must not pass the loop below vacuously, and one unit
# the enable block certainly names anchors the rest: a regression in the parser is
# a broken check, never a new exemption to write.
if [[ -n ${enabled["smortress-sops-decrypt.service"]:-} ]]; then
  ok "the enable parser finds the units the image enables"
else
  bad "the enable parser finds the units the image enables"
fi
if ((${#enabled[@]} > 0)); then
  ok "the enable parser reads a non-empty unit set"
else
  bad "the enable parser reads a non-empty unit set"
fi
# The units that legitimately read `inactive` on a healthy host, by name. This set
# is written out rather than derived from the directives the loop used to honour
# (`ConditionPathExists=!`, a bare `Type=oneshot`): derived, any new unit carried
# the exemption for free, and a template-level condition exempted every instance at
# once -- a whole class of units excused by one line in one file. A unit with such
# a directive that is not named here falls through to the list/allowlist decision,
# so an unknown name fails instead of disappearing.
declare -A self_skipping=(
  ["smortress-tailscale-up.service"]='enrolls the tailnet once: its negated enrollment marker makes it inactive after the first boot, when the work is done'
  ["smortress-access-bootstrap.service"]='holds SSH open on the wired LAN until enrollment: the same marker makes it inactive on every later boot'
  ["smortress-agent-waterfox-seed.service"]='seeds the browsing profile once: a bare one-shot, and an agent-plane fault must not roll the platform digest back'
)
# The same staleness rule as unlisted_why: a name here that the image no longer
# enables is an exemption that outlived its unit and reads like a decision.
for unit in "${!self_skipping[@]}"; do
  if [[ -z ${enabled[$unit]:-} ]]; then
    bad "the self-skipping names are enabled units: $unit (stale exemption: the enable block does not name it, so drop the entry)"
  fi
done
# An instance has no file of its own -- `smortress-zfs-ready@raw-files.service` is enabled by
# `smortress-zfs-ready@.service` -- so classify it from its template rather than skipping the
# instance, which would exempt every per-dataset instance from the check. The
# instance is any `%i`, dots included: a dataset or a variant name can carry one
# (`smortress-zfs-ready@raw-git.v2.service`), and refusing it would file the instance as a
# distro unit and skip it.
local_unit_file() { # <unit>
  local unit=$1 template
  if [[ -f hosts/server/units/systemd/$unit ]]; then
    printf 'hosts/server/units/systemd/%s\n' "$unit"
    return 0
  fi
  # The platform plane's units are rendered into the image at build time, so the
  # driver's render is where they are; a reason for one of them is still a reason
  # this tree declares.
  if [[ -f $plane_units/$unit ]]; then
    printf '%s\n' "$plane_units/$unit"
    return 0
  fi
  if [[ $unit =~ ^([^@]+)@(.+)\.service$ ]]; then
    for template in "hosts/server/units/systemd/${BASH_REMATCH[1]}@.service" \
      "$plane_units/${BASH_REMATCH[1]}@.service"; do
      if [[ -f $template ]]; then
        printf '%s\n' "$template"
        return 0
      fi
    done
  fi
  return 1
}
# Long-running units the image enables that stay out of the list, each with the
# reason it is not a serving signal for the check. Listing one would change what
# "serving" means for this host, so the decision is recorded here instead of being
# an omission. None of these reasons promises a page: the check's only `is-failed`
# consumer asks about the units in the list above, so an unlisted fault is a
# journal line and nothing else. Every key names an enabled unit, because a reason
# nobody reads is how an exemption turns permanent (the loop below fails a stale
# key), and a pattern would read as a decision while hiding the next instance.
#
# The agent plane follows the same move (SDLC #1241): a unit of it that becomes a
# Quadlet the extension ships is not a unit this image enables any more, so its
# key goes with the move rather than staying here as a decision nothing reads.
declare -A unlisted_why=(
  ["smortress-cryptsetup-hdd.service"]='best-effort HDD unlock (ExecStart=-) is green with the backup disk unplugged, so it asserts nothing about the disk'
  ["smortress-tailscale-ssh-off.service"]='ConditionPathExists on tailscaled.state: a missing state file makes systemd skip it before the first enrollment, and a skip reads inactive'
  ["smortress-nvidia-cdi.service"]='ConditionPathExists on /usr/bin/nvidia-ctk: on a host with no NVIDIA tooling the unit is skipped, not failed'
  ["smortress-selinux-nvidia-map.service"]='ConditionPathExists on the model CIL module: without SELinux or that module it is skipped, not failed'
  ["smortress-selinux-caddy-proxy.service"]='ConditionSecurity on SELinux: without SELinux there is no port label to write and the unit is skipped, not failed, and a oneshot that stays active after success reads as running for the rest of the boot'
  ["smortress-sysext-first-boot.service"]='ConditionPathExists on the extension image: a host that has one is skipped at boot, and a host that does not is one merge away from the runtime plane, so either state is healthy'
  ["smortress-sysext-boot.service"]='applies the extension already on disk before timers.target, and pages through OnFailure when it cannot: an extension-plane fault belongs to the operator, and a rolled-back image would not have merged it either'
  ["smortress-agent-mail-stream.service"]='ConditionPathExists on the Tuta bridge cert: without the cert it is skipped, not failed, until the bridge is provisioned'
  ["smortress-syncthing-gui-proxy.service"]='the loopback proxy in front of the Syncthing GUI (design #897, T1/T2): it is that GUI route, so a dead proxy is a URL that 502s, not a host that rolled back onto an image that deployed cleanly'
  # The boot counter's two units are boot plumbing, not serving signals: a host
  # that cannot write /boot has no counter, and greenboot journals that, but
  # rolling the image back would not create a writable mount or a GRUB snippet.
  # The deployments that reach this host are the ones a missing counter would
  # fail to protect, and that is a reason to fix /boot, not to boot an old image.
  ["smortress-boot-rw.service"]='remounts /boot writable before greenboot writes grubenv: a failed remount is reported by the counter unit, and rolling back would not create the mount'
  ["smortress-boot-counter.service"]='installs greenboot GRUB snippet as /boot/grub2/custom.cfg: boot plumbing, and a rolled-back image would not have a different /boot'
  ["smortress-boot-counter-arm.service"]='re-arms greenboot GRUB counter after a green boot: boot plumbing, and a rolled-back image would not have a different /boot'
  # The two Restic repository mounts are enabled and long-running, and `nofail` is
  # what makes them the opposite of a serving signal: an absent or unpowered backup
  # disk is a red destination, not a failed host. The hourly verifier pings the
  # backup check red when a destination is not current, so the plane pages on its
  # own and a missing disk must not roll the platform digest back.
  ["var-lib-restic-ssd.mount"]='the SSD Restic repository: nofail by design, and the hourly verifier pages the backup check red when it is not mounted, so a missing backup disk must not roll the platform digest back'
  ["var-lib-restic-hdd.mount"]='the HDD Restic repository: nofail by design, and the verifier pages the backup check red, so an unplugged or unpowered backup disk must not roll the platform digest back'
  # The plane's other units are not enabled by the image any more (SDLC #1239):
  # the extension ships them, so they are no candidate here -- a key for one would
  # be a stale exemption, and this table judges only what the image starts.
  # The readiness instances are one mount probe per dataset: a dataset that is
  # not mounted is a storage-plane fault no image rollback can fix, and the tenant
  # apply chain in particular is ordered after state-apps.
  ["smortress-zfs-ready@raw-files.service"]='mount probe for raw/files: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-photos.service"]='mount probe for raw/photos: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-books.service"]='mount probe for raw/books: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-music.service"]='mount probe for raw/music: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-wallpapers.service"]='mount probe for raw/wallpapers: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-git.service"]='mount probe for raw/git: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-email.service"]='mount probe for raw/email: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-calendar.service"]='mount probe for raw/calendar: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@raw-repo-archive.service"]='mount probe for raw/repo-archive: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-immich-postgres.service"]='mount probe for state/immich-postgres: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-immich-dumps.service"]='mount probe for state/immich-dumps: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-immich-media.service"]='mount probe for state/immich-media: derived media is rebuilt from the originals, so an absent mount must not roll the platform digest back'
  ["smortress-zfs-ready@state-syncthing-config.service"]='mount probe for state/syncthing-config: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-opdshelf.service"]='mount probe for state/opdshelf: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-navidrome.service"]='mount probe for state/navidrome: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-agent-local.service"]='mount probe for state/agent-local: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-agent-general.service"]='mount probe for state/agent-general: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-agent-model.service"]='mount probe for state/agent-model: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-agent-feeds.service"]='mount probe for state/agent-feeds: a storage-plane fault must not roll the platform digest back'
  ["smortress-zfs-ready@state-agent-media.service"]='mount probe for state/agent-media: a storage-plane fault must not roll the platform digest back'
)
# Judge a candidate whatever kind of unit it is. A `.service` carries a `Type`; a
# `.mount` or a `.socket` carries none and is long-running by definition, which is
# exactly the case this check exists for: `var-lib-restic-ssd.mount` was enabled,
# long-running and in neither the list nor the table, and a `*.socket` would have
# slipped through the same hole. The directive skips that used to drop a candidate
# here are now the `self_skipping` name set: this loop no longer reads a unit file
# to decide whether to judge the unit, only whether this tree declares it.
declare -A consulted=()
while IFS= read -r unit; do
  case $unit in
    *.service | *.mount | *.socket) ;;
    *) continue ;;
  esac
  local_unit_file "$unit" >/dev/null || continue
  [[ -n ${self_skipping[$unit]:-} ]] && continue
  # The deploy units are the third exclusion the list header names: their secrets
  # are seeded by hand after the first landing, so none of them is a serving signal
  # and none is judgeable here. Their timers are outside the suffix filter above.
  # And the plan readers plus the prober: their failures belong to the tenant, so
  # none may decide the platform digest. The prober's timer is outside the suffix
  # filter above and its oneshot reads `inactive` between runs, so neither is a
  # candidate here; this case states that for the service the filter now reaches.
  # The Serve reconciler reads the plan too, but it rides the extension
  # (SDLC #1241): the image enables no unit it does not ship, so it never reaches
  # this loop and a key for it here would be a decision nothing reads.
  case $unit in
    smortress-apps-quota.service | \
      smortress-apps-ingress-reconcile.service | \
      smortress-apps.service) continue ;;
  esac
  consulted[$unit]=1
  if grep -qxF -- "$unit" "$units_file" || [[ -n ${unlisted_why[$unit]:-} ]]; then
    ok "the health list accounts for the enabled unit: $unit"
  else
    bad "the health list omits a long-running unit the image enables: $unit (list it if it is a serving signal, else add it to unlisted_why with a reason)"
  fi
done < <(printf '%s\n' "${!enabled[@]}" | sort)
# The predicate above matches on a non-empty value, so a bare key cannot excuse a
# unit; this catches the other half, a key for a unit the image stopped enabling,
# which is an exemption that outlived its reason and reads like a decision.
for unit in "${!unlisted_why[@]}"; do
  if [[ -z ${enabled[$unit]:-} ]]; then
    bad "the unlisted reasons name a unit the image enables: $unit (stale exemption: the enable block does not name it, so drop the entry)"
  fi
done
# And a key is only a decision if the loop read it: a reason for an enabled unit
# that the filters above drop before the list/allow decision (a self-skipping
# name, a deploy unit, the prober) passes the staleness guard while nothing
# consults it, which is how an exemption turns permanent.
for unit in "${!unlisted_why[@]}"; do
  if [[ -z ${consulted[$unit]:-} ]]; then
    bad "the unlisted reasons are consulted: $unit (never consulted: the loop drops this unit before the list/allow decision, so the reason is read by nothing)"
  fi
done
# The counter itself is greenboot's snippet installed as /boot/grub2/custom.cfg
# (smortress-boot-counter.service): its content is the package's, so the image
# asserts what it must contain at build time (hosts/server/Containerfile) instead
# of keeping a copy in this tree to assert against.
check "a hung PID 1 reboots" \
  has 'RuntimeWatchdogSec=1min' hosts/server/rootfs/etc/systemd/system.conf.d/10-watchdog.conf
# A panic must not reboot until a bootloader counter can fall back: otherwise a
# kernel panic loops the same image forever with no userspace to roll back.
check "no panic reboot without a counter" no_file_exists hosts/server/rootfs/etc/sysctl.d/10-panic.conf
