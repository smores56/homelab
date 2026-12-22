# Derived uCore bootc image for the public edge. Built by
# homelab-tooling build-image edge and published by
# .github/workflows/publish.yml.
#
# The base doctrine is the uCore `stable` stream tag from
# units/platform/state/pins.env, not a digest-pinned build. The build resolves
# the tag and passes the digest as BASE_DIGEST, which is what the
# org.opencontainers.image.base.digest label below records.
#
# What this image is: only the edge's boot contract. firewalld with the emptied
# public zone, sshd hardened and reachable on the tailnet only, the tailnet
# join, the boot counter, greenboot ordering and the tiny shared boot helpers.
# Caddy, the static site, caddy-apply, the recovery reader and copyparty are
# owned by the Materia gateway component and its signed containers
# (units/materia/state/components/gateway/ and units/recovery/image/), so a
# runtime change is a Materia sync or image pull, not a bootc rebuild. There is
# no edge layer and no baseline DDI. No secret, signing key, age identity, auth
# key or recovery blob may enter this image; the auth key and Caddy's site.env
# are operator-staged at runtime.

ARG BASE_IMAGE
ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest

# The shared Python/uv runtime and the tiny boot-helper venv are built in a
# stage deriving from python-base; no recovery package or full tooling enters it.
{{include:local-auth:edge}}
{{include:tailnet:edge}}
{{include:boot-helper-runtime:edge}}

FROM ${BASE_IMAGE}

ARG BASE_IMAGE
ARG BASE_DIGEST

LABEL org.opencontainers.image.title="smoresnet edge image" \
      org.opencontainers.image.description="Derived uCore bootc image for the public edge" \
      org.opencontainers.image.source="https://github.com/smores56/homelab" \
      org.opencontainers.image.base.name="${BASE_IMAGE}" \
      org.opencontainers.image.base.digest="${BASE_DIGEST}" \
      org.opencontainers.image.vendor="smores56"

# Shared Python/uv runtime layer and the tiny boot-helper venv.
COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python
COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv
ENV PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/usr/libexec/homelab/venv \
    UV_PYTHON_INSTALL_DIR=/usr/libexec/homelab/python \
    UV_PYTHON_PREFERENCE=only-managed \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/libexec/homelab/python/current/bin/python3.14

# Shared sysext support: trust anchor, signed policy, updater and layer config.
{{include:sysext-support:support}}

# The packages this image adds: greenboot supplies the boot verdict and after-
# boot rollback mechanism. firewalld, Tailscale, sshd and Podman come from the
# uCore base; this image installs none of the gateway/recovery packages and
# removes the base's git-core so no host helper depends on host git.
RUN --mount=type=cache,target=/var/cache/dnf,sharing=locked \
    --mount=type=cache,target=/var/cache/libdnf5,sharing=locked \
    set -eux; \
    dnf5 -y --setopt=install_weak_deps=False install greenboot; \
    dnf5 -y remove git-core; \
    for pkg in caddy copyparty git-core; do \
      if rpm -q "$pkg" >/dev/null 2>&1; then \
        echo "$pkg is in the bootc image" >&2; \
        exit 1; \
      fi; \
    done

# The containers signature policy is one contract with one per-host table. The
# edge uses the server's table, rendered at build time from the same source the
# Ignition render and publish job use.
{{include:container-policy:edge}}

# The edge labels the Materia scripts tree bin_t in its image policy store;
# the tmpfiles fragment restores that label at boot before the controller
# installs and systemd executes a script.
{{include:materia-runtime:edge}}

# greenboot ships its GRUB snippet for bootupd to inject; bootupd does not
# regenerate this host's grub.cfg, so keep the snippet at the image path.
RUN set -eux; \
    install -d -m 0755 /usr/share/homelab; \
    install -m 0644 /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg /usr/share/homelab/boot-counter.cfg; \
    rm -f /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg

# The whole rootfs: firewall zones, boot counter snippet, firewall helpers,
# boot-plane units and the sshd drop-in.
COPY units/hosts/edge/state/rootfs/ /
COPY units/hosts/edge/state/systemd/ /usr/lib/systemd/system/
{{include:core-boot:render-units-edge}}

# greenboot's required check and this host's assertions.
{{include:core-boot:greenboot}}

# The shared boot helpers and shell library.
{{include:core-boot:shell-lib}}
{{include:core-boot:boot-counter}}
{{include:update-plane:edge}}

RUN set -eux; \
    chmod 0755 /usr/libexec/firewall-zones /usr/libexec/firewall-bind; \
    chmod 0755 /usr/libexec/firewall-prejoin; \
    chmod 0755 /usr/libexec/deploy-page /usr/libexec/update-restart; \
    chmod 0755 /usr/libexec/boot-counter; \
    chmod 0755 /etc/greenboot/check/required.d/10-health.sh; \
    chmod 0644 /etc/greenboot/assertions.d/10-health.sh; \
    chmod 0644 /usr/share/homelab/firewalld/zones/public.xml /usr/share/homelab/firewalld/zones/tailscale.xml; \
    chmod 0644 /etc/ssh/sshd_config.d/05-edge-hardening.conf; \
    chmod 0644 /usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf; \
    systemctl enable \
      firewalld.service \
      greenboot-healthcheck.service \
      boot-counter.service \
      boot-rw.service \
      boot-counter-arm.service \
      image-update.timer \
      sysext-update.timer \
      sysext-boot.service \
      sysext-first-boot.service \
      gateway-update.service \
      gateway-update.timer \
      podman.socket \
      firewall-zones.service \
      firewall-public.service \
      firewall-prejoin.service \
      firewall-tailscale.service \
      tailscale-up.service \
      tailscaled.service; \
    systemctl mask rpm-ostreed-automatic.timer bootc-fetch-apply-updates.timer

# firewalld parses the shipped zones at build time; the zones are staged only
# for the check and removed so firewall-zones.service installs them each boot.
{{include:firewall:edge}}

# sshd is the only shell route into this box, so validate its policy with a
# throwaway key before the image can ship.
RUN set -eux; \
    mkdir -p /run/sshd; \
    tmp=$(mktemp -d); \
    ssh-keygen -q -t ed25519 -N '' -f "$tmp/hostkey"; \
    sshd -t -o HostKey="$tmp/hostkey"; \
    for addr in 203.0.113.7 127.0.0.1; do \
      test "$(sshd -T -o HostKey="$tmp/hostkey" -C addr="$addr",user=root | awk 'tolower($1) == "passwordauthentication" { print tolower($2) }')" = no || { \
        echo "sshd accepts a password from $addr; the edge is keys only" >&2; exit 1; }; \
      test "$(sshd -T -o HostKey="$tmp/hostkey" -C addr="$addr",user=root | awk 'tolower($1) == "permitrootlogin" { print tolower($2) }')" = prohibit-password || { \
        echo "sshd permits more than a key login for root from $addr" >&2; exit 1; }; \
    done; \
    rm -rf "$tmp"

# Fail the build if the base is not a stream tag or the boot contract is not
# whole. Runtime Caddy/recovery containers are deliberately absent here.
RUN set -eux; \
    case "${BASE_IMAGE}" in \
      *:latest) echo "BASE_IMAGE must be a stream tag, not :latest: ${BASE_IMAGE}" >&2; exit 1 ;; \
      *@sha256:*) echo "BASE_IMAGE must be a stream tag, not a digest: ${BASE_IMAGE}" >&2; exit 1 ;; \
      *:*) ;; \
      *) echo "BASE_IMAGE must be a tagged reference: ${BASE_IMAGE}" >&2; exit 1 ;; \
    esac; \
    test -n "${BASE_DIGEST}" || { echo "BASE_DIGEST is empty: the image would not record the base it was built on" >&2; exit 1; }; \
    test ! -e /usr/bin/caddy || { echo "caddy is in the bootc image: Caddy must run from its Materia container" >&2; exit 1; }; \
    test ! -e /usr/bin/copyparty || { echo "copyparty is in the bootc image: copyparty must run in the recovery container" >&2; exit 1; }; \
    test ! -e /usr/bin/restic || { echo "restic is in the bootc image: restic belongs to the recovery container" >&2; exit 1; }; \
    test ! -e /usr/bin/fusermount || { echo "the fusermount shim is in the bootc image: FUSE belongs to the recovery container" >&2; exit 1; }; \
    test ! -e /usr/libexec/recovery || { echo "the recovery shim is in the bootc image: the reader belongs to the recovery container" >&2; exit 1; }; \
    test ! -e /usr/share/homelab/recovery.secret || { echo "the recovery blob is in the bootc image: it is a Materia content resource" >&2; exit 1; }; \
    test ! -e /etc/caddy || { echo "/etc/caddy exists in the image: the operator stages site.env on the box" >&2; exit 1; }; \
    test ! -e /usr/bin/git || { echo "git is in the bootc image: gateway-update seeds its source via a container" >&2; exit 1; }; \
    test -x /usr/libexec/firewall-zones || { echo "the zones helper is not executable: firewall-zones.service would fail 203/EXEC" >&2; exit 1; }; \
    test -x /usr/libexec/deploy-page || { echo "the failure page program is missing or not executable" >&2; exit 1; }; \
    grep -qF 'DEPLOY_PING_KEY' /usr/libexec/deploy-page || { echo "the shell failure page helper is missing its check key contract" >&2; exit 1; }; \
    test -x /usr/libexec/homelab/venv/bin/python || { echo "the boot-helper venv Python is missing: no host helper could run" >&2; exit 1; }; \
    test -d /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/boot_helper || { echo "the boot helper package is missing from the venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/recovery || { echo "the recovery package reached the bootc venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/cryptography || { echo "cryptography reached the bootc venv" >&2; exit 1; }; \
    test -z "$(find /usr/libexec/homelab/venv -name 'check*.py' -print -quit)" || { echo "a check module reached the runtime venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling || { echo "the full tooling package reached the runtime venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/edge || { echo "the edge package reached the runtime venv" >&2; exit 1; }; \
    /usr/libexec/homelab/venv/bin/python -c 'import json; from pathlib import Path; policy = json.loads(Path("/etc/containers/policy.json").read_text()); docker = policy["transports"]["docker"]; assert policy["default"] == [{"type": "reject"}]; assert docker["ghcr.io/smores56/homelab"][0]["keyPath"] == "/etc/pki/containers/homelab.pub"; assert docker["ghcr.io/stryan/materia"] == [{"type": "insecureAcceptAnything"}]; assert docker["docker.io/library/caddy"] == [{"type": "insecureAcceptAnything"}]; assert "" not in docker' || { echo "the image does not ship the rendered containers signature policy" >&2; exit 1; }; \
    test -s /etc/pki/containers/homelab.pub || { echo "the image does not ship the cosign public key the policy names" >&2; exit 1; }; \
    grep -qF 'use-sigstore-attachments: true' /etc/containers/registries.d/ghcr.io-homelab.yaml || { echo "the image does not ship the sigstore lookaside setting bootc needs" >&2; exit 1; }; \
    test -x /usr/libexec/firewall-bind || { echo "the bind helper is not executable: the firewall units would fail 203/EXEC" >&2; exit 1; }; \
    test -f /usr/share/homelab/firewalld/zones/public.xml || { echo "the public zone is missing" >&2; exit 1; }; \
    ! grep -q '<service' /usr/share/homelab/firewalld/zones/public.xml || { echo "the public zone carries a service list; stock public ships ssh" >&2; exit 1; }; \
    grep -q '<port port="443" protocol="tcp"/>' /usr/share/homelab/firewalld/zones/public.xml; \
    grep -q '<port port="41641" protocol="udp"/>' /usr/share/homelab/firewalld/zones/public.xml; \
    grep -q '<icmp-block name="echo-request"/>' /usr/share/homelab/firewalld/zones/public.xml; \
    grep -q '<interface name="tailscale0"/>' /usr/share/homelab/firewalld/zones/tailscale.xml; \
    ! grep -rlE '^[[:space:]]*PasswordAuthentication[[:space:]]+yes' /etc/ssh/sshd_config.d | grep -qv '90-enable-localhost-passwords.conf' || { echo "a password-auth sshd drop-in shipped: the edge is keys only" >&2; exit 1; }; \
    grep -qF -- '--ssh=false' /usr/lib/systemd/system/tailscale-up.service || { echo "the join unit does not turn Tailscale SSH off" >&2; exit 1; }; \
    grep -qF -- 'LoadCredential=tailscale-authkey' /usr/lib/systemd/system/tailscale-up.service || { echo "the join unit does not read its key from a credential" >&2; exit 1; }; \
    test ! -e /etc/homelab/tailscale-authkey || { echo "an auth key is in the image" >&2; exit 1; }; \
    test ! -e /etc/homelab/webhook-secret.yaml || { echo "a webhook secret is in the image" >&2; exit 1; }; \
    test ! -e /etc/caddy/site.env || { echo "the Caddy environment file is in the image: its upstreams are the operator's" >&2; exit 1; }; \
    test -f /usr/lib/systemd/system/image-update.timer || { echo "the daily image update timer is missing" >&2; exit 1; }; \
    grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' /usr/lib/systemd/system/image-update.service || { echo "the update unit does not upgrade the deployment the host boots" >&2; exit 1; }; \
    grep -qxF 'SuccessExitStatus=SIGTERM' /usr/lib/systemd/system/image-update.service || { echo "the update unit calls its own restart a failure" >&2; exit 1; }; \
    ! grep -qE 'skopeo|bootc switch' /usr/lib/systemd/system/image-update.service || { echo "the digest-resolution pipeline is back" >&2; exit 1; }; \
    bootc upgrade --help 2>/dev/null | grep -q -- '--soft-reboot' || { echo "this base's bootc cannot prepare a soft reboot" >&2; exit 1; }; \
    grep -qxF 'OnCalendar=*-*-* 03:30:00 America/New_York' /usr/lib/systemd/system/image-update.timer || { echo "the edge window is not its own 03:30 local" >&2; exit 1; }; \
    test -e /etc/systemd/system/timers.target.wants/image-update.timer || { echo "the daily image update timer is not enabled" >&2; exit 1; }; \
    test -e /usr/lib/systemd/system/deploy-page@.service || { echo "the OnFailure target is not in the image" >&2; exit 1; }; \
    grep -qxF 'Environment=DEPLOY_PING_KEY=smoresnet-boot' /usr/lib/systemd/system/deploy-page@.service || { echo "the page names no check key" >&2; exit 1; }; \
    grep -qxF 'Environment=DEPLOY_PING_SECRET=/etc/homelab/notifications.yaml' /usr/lib/systemd/system/deploy-page@.service || { echo "the page does not read the file the edge runbook stages" >&2; exit 1; }; \
    test ! -e /usr/lib/systemd/system/deploy-poll.timer || { echo "the poll timer is back" >&2; exit 1; }; \
    test -x /usr/libexec/firewall-prejoin || { echo "the pre-join firewall helper is missing" >&2; exit 1; }; \
    grep -qxF 'ExecStart=/usr/libexec/firewall-prejoin' /usr/lib/systemd/system/firewall-prejoin.service || { echo "the pre-join unit does not run the installed helper" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/firewall-prejoin.service || { echo "the pre-join unit is not enabled" >&2; exit 1; }; \
    test -f /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment is missing" >&2; exit 1; }; \
    test -x /usr/bin/podman || { echo "podman is missing: the Materia controller cannot run" >&2; exit 1; }; \
    test -f /usr/lib/systemd/system/gateway-update.service || { echo "the Materia controller unit is missing" >&2; exit 1; }; \
    test -f /usr/lib/systemd/system/gateway-update.timer || { echo "the Materia timer is missing" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/gateway-update.service || { echo "the Materia controller is not enabled at boot" >&2; exit 1; }; \
    test -e /etc/systemd/system/timers.target.wants/gateway-update.timer || { echo "the Materia timer is not enabled" >&2; exit 1; }; \
    test -L /etc/systemd/system/sockets.target.wants/podman.socket || { echo "podman.socket is not enabled" >&2; exit 1; }; \
    grep -qxF 'After=gateway-update.service' /usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf || { echo "greenboot is not ordered after the Materia controller" >&2; exit 1; }; \
    grep -qxF 'TimeoutStartSec=600' /usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf || { echo "greenboot's healthcheck keeps systemd's 90s default" >&2; exit 1; }; \
    ! grep -qE '^L /etc/systemd/system/multi-user.target.wants/(copyparty|recovery)\.service' /etc/tmpfiles.d/homelab.conf || { echo "the fragment still writes wants symlinks for Materia-owned units" >&2; exit 1; }; \
    grep -qxF 'd /var/lib/materia 0755 root root -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create /var/lib/materia" >&2; exit 1; }; \
    grep -qxF 'd /var/lib/materia/scripts 0755 root root -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create the Materia scripts directory" >&2; exit 1; }; \
    grep -qxF 'Z /var/lib/materia/scripts - - - -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not relabel the Materia scripts directory bin_t" >&2; exit 1; }; \
    test -f /etc/selinux/targeted/policy/policy.35 || { echo "the image store has no compiled policy.35" >&2; exit 1; }; \
    semanage fcontext -l | awk '$1 == "/var/lib/materia/scripts(/.*)?" && $NF ~ /:bin_t:/ { found = 1 } END { exit !found }' || { echo "the image store does not label the Materia scripts directory bin_t" >&2; exit 1; }; \
    test -f /usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf || { echo "the greenboot ordering drop-in is missing" >&2; exit 1; }; \
    test -f /etc/greenboot/check/required.d/10-health.sh || { echo "the edge's greenboot check is missing" >&2; exit 1; }; \
    grep -qxF 'd /var/lib/caddy 0750 1000 1000 -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create Caddy's container data directory" >&2; exit 1; }; \
    grep -qxF 'd /var/lib/copyparty 0700 1000 1000 -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create copyparty's container state directory" >&2; exit 1; }; \
    grep -qxF 'd /var/cache/recovery 0700 1000 1000 -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create the recovery cache directory" >&2; exit 1; }; \
    grep -qxF 'd /var/lib/homelab 0700 root root -' /etc/tmpfiles.d/homelab.conf || { echo "the edge state fragment does not create /var/lib/homelab" >&2; exit 1; }; \
    rpm -q greenboot >/dev/null || { echo "greenboot is not installed" >&2; exit 1; }; \
    test -x /usr/libexec/boot-counter || { echo "the boot counter installer is missing or not executable" >&2; exit 1; }; \
    test ! -e /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg || { echo "greenboot's snippet is still in bootupd's directory" >&2; exit 1; }; \
    test -f /usr/share/homelab/boot-counter.cfg || { echo "the boot counter snippet is missing" >&2; exit 1; }; \
    grep -q 'boot_counter' /usr/share/homelab/boot-counter.cfg || { echo "the shipped boot counter snippet does not read boot_counter" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-counter.service || { echo "the boot counter installer is not enabled" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-rw.service || { echo "/boot is left read-only" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-counter-arm.service || { echo "the counter arm unit is not enabled" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/greenboot-healthcheck.service || { echo "greenboot's healthcheck is not enabled" >&2; exit 1; }; \
    test -x /etc/greenboot/check/required.d/10-health.sh || { echo "the edge's greenboot check is missing or not executable" >&2; exit 1; }; \
    test -r /etc/greenboot/assertions.d/10-health.sh || { echo "the edge's greenboot assertions are missing" >&2; exit 1; }; \
    test -e /etc/systemd/system/timers.target.wants/image-update.timer || { echo "the daily image update timer is not enabled" >&2; exit 1; }; \
    test -L /etc/systemd/system/bootc-fetch-apply-updates.timer || { echo "the vendor bootc update timer is not masked" >&2; exit 1; }; \
    test -L /etc/systemd/system/rpm-ostreed-automatic.timer || { echo "rpm-ostree's own updater is not masked" >&2; exit 1; }
