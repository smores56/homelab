# Derived Fedora IoT bootc image for smorespi: the estate's Tang server. Built
# by homelab-tooling build-image tang and published by
# .github/workflows/publish.yml, with the repository root as the
# build context: the signature policy, its registry table and the public key
# the host verifies its own updates against live in units/platform/state/, and no host tree
# contains them.
#
# The base is Fedora IoT, not fedora-bootc, and it is arm64 by tag: the Pi boots
# firmware -> U-Boot -> extlinux -> ostree, so there is no shim, no UKI and no
# bootc-managed bootloader. What this image adds is the packages Fedora IoT does
# not ship (tang, Tailscale), the configuration under state/rootfs/, the
# rendered boot-plane units and the rendered signature policy, and nothing else.
# It carries no Python, uv, venv or workspace tooling.
# The Tang keys are never image content: they are the estate's identity, copied
# in once by runbook.md, and a build that finds one fails.

ARG BASE_IMAGE

FROM ${BASE_IMAGE}

ARG BASE_IMAGE
# The tag moves, so the digest the builder resolved from it is passed in and
# labelled below: the label is how a built image still declares its base.
ARG BASE_DIGEST
ARG TAILSCALE_VERSION
ARG TAILSCALE_SHA256_ARM64

LABEL org.opencontainers.image.title="smorespi tang image" \
      org.opencontainers.image.description="Fedora IoT Tang server for the smorespi Raspberry Pi" \
      org.opencontainers.image.source="https://github.com/smores56/homelab" \
      org.opencontainers.image.base.name="${BASE_IMAGE}" \
      org.opencontainers.image.base.digest="${BASE_DIGEST}" \
      org.opencontainers.image.vendor="smores56"

# The image has no Python runtime, uv, venv or workspace tooling: the two
# helpers are shell/static and the boot plane and policy arrive rendered.

# Shared sysext support: trust anchor, signed policy, updater entry point and
# the rendered empty layer config. Tang has no layers and no runtime Python, so
# no sysext units are rendered or enabled on this host.
{{include:sysext-support:support}}

# tang from Fedora. The package installs tangd.socket/tangd@.service and the
# /var/db/tang directory; it deliberately does not generate keys, so the socket
# starts serving an empty directory until runbook.md copies the two JWKs in.
# SELinux is enforcing and dnf labels what it installs; the keys are relabelled
# at copy time by restorecon.
RUN --mount=type=cache,target=/var/cache/dnf,sharing=locked \
    --mount=type=cache,target=/var/cache/libdnf5,sharing=locked \
    set -eux; \
    dnf5 -y --setopt=install_weak_deps=False install tang; \
    install -d -o tang -g tang -m 0750 /var/db/tang; \
    test -z "$(find /var/db/tang -name '*.jwk' -print -quit)"

# The whole rootfs: the socket drop-ins that move Tang to 7654 and allow only
# smortress, the firewalld zones, the sshd policy, the hostname, the program that
# binds tailscale0 to its zone and the daemon's own unit. `COPY <dir>/ /` keeps
# every path the tree names, so the tree is the whole delivery -- and the publish
# filter has to cover all of it.
COPY units/hosts/tang/state/rootfs/ /
# The staged-key checker is a static shell helper shipped in the rootfs; the
# Pi proves the keys without Python or a copied script.
RUN set -eux; \
    chmod 0755 /usr/libexec/expected-thumbprint /usr/libexec/firewall-bind; \
    test -x /usr/libexec/expected-thumbprint
# The boot plane's units, rendered from the shared templates rather than
# authored here: this host runs no sysext plane and no page, and everything else
# is base-image or its own tree's, so the Containerfile hands the renderer the
# tailnet join, the bind unit and the update pair, and units/platform/state/hosts.d/tang.env
# states the identity, the key, the window, its persistence and its jitter. The
# update body is stage-only -- it takes no argument, so `bootc upgrade` stages and
# waits for a person's reboot.
{{include:core-boot:render-units-tang}}
# greenboot's boot verdict: the one runner it executes in check/required.d, plus
# this host's assertion beside it, from units/platform/state/ because a host tree holds no copy of
# what the platform unit authors. The check passes before the keys are copied and
# proves the advert carries the staged thumbprint once they are.
{{include:core-boot:greenboot}}

# The containers signature policy: units/platform/state/containers/policy.json is the half no
# host may vary (reject by default) and units/platform/state/containers/policy.d/tang.json is
# this host's registry trust, which is the homelab repository under the
# repository's single cosign key. Rendering here is what makes the table and the
# key path in the image one statement.
{{include:local-auth:tang}}
{{include:firewall:tang}}
{{include:update-plane:tang}}
{{include:container-policy:tang}}

# Tailscale's release tarball, hash-pinned: Fedora has no package and the vendor
# repository keeps only its newest build. The tarball ships tailscale,
# tailscaled and upstream's unit; this image installs the binaries only and
# ships its own unit under rootfs/, so the flags and the state paths are stated
# in one place. The URL is arm64-only because this image is.
{{include:tailnet:tang}}

# The default answer to "what does the operator run next" is in the runbook; the
# image enables only what a boot needs. The vendor's two automatic updaters are
# masked: this host follows image-update.timer, which stages a new deployment
# and never reboots on its own -- a Tang server must not disappear on a timer
# while smortress is also rebooting.
RUN set -eux; \
    systemctl enable tangd.socket tailscaled.service tailscale-up.service \
      firewall-tailscale.service image-update.timer firewalld.service; \
    systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer; \
    install -d -m 0755 /var/lib/homelab/update

# Fail the build on the invariants the runbook and the k4 checks depend on.
RUN set -eux; \
    test "$(grep -c '^ListenStream=7654$' /etc/systemd/system/tangd.socket.d/10-port.conf)" = 1; \
    grep -qxF 'ListenStream=' /etc/systemd/system/tangd.socket.d/10-port.conf; \
    test -f /etc/firewalld/zones/lan.xml; \
    grep -qF '<port port="7654" protocol="tcp"/>' /etc/firewalld/zones/lan.xml; \
    ! grep -qF '<port port="7654" protocol="tcp"/>' /etc/firewalld/zones/tailscale.xml; \
    test -x /usr/bin/tailscaled; \
    test -x /usr/libexec/expected-thumbprint; \
    test -x /usr/libexec/firewall-bind; \
    test ! -e /usr/libexec/homelab; \
    test ! -e /etc/homelab/tailscale-authkey; \
    test -z "$(find /var/db/tang -name '*.jwk' -print -quit)"; \
    test -e /etc/systemd/system/timers.target.wants/image-update.timer; \
    test -e /usr/lib/systemd/system/image-update.service || { echo "the rendered update unit is missing" >&2; exit 1; }; \
    grep -qxF 'ExecStart=/usr/bin/bootc upgrade' /usr/lib/systemd/system/image-update.service || { echo "the rendered update unit does not stage a deployment" >&2; exit 1; }; \
    ! grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|bootc switch|skopeo)' /usr/lib/systemd/system/image-update.service || { echo "the rendered update unit reboots this box: a Tang server must not vanish on a timer" >&2; exit 1; }; \
    grep -qxF 'LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey' /usr/lib/systemd/system/tailscale-up.service || { echo "the rendered join unit does not read its key from a credential" >&2; exit 1; }; \
    ! grep -qE '^ExecStart(=|Pre=|Post=).*(--advertise-tags|--operator)' /usr/lib/systemd/system/tailscale-up.service || { echo "the rendered join unit advertises a tag or an operator this host does not have" >&2; exit 1; }; \
    test ! -e /usr/lib/systemd/system/deploy-page@.service || { echo "the plane's page unit is in this image: this host ships no page program" >&2; exit 1; }; \
    test ! -e /etc/systemd/system/timers.target.wants/bootc-fetch-apply-updates.timer; \
    test -e /usr/lib/verity.d/homelab-sysext.crt; \
    test -e /usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf; \
    test -x /usr/libexec/sysext-update; \
    test -e /usr/share/homelab/sysext/layers.toml; \
    grep -qxF 'layers = []' /usr/share/homelab/sysext/layers.toml; \
    test ! -e /usr/lib/systemd/system/sysext-update.service; \
    test ! -e /usr/lib/systemd/system/sysext-update.timer; \
    test ! -e /usr/lib/systemd/system/sysext-boot.service; \
    test ! -e /usr/lib/systemd/system/sysext-first-boot.service; \
    grep -q '"type": "reject"' /etc/containers/policy.json; \
    grep -q 'ghcr.io/smores56/homelab' /etc/containers/policy.json

RUN bootc container lint
