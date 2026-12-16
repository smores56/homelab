# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The base is the moving uCore stream tag, not a digest: upstream publishes new
# streams constantly and ghcr garbage-collects superseded digests within hours, so
# a pinned digest rots into "manifest unknown". What the build records instead is
# the digest the tag resolved to, in the image's base.digest label.
if [[ $UCORE_IMAGE =~ ^[a-z0-9][a-z0-9./_-]*:[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  ok "base image tracks a stream tag"
else
  bad "base image tracks a stream tag: $UCORE_IMAGE"
fi
if [[ $UCORE_IMAGE == *:latest || $UCORE_IMAGE == *@sha256:* ]]; then
  bad "base image is neither :latest nor digest-pinned: $UCORE_IMAGE"
else
  ok "base image is neither :latest nor digest-pinned"
fi
if [[ -n ${IMAGE_REPO:-} ]]; then ok "image repository is set"; else bad "image repository is set"; fi
update_unit=$plane_units/image-update.service
# The deployment tracks the published tag, so the update names no repository and
# resolves no digest: `bootc upgrade` pulls the reference the host already boots,
# and `--apply --soft-reboot=auto` restarts only when the run staged something,
# in userspace when the target allows it. A `skopeo inspect` or a `bootc switch`
# here is the digest-pinned pipeline this host retired
# (decision:hosts-track-the-latest-tag-and-bootc-decides-the-reboot).
update_upgrades_the_deployment() { # <unit>
  grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' "$1" &&
    ! grep -qE 'skopeo|bootc switch' "$1"
}
check "the daily update upgrades the deployment it boots" \
  update_upgrades_the_deployment "$update_unit"
# The restart `--apply` requests is SIGTERM to a oneshot. Without the signal named
# as success, every staged window marks the unit failed and asks OnFailure= for a
# page while the reboot job is queued; systemd drops that page as destructive.
check "the daily update counts its own restart as success" \
  grep -qxF 'SuccessExitStatus=SIGTERM' "$update_unit"
# The same assertion on a drifted copy: a check that only ever sees the tree it
# was written for cannot fail for the reason it exists.
update_fixture=$(mktemp -d)
printf '%s\n' "ExecStart=/bin/sh -c 'digest=\$(skopeo inspect --format \"{{.Digest}}\" docker://ghcr.io/x/server:latest)'" \
  >"$update_fixture/image-update.service"
if update_upgrades_the_deployment "$update_fixture/image-update.service"; then
  bad "a digest-resolving update is refused"
else
  ok "a digest-resolving update is refused"
fi
rm -rf "$update_fixture"
# bootc's first act in a mutation is to remount /sysroot writable; with
# ProtectSystem=strict that remount is the failure unless the unit re-opens
# /sysroot itself. `/sysroot/ostree` alone produced "Initializing storage:
# Read-only file system" on every deploy.
check "the daily update lets bootc remount /sysroot" \
  grep -qxF 'ReadWritePaths=/sysroot' "$update_unit"
for pin in SOPS_SHA256 AGE_SHA256 RESTIC_SHA256 BUTANE_SHA256 COSIGN_SHA256; do
  if [[ ${!pin} =~ ^[0-9a-f]{64}$ ]]; then ok "$pin format"; else bad "$pin format"; fi
done

check "Containerfile takes a base argument" has "FROM \${BASE_IMAGE}" hosts/server/Containerfile
check "Containerfile rejects a floating base" \
  has '*:latest) echo "BASE_IMAGE must be a stream tag, not :latest' hosts/server/Containerfile
check "Containerfile rejects a digest-pinned base" \
  has 'BASE_IMAGE must be a stream tag, not a digest' hosts/server/Containerfile
check "Containerfile requires a tagged base" \
  has 'BASE_IMAGE must be a tagged reference' hosts/server/Containerfile
check "Containerfile takes the resolved base digest" has 'ARG BASE_DIGEST' hosts/server/Containerfile
check "the image records the base tag" \
  has 'org.opencontainers.image.base.name="${BASE_IMAGE}"' hosts/server/Containerfile
check "the image records the resolved base digest" \
  has 'org.opencontainers.image.base.digest="${BASE_DIGEST}"' hosts/server/Containerfile
check "the build resolves a base digest" has 'BASE_DIGEST' infra/scripts/build-image.sh
# The reusable definition both bootc hosts call, not this host's caller: the
# resolution is shared, and the caller holds only the server's trigger.
check "the publish workflow resolves a base digest" \
  has 'BASE_DIGEST' .github/workflows/publish-bootc.yml
# The base is a tag on every host, so the refresh has nothing to write there: the
# one pin `infra/scripts/refresh-pins.sh --write` may move is the laptop's NymVPN
# release, and a write that touched a base pin is the rot the doctrine forbids.
check "nothing rewrites a base pin" test -z \
  "$(grep -F 'sed -i' infra/scripts/refresh-pins.sh | grep -vF 'NYM_VERSION')"
check "Containerfile installs the public key" has 'infra/lib/containers/cosign.pub /etc/pki/containers/homelab.pub' hosts/server/Containerfile
# Podman's own timer is neither masked nor enabled any more (SDLC #1282): the
# pre-update snapshot is what makes an automatic image move safe, and it runs
# `podman auto-update` itself, so it is the only schedule an app image moves on.
check "Containerfile leaves Podman's auto-update timer alone" \
  lacks 'podman-auto-update.timer' hosts/server/Containerfile
check "the pre-update snapshot timer is a host-jobs component unit" \
  grep -qF 'Service = "state-snapshot.timer"' apps/materia/components/host-jobs/MANIFEST.toml
check "the pre-update snapshot timer starts at boot" \
  grep -qxF 'WantedBy=timers.target' apps/materia/components/host-jobs/state-snapshot.timer
check "Containerfile enables the image update timer" has 'image-update.timer' hosts/server/Containerfile
# The terminal's binary is the extension's: the host pins an upstream Zellij
# release, the publish stages it into the payload, and the image installs none.
check "the image installs no zellij" \
  lacks 'install -m 0755 zellij /usr/bin/zellij' hosts/server/Containerfile
check "the extension pins the upstream Zellij release" \
  has 'ZELLIJ_REPO=zellij-org/zellij' hosts/server/sysext/zellij.env
check "the extension pins a release tag" \
  has 'ZELLIJ_TAG=v' hosts/server/sysext/zellij.env
check "the extension ships the static musl build" \
  has 'ZELLIJ_ASSET=zellij-x86_64-unknown-linux-musl' hosts/server/sysext/zellij.env
check "the publish stages the release into the payload" \
  has 'infra/lib/sysext/zellij-payload.sh' .github/workflows/publish-sysext.yml
check "the build no longer resolves zellij" lacks 'ZELLIJ_' infra/scripts/build-image.sh
check "the Containerfile takes no zellij argument" lacks 'ZELLIJ_BUILD_TAG' hosts/server/Containerfile
check "the payload carries the terminal user units" \
  payload_ships hosts/server/sysext/payload.tsv /usr/lib/systemd/user/zellij-web.service
check "the terminal wants links come from tmpfiles" \
  has 'L /etc/systemd/user/default.target.wants/zellij-web.service' \
  hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
check "the image enables no terminal unit at build time" \
  lacks 'systemctl --global enable zellij-' hosts/server/Containerfile
# The image bakes its own SELinux store (SDLC #1374, T2): the local module and
# the two Caddy port labels are written through semodule/semanage at build time,
# so the store records the transaction the deployment finalizer's `--refresh`
# compares against. Assert the tools, the store location, the exact install and
# label sequence, the refresh, and the post-conditions the build itself proves.
check "Containerfile asserts semodule for the baked store" \
  has 'test -x /usr/bin/semodule' hosts/server/Containerfile
check "Containerfile asserts semanage for the baked ports" \
  has 'test -x /usr/bin/semanage' hosts/server/Containerfile
check "Containerfile refuses a shipped /usr SELinux store" \
  has 'test ! -e /usr/etc/selinux' hosts/server/Containerfile
check "the build bakes homelab into the store at priority 400" \
  has 'semodule -N -X 400 -i /usr/share/selinux/homelab/homelab.cil' hosts/server/Containerfile
check "the build labels 8385 then 8384 without reloading" \
  has 'for port in 8385 8384; do' hosts/server/Containerfile
check "the build takes the idempotent add-or-modify port pair" \
  has 'semanage port -N -a -t http_port_t -p tcp "$port" || semanage port -N -m -t http_port_t -p tcp "$port"' \
  hosts/server/Containerfile
check "the build labels the Materia scripts dir bin_t" \
  has "semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'" \
  hosts/server/Containerfile
check "the build takes the idempotent add-or-modify fcontext pair" \
  has "semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'" \
  hosts/server/Containerfile
check "the build verifies the Materia scripts dir is bin_t" \
  has 'semanage fcontext -l | awk' hosts/server/Containerfile
check "tmpfiles creates the Materia scripts dir" \
  has 'd /var/lib/materia/scripts 0755 root root -' \
  hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
check "tmpfiles relabels the Materia scripts dir" \
  has 'Z /var/lib/materia/scripts - - - -' \
  hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
check "the build refreshes the store after baking it" \
  has 'semodule -N --refresh' hosts/server/Containerfile
check "the build requires a compiled policy.35" \
  has 'test -f /etc/selinux/targeted/policy/policy.35' hosts/server/Containerfile
check "the build verifies homelab at priority 400" \
  has "semodule -lfull | grep -E '^[[:space:]]*400[[:space:]]+homelab" hosts/server/Containerfile
check "the build verifies both ports are http_port_t tcp" \
  has 'if (n == 8384) p8384 = 1; if (n == 8385) p8385 = 1' hosts/server/Containerfile
# One session, two creators: the timer makes `smortress` and the web server makes one
# when a browser asks for it, so both hand the session server an environment. A
# pane execs the shell the owner's config names, resolved through PATH, and only
# the shims directory has it -- a disagreement here is a blank pane and no error.
session_path=$(grep -h '^Environment=PATH=' \
  hosts/server/rootfs/usr/lib/systemd/user/zellij-main.service)
terminal_path=$(grep -h '^Environment=PATH=' \
  hosts/server/rootfs/usr/lib/systemd/user/zellij-web.service)
if [[ -n $session_path && $session_path == "$terminal_path" ]]; then
  ok "both zellij units give a session the same PATH"
else
  bad "both zellij units give a session the same PATH" \
    "smortress: ${session_path:-none}
web: ${terminal_path:-none}"
fi
# `attach --create-background` daemonizes the session server into the unit's own
# cgroup and exits, so a oneshot that stops it with the default KillMode kills
# the server it just made -- every run, silently, with the session gone again.
check "the session unit leaves the server it creates running" \
  has 'KillMode=process' hosts/server/rootfs/usr/lib/systemd/user/zellij-main.service
check "Containerfile masks the vendor bootc update timer" has 'bootc-fetch-apply-updates.timer' hosts/server/Containerfile
check "Containerfile sets the default firewall zone to drop" has '--set-default-zone=drop' hosts/server/Containerfile

# No Cloudflare SSH route (design #767 T6). SSH is tailnet-only, so the connector
# unit, its release pin, its build step, its token and the tofu objects that
# fronted it must not come back: each assertion here fails on a re-introduction.
check "no tunnel connector unit ships" test ! -e hosts/server/units/systemd/cloudflared.service
check "the image enables no tunnel connector" lacks 'cloudflared' hosts/server/Containerfile
check "no release pin installs a tunnel connector" lacks 'CLOUDFLARED' infra/lib/pins.env
check "the build fetches no tunnel connector" lacks 'cloudflared' hosts/server/Containerfile
check "the build script passes no tunnel connector pin" lacks 'CLOUDFLARED' infra/scripts/build-image.sh
check "no tunnel ciphertext ships" test ! -e secrets/cloudflared-tunnel.yaml
check "the decrypt manifest lists no tunnel ciphertext" \
  test -z "$(grep -E '^cloudflared-tunnel\.yaml[[:space:]]' hosts/server/rootfs/usr/share/homelab/secrets.manifest)"
check "no tofu object plans an ssh tunnel" lacks 'ssh_tunnel' infra/tofu
check "no tofu object routes an ssh hostname" \
  test -z "$(grep -rE 'uri[[:space:]]*=[[:space:]]*"ssh\.\$\{var\.domain\}"' infra/tofu)"
check "no ssh service token is authored" lacks '"cloudflare_zero_trust_access_service_token" "ssh"' infra/tofu

# sshd (design #767). The tailnet is the only route in and the firewall is the
# filter, so the drop-in carries no ListenAddress at all: sshd listens on every
# local address, the default zone is `drop`, and only tailscale0 accepts ssh. The
# tailnet address is per node, so no address could be bound at build time. The
# drop-in must still sort ahead of uCore's 90-enable-localhost-passwords.conf:
# sshd reads its config twice, and the second pass re-reads only the matching
# Match blocks with first-obtained-value semantics, so a file sorting after 90-
# cannot undo uCore's `PasswordAuthentication yes` for loopback.
sshd_dir=hosts/server/rootfs/etc/ssh/sshd_config.d
sshd_dropin=$sshd_dir/05-tailnet-ssh.conf
sshd_dropins=("$sshd_dir"/*.conf)
check "sshd ships exactly one drop-in" test "${#sshd_dropins[@]}" -eq 1
check "the drop-in is the tailnet one" test "$(basename "$sshd_dropin")" = 05-tailnet-ssh.conf
# A ListenAddress would either name one interface's address (impossible: the
# tailnet address is per node) or hard-code every address, which the tree-wide
# wildcard scan below forbids.
if grep -qE '^[[:space:]]*ListenAddress' "$sshd_dropin"; then
  bad "sshd leaves the listen addresses at its default"
else
  ok "sshd leaves the listen addresses at its default"
fi
# Tailnet clients arrive from their own addresses, so there is no single shared
# penalty counter left to exempt.
check "no address is exempt from the penalty counter" lacks 'PerSourcePenaltyExemptList' "$sshd_dropin"
# The key ships in the image at a path root reads: /etc/ssh is etc_t and
# world-readable, so sshd needs no uid switch, no traversal mode of its own and
# no Ignition run.
check "ssh reads the image-shipped key file" \
  has 'AuthorizedKeysFile /etc/ssh/authorized_keys.d/smores' "$sshd_dropin"
# Directive lines only: the file names the retired path in a comment, which must
# not read as a directive. Nothing may point AuthorizedKeysFile back into /var,
# where bootc reconciles nothing and only Ignition can write.
if grep -vE '^[[:space:]]*#' "$sshd_dropin" | grep -qF '/var/lib/homelab'; then
  bad "no authorised keys are delivered through /var"
else
  ok "no authorised keys are delivered through /var"
fi
check "ssh never accepts a password" has 'PasswordAuthentication no' "$sshd_dropin"
# Comment lines are dropped: the file explains uCore's block by name.
if grep -vE '^[[:space:]]*#' "$sshd_dropin" | grep -qF 'PasswordAuthentication yes'; then
  bad "ssh never re-enables a password for loopback"
else
  ok "ssh never re-enables a password for loopback"
fi
check "keyboard-interactive stays off" has 'KbdInteractiveAuthentication no' "$sshd_dropin"
check "root never logs in over ssh" has 'PermitRootLogin no' "$sshd_dropin"
check "one account may log in" has 'AllowUsers smores' "$sshd_dropin"
check "no TCP forwarding" has 'AllowTcpForwarding no' "$sshd_dropin"
check "no stream-local forwarding" has 'AllowStreamLocalForwarding no' "$sshd_dropin"
# Agent forwarding is the one channel that is on, and it is load-bearing: sshd
# creates ~/.ssh/agent and exports SSH_AUTH_SOCK only for a session that
# forwarded an agent, and pam_rssh reads that socket, so `no` here leaves every
# sudo prompt at PAM_AUTHINFO_UNAVAIL and the password as the only factor. It is
# its own directive: AllowStreamLocalForwarding does not gate it either way.
check "agent forwarding is on for the sudo tap" has 'AllowAgentForwarding yes' "$sshd_dropin"
check "no user rc file runs at login" has 'PermitUserRC no' "$sshd_dropin"
check "auth tries are bounded" has 'MaxAuthTries 10' "$sshd_dropin"
check "the grace time is bounded" has 'LoginGraceTime 60' "$sshd_dropin"
# PubkeyAuthOptions stays unset (default `none`). verify-required is a hard
# requirement, not a permission: with it set, sshd rejects every FIDO signature
# without the UV assertion, and authorized_keys has no no-verify-required to
# cancel it per key, so a touch-free resident sk- login could never work.
# touch-required is refused for the mirror-image reason: it pins the opposite
# decision where only the authorized_keys line should make it. Comments name the
# options, so the directives are what is checked.
for option in verify-required touch-required; do
  if grep -vE '^[[:space:]]*#' "$sshd_dropin" | grep -qF -- "$option"; then
    bad "ssh never pins sk signatures to $option"
  else
    ok "ssh never pins sk signatures to $option"
  fi
done
# Everything that is not a comment after the Match line is inside the block, so
# a global directive appended below it would silently become loopback-only.
check "the loopback block comes last and re-denies passwords" test \
  "$(awk '/^[[:space:]]*(#|$)/ {next} /^Match Address 127\.0\.0\.1,::1$/ {inblock=1; next} inblock' "$sshd_dropin" | tr -d '[:space:]')" \
  = PasswordAuthenticationno

# The authorised set ships in the image (design #767): one login key line, root
# owned 0644 under /etc/ssh, so sshd opens it as root and a key change arrives
# with `bootc upgrade`. It replaces the Ignition-delivered /var/lib/homelab/.ssh
# pair, which had to be smores-owned under a 0711 parent because sshd switches to
# the target uid before opening AuthorizedKeysFile, and which could only be
# written once, at install time, by an Ignition config that then drifted from the
# token in the operator's pocket.
ak_path=$(sed -nE 's/^AuthorizedKeysFile[[:space:]]+([^[:space:]]+)$/\1/p' "$sshd_dropin")
check "the drop-in names one authorised-keys file" test "$(printf '%s\n' "$ak_path" | grep -c .)" -eq 1
# The key ships from the shared root, because the edge's first-boot Ignition
# reads the same file before either image exists. infra/lib/ssh mirrors the install
# directory in kebab, so the drop-in's file name is the only part carried over.
keys_file=infra/lib/ssh/authorized-keys.d/${ak_path##*/}
check "the image ships the file the drop-in points at" test -s "$keys_file"
if grep -qvE '^(ssh-ed25519|ecdsa-sha2-nistp384) [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' "$keys_file"; then
  bad "the shipped key file carries only login key lines"
else
  ok "the shipped key file carries only login key lines"
fi
if grep -q 'sk-' "$keys_file"; then
  bad "the shipped key file carries no FIDO handle"
else
  ok "the shipped key file carries no FIDO handle"
fi
check "the shipped set is one key" test "$(grep -cE '^(ssh-ed25519|ecdsa-sha2-nistp384) ' "$keys_file")" -eq 1
# The build refuses the same mistakes, so a bad edit never reaches a host
# whose only other way in is the console.
check "the image installs the key from the shared root" \
  has 'COPY infra/lib/ssh/authorized-keys.d/smores /etc/ssh/authorized_keys.d/smores' hosts/server/Containerfile
check "the build refuses an empty key file" has 'test -s /etc/ssh/authorized_keys.d/smores' hosts/server/Containerfile
check "the build refuses a FIDO handle in the key file" \
  has "! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/smores" hosts/server/Containerfile
# Nothing delivers a key through Ignition any more. The operator's rollback key
# in smortress.bu is a different path and stays.
check "ignition no longer writes an authorised-keys file" lacks 'path: /var/lib/homelab/.ssh' hosts/server/ignition/smortress.bu
check "the Ignition key source is gone" test ! -e hosts/server/ignition/authorized-keys
# /var/lib/homelab keeps 0711 for its other tenants (the age identity, app and
# Tailscale state); no key path lives under it now.
check "the state directory keeps its traversal mode" \
  has 'd /var/lib/homelab 0711 root root -' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
check "the enrollment unit creates the state directory at the same mode" \
  has 'install -d -m 0711 /var/lib/homelab' "$plane_units/tailscale-up.service"
# git grep searches tracked files in the working tree, so the exclusion is only the check's own pattern and
# the sudo key file: the sudo credentials' public halves are committed there by
# design, and the sk-only rule above is what keeps them touch-required.
# git grep exits 1 for "no match" and >1 for "could not search", and only the
# first means clean: reading both as ok would pass a tree the grep never read.
sk_status=0
git grep -qF -- 'sk-ssh-ed25519@openssh.com' -- . \
  ':(exclude)hosts/server/check.sh' ':(exclude)hosts/server/check/*' \
  ':(exclude)hosts/server/rootfs/etc/ssh/sudo_authorized_keys' \
  ':(exclude)user/**' || sk_status=$?
case $sk_status in
  1) ok "no sk- handle is committed anywhere but the sudo key file" ;;
  0) bad "a sk- handle is committed outside the sudo key file" ;;
  *) bad "git grep failed while looking for a committed sk- handle (exit $sk_status)" ;;
esac
# Tailscale SSH stays off (design #748). Removing the flag from the enrollment
# unit only fixes the first boot; the preference lives in tailscaled's state and
# a separate unit re-asserts it every boot, which is why it must be enabled and
# must not run before there is a state to write to.
tailscale_up=$plane_units/tailscale-up.service
tailscale_off=hosts/server/units/systemd/tailscale-ssh-off.service
check "enrollment no longer asks for Tailscale SSH" has 'tailscale up --hostname=smortress' "$tailscale_up"
if grep -vE '^[[:space:]]*#' "$tailscale_up" | grep -qE -- '--ssh([= ]|$)'; then
  bad "enrollment never passes --ssh"
else
  ok "enrollment never passes --ssh"
fi
# The marker is a ConditionPathExists=! gate on the enrollment unit, so it has to
# be the last thing the unit writes: access-lockdown is what moves the wired NICs
# out of the `bootstrap` zone, and a marker written before a failed lockdown
# would record the host as enrolled with sshd still answering the LAN.
marker_line=$(grep -nF -m1 'ExecStart=/usr/bin/touch /var/lib/homelab/tailscale-enrolled' "$tailscale_up" |
  cut -d: -f1 || true)
lockdown_line=$(grep -nF -m1 'ExecStart=/usr/libexec/access-lockdown' "$tailscale_up" |
  cut -d: -f1 || true)
if [[ -n $marker_line && -n $lockdown_line ]] && ((marker_line > lockdown_line)); then
  ok "the enrollment marker is written after the LAN is closed"
else
  bad "the enrollment marker is written after the LAN is closed"
fi
check "a unit re-asserts the preference at boot" has 'ExecStart=/usr/bin/tailscale set --ssh=false' "$tailscale_off"
check "the preference is re-asserted after tailscaled starts" grep -qE '^Requires=tailscaled\.service' "$tailscale_off"
check "the preference is re-asserted after enrollment" grep -qE '^After=.*tailscale-up\.service' "$tailscale_off"
# Before `tailscale up` writes its state there is no preference to set, and the
# enrollment unit's own exec is what creates it.
check "the preference is not set before there is a state file" \
  has 'ConditionPathExists=/var/lib/tailscale/tailscaled.state' "$tailscale_off"
check "image enables the preference unit" has 'tailscale-ssh-off.service' hosts/server/Containerfile
if grep -qE '^ExecStart=.*tailscale (up|set).*--ssh(=true)?([[:space:]]|$)' "$tailscale_off"; then
  bad "the preference unit only ever disables Tailscale SSH"
else
  ok "the preference unit only ever disables Tailscale SSH"
fi

# sudo gate (design #767, T8): a touch on the agent sshd forwards, with the
# account password behind it. Asserted line by line because the order and the
# jump counts are the meaning: a successful touch skips the password and the
# failure counter and lands on authsucc, a failed touch falls through to
# pam_unix, and only a failed password reaches authfail. A bare `sufficient` on
# the touch row would terminate dispatch before authsucc ran and leave the
# faillock tally uncleared forever, so the counts are not cosmetic.
pam_sudo=hosts/server/rootfs/etc/pam.d/sudo
expected_pam='auth required pam_faillock.so preauth deny=5 unlock_time=300
auth [success=2 default=ignore] libpam_rssh.so auth_key_file=/etc/ssh/sudo_authorized_keys cue
auth [success=1 default=ignore] pam_unix.so try_first_pass
auth [default=die] pam_faillock.so authfail deny=5 unlock_time=300
auth sufficient pam_faillock.so authsucc deny=5 unlock_time=300
account include system-auth
password include system-auth
session optional pam_keyinit.so revoke
session required pam_limits.so
session include system-auth'
actual_pam=$(sed -E 's/[[:space:]]+/ /g; s/ $//' "$pam_sudo" | grep -Ev '^(#|$)' || true)
if [[ $actual_pam == "$expected_pam" ]]; then
  ok "the sudo stack is the reviewed ten rows in order"
else
  bad "the sudo stack is the reviewed ten rows in order: $(printf '%s' "$actual_pam" | tr '\n' ';')"
fi
# The touch row reads its own file, not AuthorizedKeysFile: the login credential
# is minted no-touch-required and must never satisfy sudo.
check "the touch is checked against the sudo key file" \
  has 'auth_key_file=/etc/ssh/sudo_authorized_keys' "$pam_sudo"
# success=2 is what reaches authsucc past pam_unix and the failure counter; a
# `sufficient` here would succeed the stack without ever clearing the tally.
check "the touch row jumps to authsucc instead of terminating" \
  grep -qE '^auth[[:space:]]+\[success=2 default=ignore\][[:space:]]+libpam_rssh\.so' "$pam_sudo"
# success=1 on the password reaches the same authsucc: either factor clears the
# tally, which is why both rows carry the count rather than a bare sufficient.
check "the password row jumps to authsucc too" \
  grep -qE '^auth[[:space:]]+\[success=1 default=ignore\][[:space:]]+pam_unix\.so' "$pam_sudo"
# The password fallback is the break-glass everywhere now, so there is no console
# row to match against.
check "no console break-glass row remains" lacks 'pam_succeed_if' "$pam_sudo"
# The sudoers gate is two files in infra/lib/sudoers: the shared one every host ships
# and the server's agent-socket keep. Neither host carries a copy, so what this
# holds is that the image installs the lib files and that the module the factor
# needs is still the only variable kept.
# The base ships %sudo ALL=(ALL) NOPASSWD: ALL. NOPASSWD skips
# pam_authenticate, so the touch, the password and the tally all stop applying;
# the build deletes the file and the guard above refuses a regression.
check "the build deletes the base's NOPASSWD grant" \
  has 'rm -f /etc/sudoers.d/coreos-sudo-group' hosts/server/Containerfile
check "the NOPASSWD guard still inspects the finished tree" \
  has "grep -rhvE '^[[:space:]]*#' /etc/sudoers /etc/sudoers.d" hosts/server/Containerfile
check "the agent socket is kept for pam_rssh" \
  has 'Defaults env_keep += "SSH_AUTH_SOCK"' infra/lib/sudoers/11-agent-socket
check "no other variable is kept across the sudo boundary" \
  test "$(cat infra/lib/sudoers/10-human-gate infra/lib/sudoers/11-agent-socket | grep -c '^Defaults env_keep')" = 1
check "the PIN database is gone from the stack" lacks 'pam_userdb' "$pam_sudo"
check "the account phase is still declared" grep -qE '^account[[:space:]]+include[[:space:]]+system-auth$' "$pam_sudo"
check "the password phase is still declared" grep -qE '^password[[:space:]]+include[[:space:]]+system-auth$' "$pam_sudo"
check "the session phase is still declared" grep -qE '^session[[:space:]]+include[[:space:]]+system-auth$' "$pam_sudo"
# pam_unix authenticates the PAM username, so the account that runs sudo is the
# account whose password the fallback takes.
check "the only login account is smores" grep -qE '^[[:space:]]*- name: smores$' hosts/server/ignition/smortress.bu

# sudo reads the directory in file-name order, so the pair is compared in the
# order the image installs it: the gate, then the keep.
expected_sudoers='Defaults timestamp_timeout=30
Defaults timestamp_type=tty
Defaults log_subcmds
Defaults env_keep += "SSH_AUTH_SOCK"'
actual_sudoers=$(grep -hE '^Defaults[[:space:]]' infra/lib/sudoers/10-human-gate infra/lib/sudoers/11-agent-socket)
if [[ $actual_sudoers == "$expected_sudoers" ]]; then
  ok "the sudoers gate is the reviewed four defaults in order"
else
  bad "the sudoers gate is the reviewed four defaults in order"
  printf '     got: %s\n' "$(printf '%s' "$actual_sudoers" | tr '\n' ';')" >&2
fi
check "the image installs the pair from lib" \
  has 'COPY infra/lib/sudoers/10-human-gate infra/lib/sudoers/11-agent-socket infra/lib/sudoers/20-sops-env' hosts/server/Containerfile
check "the sudoers drop-in is installed 0440" \
  has 'chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/11-agent-socket /etc/sudoers.d/20-sops-env' hosts/server/Containerfile
check "the sudoers drop-in is parsed at build time" has 'visudo -cf /etc/sudoers.d/10-human-gate' hosts/server/Containerfile
check "the agent-socket keep is parsed at build time" has 'visudo -cf /etc/sudoers.d/11-agent-socket' hosts/server/Containerfile
check "the sops env drop-in is parsed at build time" has 'visudo -cf /etc/sudoers.d/20-sops-env' hosts/server/Containerfile
check "the sops env drop-in drops every identity source" grep -q '^Defaults env_delete += ' infra/lib/sudoers/20-sops-env
# Nothing proves the base ships no NOPASSWD grant unless the build asserts it, so
# the Containerfile carries the grep and this check refuses a build that lost it.
# A NOPASSWD line would bypass pam_authenticate: no touch, no password, no tally.
check "the build fails on a NOPASSWD grant" \
  has "! grep -rhvE '^[[:space:]]*#' /etc/sudoers /etc/sudoers.d | grep -q 'NOPASSWD'" hosts/server/Containerfile
# The tailnet is the only route in, so a drop-in sshd refuses to
# parse would cost a console recovery; the build parses the shipped config
# instead of leaving the host to find out at boot.
check "the sshd configuration is parsed at build time" has 'sshd -t -o HostKey=' hosts/server/Containerfile

# pam_rssh is not packaged for Fedora, so the image builds it: the tag it clones
# and the commit it must land on are both pinned, the agent submodule is required
# (the crate vendors its protocol there) and the cdylib lands where PAM looks.
check "the image builds pam_rssh in a build stage" has 'AS sudo-build' hosts/server/Containerfile
check "the build pins a pam_rssh tag" has 'PAM_RSSH_VERSION' infra/lib/pins.env
if [[ ${PAM_RSSH_COMMIT:-} =~ ^[0-9a-f]{40}$ ]]; then ok "PAM_RSSH_COMMIT format"; else bad "PAM_RSSH_COMMIT format"; fi
check "the build refuses a retagged release" has 'rev-parse HEAD^{commit}' hosts/server/Containerfile
check "the build takes the agent submodule" has '--recurse-submodules' hosts/server/Containerfile
check "the build uses the committed lockfile" has 'cargo build --release --locked' hosts/server/Containerfile
check "the build installs the build dependencies" has 'openssl-devel pam-devel' hosts/server/Containerfile
check "the module lands where PAM loads it" has '/usr/lib64/security/libpam_rssh.so' hosts/server/Containerfile
check "the build fails if libpam_rssh is missing" has 'test -f /usr/lib64/security/libpam_rssh.so' hosts/server/Containerfile
# Both are `required` rows of the sudo stack, so their absence fails closed and
# leaves every non-root account unable to escalate at all.
check "the build fails if the failure counter is missing" has 'test -f /usr/lib64/security/pam_faillock.so' hosts/server/Containerfile
check "the build fails if the password fallback is missing" has 'test -f /usr/lib64/security/pam_unix.so' hosts/server/Containerfile
# The retired TOTP module must not come back through a stale package layer.
check "no package installs pam_oath" lacks 'install pam_oath' hosts/server/Containerfile
check "the build fails if the OATH module is present" has '! test -f /usr/lib64/security/pam_oath.so' hosts/server/Containerfile
check "no pam_userdb assert remains" lacks 'pam_userdb' hosts/server/Containerfile
check "no gdbmtool assert remains" lacks 'gdbmtool' hosts/server/Containerfile
check "tmpfiles no longer creates a sudo usersfile directory" \
  lacks '/var/lib/homelab/sudo' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf

# Every image reference this host runs is exactly a row's runtime reference
# (SDLC #1282): the Quadlets name it, and so do the units that run podman
# themselves, through `Environment=<NAME>_IMAGE=`. A digest here is the pin this
# host retired: it cannot move, so the update path would be a commit and a deploy
# again, and the restore point would be a rule with nothing to protect.
#
# The table is the rule, not a description of today's tree: an off-table
# upstream, a version tag and a digest all fail the same assertion, which is what
# keeps `podman auto-update` from silently covering only the images that happened
# to be written the new way.
# shellcheck source=../../infra/scripts/quadlet-images.sh disable=SC1091
source "$repo/infra/scripts/quadlet-images.sh"
app_image_refs_are_table_refs() { # <file>...
  local file ref bad=0
  for file in "$@"; do
    while IFS= read -r ref; do
      if ! app_image_matches "$ref"; then
        printf '%s: %s is not a table image reference\n' "$file" "$ref" >&2
        bad=1
      fi
    done < <(sed -n 's/^Image=//p; s/^Environment=[A-Z][A-Z0-9_]*_IMAGE=//p' "$file")
  done
  ((! bad))
}
check "every image reference the host runs is in the table" \
  app_image_refs_are_table_refs hosts/server/units/quadlet/*.container \
  apps/materia/components/*/*.container apps/materia/components/*/*.service \
  hosts/server/units/systemd/*.service hosts/server/units/systemd/*.service.d/*.conf
float_fixture=$(mktemp -d)
printf '[Container]\nImage=ghcr.io/smores56/homelab/immich-server@sha256:%s\n' \
  "$(printf 'a%.0s' {1..64})" >"$float_fixture/pinned.container"
if app_image_refs_are_table_refs "$float_fixture/pinned.container"; then
  bad "a digest-pinned application image is refused"
else
  ok "a digest-pinned application image is refused"
fi
printf 'Environment=RESTIC_IMAGE=docker.io/restic/restic:0.19.1\n' \
  >"$float_fixture/upstream.service"
if app_image_refs_are_table_refs "$float_fixture/upstream.service"; then
  bad "an off-table application reference is refused"
else
  ok "an off-table application reference is refused"
fi
rm -rf "$float_fixture"

# The extension's release comes from the release image the payload is resolved
# from, never a hand-written fact (SDLC #1389): systemd ignores a mismatched
# extension at log_debug, so one derived value is the only version a merge
# cannot silently disagree with. The laptop's own pin comparison became this
# shared assertion when the fact left every host.
sysext_release_derived() {
  grep -qF -- '--release-image' infra/lib/sysext/build.sh || return 1
  grep -qF 'extension-release.$host' infra/lib/sysext/build.sh || return 1
  ! grep -rqF 'SYSEXT_VERSION_ID' infra/lib/hosts.d || return 1
  grep -qF -- '--release-image "$RELEASE"' .github/workflows/publish-sysext.yml
}
check "the extension release is derived from the payload's release image" \
  sysext_release_derived
