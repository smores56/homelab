# Derived bootc image for smorespro: Fedora's minimal bootc base plus the
# login, network and firmware contract. Built by homelab-tooling build-image
# laptop and published by .github/workflows/publish.yml, with the
# repository root as the build context: the signature policy, the public key
# and the sudoers gate this image shares with the other hosts live in
# units/platform/state/, which no host tree contains. This host's own tree is
# units/hosts/laptop/.
#
# The base is the moving fedora-bootc release tag, resolved to a digest at build
# time. Everything added here is the boot contract: greetd and the login
# wrapper, PAM/polkit/FIDO2/fprintd login, NetworkManager/Wi-Fi/Bluetooth
# firmware, systemd-resolved, nftables/firewalld and the firewall zones, the
# Flatpak client with its masked system helper, plymouth/kargs, SELinux/sysext
# trust, container policy, the updater material and the remaining host
# services. User tools (Zellij, jq, ImageMagick, wl-clipboard, OpenCode CLI and
# Syncthing) and desktop Flatpaks live in the dotfiles mise profiles. The
# runtime plane lives in four signed system-extension layers under
# units/hosts/laptop/state/sysext/layers/: laptop-desktop-runtime
# (session/desktop runtime stack and shared library closure),
# laptop-session-apps (Umbriel/portal/Noctalia/Luciole/theme and Ghostty),
# laptop-credential-apps (1Password and Zen /opt trees), and laptop-network
# (Tailscale). No image signing key, secret or per-machine state enters the
# image.
#
# Flatpak is the user app runtime: the image installs the client and declares
# /var/lib/flatpak, while the desktop-linux mise profile adds Flathub and
# installs the GUI apps under $HOME.
#
# 1Password's Linux system authentication is a polkit/PAM path, and the Flatpak
# supports neither that nor the browser/SSH-agent integrations, so the native
# RPM rides laptop-credential-apps from
# units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env.
# Zen rides the same layer under /opt/zen from zen.env. The image keeps the
# PAM/polkit/sysusers contract (including the fixed GIDs 1500/1501), the
# polkit action, the browser allowlist and the Fedora library closure lives in
# laptop-desktop-runtime.

ARG BASE_IMAGE
# Shared pinned Python/uv runtime image published from units/python-base. The
# final bootc image copies its runtime and the workspace venv built below.
ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest

{{include:update-plane:laptop}}
{{include:boot-helper-runtime:laptop}}

FROM ${BASE_IMAGE}

ARG BASE_IMAGE
# The tag moves, so the digest the builder resolved from it is passed in and
# labelled below: the label is how a built image still declares its base.
ARG BASE_DIGEST

LABEL org.opencontainers.image.title="smorespro image" \
      org.opencontainers.image.description="Fedora bootc base with an Umbriel session for the smorespro laptop" \
      org.opencontainers.image.source="https://github.com/smores56/homelab" \
      org.opencontainers.image.base.name="${BASE_IMAGE}" \
      org.opencontainers.image.base.digest="${BASE_DIGEST}" \
      org.opencontainers.image.vendor="smores56"

# The base is minimal: it ships systemd, NetworkManager, polkit, fwupd and
# firmware splits. The desktop stack is not explicit here because it lives in
# the four runtime sysext layers; this image carries only the boot contract.
#
# iwlwifi-mld-firmware is not optional: this laptop's CNVi radio is MLD-only,
# and fedora-bootc ships no iwlwifi firmware package at all.
#
# glibc-langpack-en is not optional: the base ships /etc/locale.conf with
# LANG=en_US.UTF-8 and no langpacks, so every bash prints a setlocale warning.
#
# systemd-resolved is the network resolver contract: the base ships it and
# NetworkManager delegates DNS to it. Listing and enabling it here keeps a
# future base refresh from silently taking that contract away.
#
# pam-u2f serves the login and escalation stacks from the same shipped
# /etc/u2f_mappings: /etc/pam.d/login calls it with pinverification=1 and
# userpresence=1, so the lock screen and a TTY ask for the FIDO2 PIN plus a
# touch; /etc/pam.d/sudo and polkit-1 call it with pinverification=0 and
# userpresence=1 ahead of pam_unix, so escalation is touch-only with the account
# password behind it and never spends the PIN budget the disk keyslot shares.
# There is no per-user ~/.config/Yubico/u2f_keys.
# pamu2fcfg is the separate package that produced the shipped
# /etc/u2f_mappings. Both are Fedora packages; nothing is compiled here.
#
# FIDO2 here is HID only. libfido2 (which pam-u2f requires and
# systemd-cryptenroll dlopens) talks to /dev/hidraw; nothing in the unlock or
# disk path needs a smartcard, so pcsc-lite, opensc and pcscd stay out.
#
# The keyboard/console locale is a base OS concern; the desktop, session,
# credential and network runtime packages with their Terra/Fedora dependency
# closure ride the four signed sysext layers, so no image package transaction
# resolves or installs extension payloads here.
#
# fprintd/fprintd-pam are the login-critical fingerprint stacks and stay in
# the image; the fingerprint policy is login, not desktop runtime.
#
# systemd-resolved is the network resolver contract. nftables backs firewalld,
# and systemd-container carries systemd-dissect, which sysext-update needs to
# read a fetched layer's extension-release before installing it.
#
# openssh-server is always installed and sshd.service enabled: the laptop is
# Warpgate's third root target (design:host-access). The shipped drop-in keeps
# the listener tailnet-only behind firewalld's public/tailnet zones.
#
# libnotify is the update reminder's notifier and git seeds the Materia source
# clone before the laptop controller's first sync; both are boot-contract
# packages. policycoreutils supplies semanage/semodule for the image-built
# SELinux bin_t label on /var/lib/materia/scripts, and podman supplies the
# rootful Podman socket and CLI the controller and Materia Quadlets require.
# The user tools have moved to the mise user plane and the top-level Flatpaks.
RUN --mount=type=cache,target=/var/cache/dnf,sharing=locked \
    --mount=type=cache,target=/var/cache/libdnf5,sharing=locked \
    set -eux; \
    dnf5 -y --setopt=install_weak_deps=False install \
      greetd glibc-langpack-en \
      flatpak \
      NetworkManager-wifi NetworkManager-bluetooth wpa_supplicant bluez \
      iwlwifi-mld-firmware \
      systemd-resolved nftables systemd-container \
      pam-u2f pamu2fcfg \
      fprintd fprintd-pam \
      plymouth plymouth-system-theme \
      libnotify \
      git firewalld openssh-server policycoreutils podman; \
    printf '[Daemon]\nTheme=bgrt\n' > /etc/plymouth/plymouthd.conf; \
    for kdir in /usr/lib/modules/*/; do \
      kver=$(basename "${kdir%/}"); \
      dracut --force --no-hostonly --no-hostonly-cmdline --force-add plymouth \
        "/usr/lib/modules/$kver/initramfs.img" "$kver"; \
    done; \
    rm -rf /var/cache/libX11 /var/cache/swcatalog /var/lib/dnf /var/cache/ldconfig \
      /var/log/dnf5.log /var/log/dnf5.log.*; \
    rm -rf /run/dnf /run/selinux-policy /run/tuned

# Fedora's flatpak package ships a polkit rule that lets any active local wheel
# user install, uninstall or modify system Flatpaks without authenticating, and
# its policy leaves system update and prune actions allowed for active local
# users. This desktop uses only the user installation, so remove the rule, mask
# the system helper and drop its D-Bus activation file; no system-scope Flatpak
# action can bypass the touch-first escalation stack.
RUN set -eux; \
    rm -f /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules \
      /usr/share/dbus-1/system-services/org.freedesktop.Flatpak.SystemHelper.service; \
    test ! -e /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules; \
    test ! -e /usr/share/dbus-1/system-services/org.freedesktop.Flatpak.SystemHelper.service

# 1Password's app rides the runtime layers under /opt; the image owns the
# authentication contract and the helper groups the extension's payload gives
# setgid bits to. The helper groups must be normal groups (GID >= 1000): the
# app's IPC layer rejects a peer whose effective GID is a system group with
# PipeAuthError(NoCreds), which surfaces as the browser extension not seeing the
# app. 1500/1501 sit above this laptop's user allocation, which starts at 1000;
# sysusers.d declares the same names and GIDs. The app's %post is not run by the
# sysext build, and the vendor auto-update repo is never shipped; the sysext pin
# in layers/laptop-credential-apps/1password.env is the update path.
RUN set -eux; \
    getent group onepassword >/dev/null || groupadd --gid 1500 onepassword; \
    getent group onepassword-mcp >/dev/null || groupadd --gid 1501 onepassword-mcp

# Zen is self-contained; its GTK3/NSS closure lives in laptop-desktop-runtime.
# Its tarball, /opt/zen tree, launcher, desktop entry, icons,
# native-messaging manifests and force-install policy ride
# laptop-credential-apps (`.../layers/laptop-credential-apps/zen.env`), so the
# image carries none of it.

# Configuration: the greetd autologin and the image-owned start-session, the
# login and sudo PAM stacks with the FIDO2 mapping both read, the key-only root
# sshd drop-in and the firewall/polkit policy.
COPY units/hosts/laptop/state/rootfs/ /
# The laptop-owned controllers: the Materia runtime controller/timer and the
# operator-keyed tailnet join unit. They live under state/systemd so their
# boot scope is declared beside the allowlist.
COPY units/hosts/laptop/state/systemd/ /usr/lib/systemd/system/
# The shared Warpgate public key is the sole root key the laptop sshd accepts;
# no operator login key is copied to this path. Source mode is 0640 in git and
# the build check below sets root:root 0644.
{{include:local-auth:laptop-ssh}}
# Build-check copy only; the assertions below compare it with the installed
# file and remove it in the same layer.
{{include:local-auth:laptop-ssh-check}}

# The always-on laptop sshd is Warpgate's third root target, so a malformed
# drop-in or missing/wrong key file would either lock out the only remote root
# login or leave password auth open. A build carries no host keys yet and sshd
# refuses to parse without one, so the checks run against a throwaway key that
# is deleted in the same layer. `sshd -t` proves the drop-in parses;
# `sshd -T -C` proves the effective policy from both a public and a loopback
# address (no base drop-in re-enables password or root-password login), and the
# effective listenaddress lines prove the default wildcard pair with no
# base-drop-in ListenAddress override: firewalld's public zone and the tailnet
# ACL gate the network path, not an sshd bind address. OpenSSH 10 prints
# CamelCase keywords and values in `sshd -T`, so exact matches lowercase the
# output first.
RUN set -eux; \
    chown root:root /etc/ssh/authorized_keys.d/warpgate; \
    chmod 0644 /etc/ssh/sshd_config.d/05-tailnet-ssh.conf /etc/ssh/authorized_keys.d/warpgate; \
    mkdir -p /run/sshd; \
    tmp=$(mktemp -d); \
    ssh-keygen -q -t ed25519 -N '' -f "$tmp/hostkey"; \
    sshd -t -o HostKey="$tmp/hostkey"; \
    cmp -s /run/build/warpgate.pub /etc/ssh/authorized_keys.d/warpgate || { echo "the shipped root key differs from the shared Warpgate public key" >&2; exit 1; }; \
    rm -f /run/build/warpgate.pub; \
    test -s /etc/ssh/authorized_keys.d/warpgate || { echo "the shipped Warpgate authorized-keys file is missing or empty" >&2; exit 1; }; \
    ! grep -qvE '^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/warpgate || { echo "the Warpgate key file must be one OpenSSH Ed25519 public-key line" >&2; exit 1; }; \
    test "$(wc -l < /etc/ssh/authorized_keys.d/warpgate)" -eq 1 || { echo "the Warpgate key file must carry exactly one key line" >&2; exit 1; }; \
    ! grep -q 'PRIVATE KEY' /etc/ssh/authorized_keys.d/warpgate || { echo "the Warpgate authorized-keys file carries private key material" >&2; exit 1; }; \
    ! grep -q 'sk-' /etc/ssh/authorized_keys.d/warpgate || { echo "the Warpgate key file carries a FIDO handle; the target uses a plain Ed25519 key" >&2; exit 1; }; \
    ! grep -rqEi '^[[:space:]]*ListenAddress[[:space:]]' /etc/ssh/sshd_config.d || { echo "an sshd drop-in sets ListenAddress; the laptop keeps the default wildcard listener and firewalld gates the network path" >&2; exit 1; }; \
    for addr in 203.0.113.7 127.0.0.1; do \
      effective=$(sshd -T -o HostKey="$tmp/hostkey" -C "user=root,host=localhost,addr=$addr" | awk '{ print tolower($0) }'); \
      for expected in 'passwordauthentication no' 'kbdinteractiveauthentication no' 'permitemptypasswords no' 'pubkeyauthentication yes' 'allowusers root' 'authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate' 'x11forwarding no' 'allowagentforwarding no' 'allowtcpforwarding no' 'allowstreamlocalforwarding no' 'permituserrc no' 'maxauthtries 10' 'logingracetime 60'; do \
        printf '%s\n' "$effective" | grep -qx "$expected" || { echo "effective sshd policy from $addr lacks: $expected" >&2; exit 1; }; \
      done; \
      printf '%s\n' "$effective" | grep -qxE 'permitrootlogin (prohibit-password|without-password)' || { echo "effective sshd policy from $addr does not allow root by key only" >&2; exit 1; }; \
    done; \
    listeners=$(sshd -T -o HostKey="$tmp/hostkey" | awk '{ print tolower($0) }'); \
    test "$(printf '%s\n' "$listeners" | grep -c '^listenaddress ')" -eq 2 || { echo "effective sshd listener is not the default wildcard pair; the tailnet-only path relies on firewalld" >&2; exit 1; }; \
    printf '%s\n' "$listeners" | grep -qx 'listenaddress \[::\]:22' || { echo "effective sshd does not listen on the default IPv6 wildcard" >&2; exit 1; }; \
    printf '%s\n' "$listeners" | grep -qx 'listenaddress 0\.0\.0\.0:22' || { echo "effective sshd does not listen on the default IPv4 wildcard" >&2; exit 1; }; \
    rm -rf "$tmp"

# The 1Password app is a pinned payload in the runtime layers, and its recipe
# reproduces the RPM %post modes; the image owns the security contract around
# it: sysusers, the polkit action, the PAM stack and the browser allowlist.
# Assert what state/rootfs/ installs here, and that no app payload remains in the image.
RUN set -eux; \
    test -s /usr/lib/sysusers.d/onepassword.conf; \
    test -s /etc/1password/custom_allowed_browsers; \
    test -s /usr/share/polkit-1/actions/com.1password.1Password.policy; \
    test "$(getent group onepassword | cut -d: -f3)" = 1500; \
    test "$(getent group onepassword-mcp | cut -d: -f3)" = 1501; \
    test ! -e /opt/1Password; \
    test ! -e /usr/bin/1password; \
    test ! -L /usr/bin/1password; \
    test ! -e /usr/bin/1password-mcp; \
    test ! -L /usr/bin/1password-mcp; \
    test ! -e /etc/yum.repos.d/1password.repo

# The Python runtime: the shared python-base runtime and the workspace venv
# built in the python-runtime stage are copied in and the venv is put on PATH.
# No host command reaches for a source tree or a PYTHONPATH assumption.
COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python
COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv
ENV PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# The runtime layers (SDLC #1243): the session config lives under /usr/share
# and arrives as signed DDIs, so changing it is not a change to this image. The
# shared sysext-support module ships the verity trust anchor, signed policy,
# updater program/units and the image-owned layer configuration for all hosts.
{{include:sysext-support:support}}
{{include:core-boot:render-units-laptop}}
{{include:core-boot:shell-lib}}

# The containers signature policy is one contract with one per-host table, and
# this image is where the two meet: units/platform/state/containers/policy.json is the half no
# host may vary and policy.d/laptop.json is this host's registry trust. It is
# rendered here so the image ships the document and never a second copy of it;
# the same renderer is what the Ignition render and the publish job call.
{{include:container-policy:laptop}}
# Materia installs executable component scripts under /var/lib/materia/scripts
# and systemd runs them directly. Label the tree bin_t in the image policy
# store; tmpfiles relabels the live tree at boot.
{{include:materia-runtime:laptop}}

# The sudoers gate is the pair every host shares; this image's touch factor is
# pam_u2f over HID, so it installs no agent-socket keep beside it.
{{include:local-auth:laptop-sudoers}}

# The escalation stack in /etc/pam.d/sudo is a touch on a key listed in the
# shipped /etc/u2f_mappings, with the account password behind it. git stores
# only 0644 and 0755 and sudo refuses a drop-in that is not root-owned 0440, so
# the mode is set here; visudo then proves the shipped stack parses instead of
# leaving it to the first sudo after a boot.
RUN set -eux; \
    chown root:root /etc/sudoers.d/10-human-gate /etc/sudoers.d/20-sops-env; \
    chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/20-sops-env; \
    visudo -c

# A passwordless rule skips pam_authenticate entirely, so the escalation stack's
# pam_u2f row would never run and sudo would open with no prompt to show it; the
# pattern below is the one no line this image ships may grant.
RUN set -eux; \
    test -d /etc/sudoers.d; \
    if grep -rqE '^[^#]*NOPASSWD' /etc/sudoers /etc/sudoers.d; then \
      echo "a sudoers rule grants passwordless escalation, which skips the touch stack" >&2; \
      exit 1; \
    fi

# bootc images enable units at build time; the generator picks the rest up
# from their [Install] sections.
#
# bootc updates are staged, never applied: the rendered image-update.service
# takes no argument, so a run stages a deployment and returns, and that deployment
# applies at the next shutdown a person asked for -- a laptop that reboots itself
# mid-session lands at the disk's FIDO2 prompt with nobody there to touch the key.
# The base's two updaters are masked: the vendor bootc timer is the `bootc upgrade
# --apply` cycle an hour after boot and every 8h with jitter, and rpm-ostree's own
# automatic timer would race it for the same deployment. One updater, one window.
RUN set -eux; \
    systemctl enable \
      greetd.service \
      dp-edid-reprobe.service \
      firewalld.service \
      firewall-zones.service \
      sshd.service \
      plymouth-start.service \
      plymouth-quit.service \
      plymouth-quit-wait.service \
      systemd-resolved.service \
      sysext-update.timer \
      sysext-boot.service \
      image-update.timer \
      sysext-first-boot.service \
      podman.socket \
      materia-update.service \
      materia-update.timer \
      tailscale-up.service; \
    systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer \
      flatpak-system-helper.service; \
    systemctl set-default graphical.target

# The parts of the enable above cannot prove about itself: the boot unit is
# enabled and ordered before the targets it fills, the merge has a trust anchor,
# and the renderer was handed this host's template set -- the sysext units and the
# update pair, whose service stages and never applies, whose timer is enabled, and
# whose base-shipped predecessor is masked.
RUN set -eux; \
    test -e /etc/systemd/system/multi-user.target.wants/sshd.service; \
    test -x /usr/sbin/sshd; \
    test -e /etc/systemd/system/multi-user.target.wants/sysext-boot.service; \
    grep -qxF 'Before=timers.target multi-user.target shutdown.target' \
      /usr/lib/systemd/system/sysext-boot.service; \
    grep -qxF 'ExecStart=/usr/libexec/sysext-update --boot' \
      /usr/lib/systemd/system/sysext-boot.service; \
    test -x /usr/libexec/sysext-update; \
    test -x /usr/bin/systemd-dissect; \
    test -x /usr/libexec/homelab/venv/bin/python; \
    test -d /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/boot_helper; \
    test -z "$(find /usr/libexec/homelab/venv -name 'check*.py' -print -quit)" || { echo "a check module reached the runtime venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling || { echo "the full tooling package reached the runtime venv" >&2; exit 1; }; \
    test ! -e /usr/bin/homelab-tooling; \
    test -e /usr/lib/verity.d/homelab-sysext.crt; \
    test -e /usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf; \
    grep -qxF 'ExecStart=/usr/bin/bootc upgrade' /usr/lib/systemd/system/image-update.service; \
    ! grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|bootc switch|skopeo)' /usr/lib/systemd/system/image-update.service; \
    grep -qxF 'Persistent=true' /usr/lib/systemd/system/image-update.timer; \
    test -e /etc/systemd/system/timers.target.wants/image-update.timer; \
    test -L /etc/systemd/system/bootc-fetch-apply-updates.timer; \
    test ! -e /usr/lib/systemd/system/deploy-page@.service; \
    test -x /usr/bin/podman; \
    test -f /usr/lib/systemd/system/materia-update.service; \
    test -f /usr/lib/systemd/system/materia-update.timer; \
    test -f /usr/lib/systemd/system/tailscale-up.service; \
    test -e /etc/systemd/system/multi-user.target.wants/materia-update.service; \
    test -e /etc/systemd/system/timers.target.wants/materia-update.timer; \
    test -L /etc/systemd/system/sockets.target.wants/podman.socket; \
    test -e /etc/systemd/system/multi-user.target.wants/tailscale-up.service; \
    test -f /etc/selinux/targeted/policy/policy.35; \
    semanage fcontext -l | awk '$1 == "/var/lib/materia/scripts(/.*)?" && $NF ~ /:bin_t:/ { found = 1 } END { exit !found }'; \
    test ! -e /var/lib/homelab/age/keys.txt; \
    test ! -e /etc/homelab/tailscale-authkey; \
    test ! -e /etc/homelab/notifications.yaml; \
    test ! -e /var/lib/materia/first-sync.complete; \
    test ! -e /var/lib/homelab/tailscale-enrolled; \
    test ! -e /var/lib/materia/source; \
    test ! -e /var/lib/materia/components; \
    ! grep -rqE 'AGE-SECRET-''KEY-|tskey-''auth-|[[:space:]]BEGIN (RSA |OPENSSH )?PRIVATE KEY' /etc /usr/lib/systemd/system /usr/share/homelab

# The firewall zones are files the host owns no copy of: firewalld reads /etc
# and /etc is never overlaid, so the image ships the zones and a unit installs
# them before firewalld starts. The asserts are what the enable cannot say --
# that the installer made it in and is executable, that the enable is wanted by
# firewalld rather than by a target so a host that disabled firewalld does not
# run a unit writing files nothing reads, and that the shipped public zone
# omits ssh while the source-bound tailnet zone admits only ssh without binding
# tailscale0.
{{include:firewall:laptop}}

# The reminder is the other half of a stage-only laptop: nothing reboots it, so
# the person at the keyboard has to be told a staged deployment is waiting. It is
# a user unit enabled globally because a bootc build has no logged-in user to
# preset a unit for, and a user unit at all because greetd's autologin session is
# not a login shell, so /etc/profile.d never runs for the only user this laptop
# has. Syncthing now runs from the dotfiles mise user service instead.
#
# The asserts are the parts the enable cannot prove about itself: that this image
# can notify at all, that the program the unit runs is executable, and that the
# reminder's symlink is in the image rather than made at some login.
{{include:desktop-login:reminder}}

# Fail the build if the base is not the fedora-bootc release tag or the shipped
# policy no longer rejects by default. A digest here would pin a manifest quay
# collects within hours, and :latest would track an unscheduled release.
RUN set -eux; \
    case "${BASE_IMAGE}" in \
      *@sha256:*) \
        echo "BASE_IMAGE is digest-pinned; the release tag is what the build resolves" >&2; exit 1 ;; \
      quay.io/fedora/fedora-bootc:latest) \
        echo "BASE_IMAGE is :latest; the release tag is what the build resolves" >&2; exit 1 ;; \
      quay.io/fedora/fedora-bootc:*) ;; \
      *) echo "BASE_IMAGE is not a quay.io/fedora/fedora-bootc release tag" >&2; exit 1 ;; \
    esac; \
    /usr/libexec/homelab/venv/bin/python -c 'import json; p=json.load(open("/etc/containers/policy.json")); assert p["default"][0]["type"] == "reject"; assert p["transports"]["docker"]["ghcr.io/smores56/homelab/laptop"][0]["keyPath"] == "/etc/pki/containers/homelab.pub"; assert p["transports"]["docker"]["ghcr.io/smores56/homelab-platform/laptop"][0]["keyPath"] == "/etc/pki/containers/homelab.pub"; assert p["transports"]["docker"]["ghcr.io/smores56/homelab"][0]["keyPath"] == "/etc/pki/containers/homelab.pub"; assert p["transports"]["docker"]["ghcr.io/stryan/materia"] == [{"type": "insecureAcceptAnything"}]; assert p["transports"]["docker"]["cr.agentgateway.dev/agentgateway"] == [{"type": "insecureAcceptAnything"}]'; \
    test -s /etc/pki/containers/homelab.pub

# The hidden boot menu is a seed for /boot/grub2/custom.cfg, and the generated
# grub.cfg sources that file only because bootupd's 41_custom drop-in says so.
# bootupd rewrites the config only on install and adoption, so a base that
# dropped or renamed the drop-in would leave the seed inert with the menu back
# and nothing else failing. Prove the drop-in the seed rides on is there.
RUN set -eux; \
    grep -qF 'source $prefix/custom.cfg' \
      /usr/lib/bootupd/grub2-static/configs.d/41_custom.cfg

# The unlock path and the escalation gate are both pam_u2f, and the lock screen
# also dlopens libfido2 through systemd-cryptenroll, so a base refresh that
# dropped pam_u2f.so or libfido2 would fail at the lock screen rather than at
# boot. A missing pam_u2f.so would not fail sudo at all: pam_unix is the
# fallback row and reaches authsucc on its own, so escalation would quietly stop
# offering the tap while the password kept working. Fail the build instead.
#
# The other two modules the sudo stack names are Fedora's own, and they fail the
# other way: pam_faillock.so and pam_unix.so are `required` rows, so a base that
# dropped either locks every non-root account out of sudo rather than degrading
# to one factor. Assert all three by path.
RUN set -eux; \
    test -f /usr/lib64/security/pam_u2f.so; \
    test -f /usr/lib64/security/pam_faillock.so; \
    test -f /usr/lib64/security/pam_unix.so; \
    command -v pamu2fcfg systemd-cryptenroll cryptsetup >/dev/null

# The login and escalation gates share the shipped /etc/u2f_mappings. Every
# pam_u2f failure falls through the sudo stack's default=ignore to the password,
# so a mapping that is unreadable, unparsable or wrongly owned would make sudo
# password-only with no other signal at the prompt; pam_u2f logs a warning about
# a bad mode and nothing else. Prove the file is one it will parse as root:
# present, non-empty, root-owned 0644, at least one credential line, and no
# +pin. pamu2fcfg -N writes +pin, which makes pam_u2f demand the FIDO2 PIN even
# where the stack says pinverification=0; that PIN is the disk keyslot's, and
# keeping its budget out of sudo's reach is what the stack exists to do. The
# login stack sets pinverification=1 instead, so it asks for the PIN without the
# flag in the file. Prove both PAM stacks name the file, too.
RUN set -eux; \
    test -s /etc/u2f_mappings; \
    test "$(stat -c %U:%G /etc/u2f_mappings)" = root:root; \
    test "$(stat -c %a /etc/u2f_mappings)" = 644; \
    grep -qE '^[^#:]+:[^:]*,.*' /etc/u2f_mappings; \
    ! grep -qF '+pin' /etc/u2f_mappings; \
    grep -q 'authfile=/etc/u2f_mappings' /etc/pam.d/login; \
    grep -q 'pinverification=1' /etc/pam.d/login

# Login wrapper, the reminder's notifier and the absence of alternate session
# shells stay image checks. wl-copy and wl-paste are mise user tools now.
RUN set -eux; \
    test -x /usr/bin/start-session; \
    test ! -e /usr/bin/kitty; \
    test ! -e /usr/bin/niri; \
    test ! -e /usr/bin/niri-session; \
    test ! -e /usr/bin/wl-copy; \
    test ! -e /usr/bin/wl-paste; \
    test -x /usr/bin/notify-send; \
    test ! -e /usr/lib64/libfuse.so.2; \
    test ! -e /usr/bin/fusermount

# Flatpak is the user app runtime: the image ships the client, and the user
# installation directory is declared in tmpfiles.
RUN set -eux; test -x /usr/bin/flatpak

# The exact package set this image shipped, so a running host can be compared
# with its image. Neither the base's packages nor these are version-locked, so
# this file is the record of what a given build contained. The record lives
# under /usr/share/image-manifest, a name by type: the image is the namespace it
# describes.
RUN set -eux; \
    mkdir -p /usr/share/image-manifest; \
    rpm -qa --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\n' | sort > /usr/share/image-manifest/package-manifest

# No later package transaction may restore a passwordless Flatpak polkit rule
# or an activatable system helper.
RUN set -eux; \
    ! grep -rlq 'org\.freedesktop\.Flatpak' /usr/share/polkit-1/rules.d; \
    test -L /etc/systemd/system/flatpak-system-helper.service; \
    test "$(readlink /etc/systemd/system/flatpak-system-helper.service)" = /dev/null; \
    test ! -e /usr/share/dbus-1/system-services/org.freedesktop.Flatpak.SystemHelper.service

RUN bootc container lint
