# Derived uCore bootc image for smortress. Built by homelab-tooling build-image server
# and published by .github/workflows/publish.yml.
#
# The base is the uCore stable-nvidia stream tag, not a digest-pinned build:
# upstream publishes new streams constantly and ghcr garbage-collects superseded
# digests within hours, so a pinned digest rots into "manifest unknown" build
# failures. The build resolves the tag and records the digest it resolved in the
# org.opencontainers.image.base.digest label below, which is how a built image
# still says what it was built on. Everything this file adds is non-secret
# configuration, systemd units, Quadlets, SOPS ciphertext and hash-pinned host
# binaries. No signing key, age identity or LUKS key ever enters the image.

ARG BASE_IMAGE
ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest

# The stage for the one thing Fedora does not package in a usable form: the PAM
# module sudo loads (pam_rssh, design #767 T8). It leaves the stage as a file, so
# the stage is discarded and the image keeps no toolchain from it.
#
# pam_rssh is a Rust cdylib linked against openssl and libpam, so a `.so` copied
# from anywhere else would be an ABI mismatch found at the first sudo prompt
# rather than here. `--locked` makes the committed Cargo.lock the dependency set,
# and `--recurse-submodules` is required: pam_rssh vendors its agent protocol in
# dep/ssh-agent.rs, and the clone fails at compile time without it.
#
# No local SELinux policy ships. On this base sudo runs unconfined: /usr/bin/sudo
# is labelled sudo_exec_t but the process stays unconfined_t, `sudo_t` does not
# resolve as a type, and an unconfined domain already holds every permission the
# forwarded agent socket needs. A module for sudo_t could not even link (verified
# on the host), and a policy for unconfined_t would grant nothing it lacks. The
# tripwire is the AVC drill in units/hosts/server/runbook.md: if a future base confines
# sudo, `denied { connectto }` names the domain to write the rule for.
FROM ${BASE_IMAGE} AS sudo-build

ARG BASE_IMAGE
ARG PAM_RSSH_VERSION
ARG PAM_RSSH_COMMIT

RUN --mount=type=cache,target=/var/cache/dnf,sharing=locked \
    --mount=type=cache,target=/var/cache/libdnf5,sharing=locked \
    set -eux; \
    dnf5 -y --setopt=install_weak_deps=False install \
      cargo rustc gcc make git pkgconf-pkg-config \
      openssl-devel pam-devel;

# The tag is what the build asks for and the commit is what it must land on: a
# release retagged upstream fails here instead of shipping unreviewed code.
# CARGO_HOME is set explicitly: uCore's /root is a symlink to /var/roothome, which
# does not exist in this stage, so cargo cannot create $HOME/.cargo and dies with
# "failed to create directory /root/.cargo: File exists" before it compiles
# anything. A path under /src is writable and disappears with the stage.
RUN set -eux; \
    export CARGO_HOME=/src/cargo; \
    git clone --depth 1 --branch "${PAM_RSSH_VERSION}" --recurse-submodules \
      https://github.com/z4yx/pam_rssh /src/pam_rssh; \
    test "$(git -C /src/pam_rssh rev-parse HEAD^{commit})" = "${PAM_RSSH_COMMIT}" \
      || { echo "pam_rssh ${PAM_RSSH_VERSION} is not commit ${PAM_RSSH_COMMIT}; a retagged release invalidates this pin" >&2; exit 1; }; \
    cargo build --release --locked --manifest-path /src/pam_rssh/Cargo.toml

# Build the pinned Python runtime and the host's workspace dependency closure in
# the shared python-base layer. The machine build context carries no user-domain
# member, so the sync uses the root lockfile frozen and selects this host's
# package; the repository gate keeps the root lockfile current. Bootc host images
# copy both trees into the final stage instead of installing a distribution
# Python or shipping loose source trees.
{{include:tailnet:server}}
{{include:hardware-nvidia:server}}
{{include:boot-helper-runtime:server}}

FROM ${BASE_IMAGE}

ARG BASE_IMAGE
# The digest the tag resolved to at build time, passed by homelab-tooling build-image
# and the publish workflow. The image asserts nothing about its value; it is
# recorded so a built image still names the exact base it was built on.
ARG BASE_DIGEST
ARG SOPS_VERSION
ARG SOPS_SHA256
ARG AGE_VERSION
ARG AGE_SHA256
ARG RESTIC_VERSION
ARG RESTIC_SHA256

# base.name is the tag the build asked for and base.digest is what that tag
# resolved to, both recorded here because nothing in the repository pins them:
# this label is the only durable record of the base a given build ran on.
LABEL org.opencontainers.image.title="smortress server image" \
      org.opencontainers.image.description="Derived uCore bootc image for the smortress core" \
      org.opencontainers.image.source="https://github.com/smores56/homelab" \
      org.opencontainers.image.base.name="${BASE_IMAGE}" \
      org.opencontainers.image.base.digest="${BASE_DIGEST}" \
      org.opencontainers.image.vendor="smores56"

# Shared pinned Python runtime and the workspace unit environment. python3 and
# the homelab CLI programs resolve to these trees; no distro Python is added.
ENV PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python
COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv

# Shared sysext support: trust anchor, signed policy, updater and layer config.
{{include:sysext-support:support}}

# The only distribution package this image adds is greenboot: sudo's touch
# factor is pam_rssh, built in the sudo-build stage above and arriving as a file,
# while the Syncthing GUI proxy, the browser's CJK face, the git mirror verifier
# and the user's terminal run from Materia containers, the derived browser image,
# agent-runtime and mise instead of the bootc image.
RUN --mount=type=cache,target=/var/cache/dnf,sharing=locked \
    --mount=type=cache,target=/var/cache/libdnf5,sharing=locked \
    set -eux; \
    dnf5 -y --setopt=install_weak_deps=False install greenboot;

# greenboot ships its GRUB snippet for bootupd to inject, and bootupd injects
# nothing on this host: grub.cfg was generated once and is never regenerated.
# The snippet is kept as image content under this image's own path and removed
# from bootupd's directory, because a regeneration that did inject it would run
# the counter twice in one boot and spend two of the three attempts.
RUN set -eux; \
    install -d -m 0755 /usr/share/homelab; \
    install -m 0644 /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg /usr/share/homelab/boot-counter.cfg; \
    rm -f /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg

# Runtime helpers and units. The rootfs ships no secret ciphertext: the boot
# bundle is host-staged outside the image and decrypted with the machine age
# identity. The rootfs holds no signature material and no sudoers drop-in any
# more: the policy, the key, registries.d and the gate are the repository's, in
# units/platform/state/, and are installed below with the image path this host
# gives them (SDLC #1024).
COPY units/hosts/server/state/rootfs/ /
# The keys sshd reads come from the shared root, not this host's: the edge's
# first-boot Ignition reads the same files before either image exists, so
# `units/platform/state/ssh` owns them and both consume them. sshd resolves
# AuthorizedKeysFile per login name: smores reads the operator login key and
# root reads only the shared Warpgate Ed25519 client public key.
{{include:local-auth:server}}
# The build-stage artifact: the PAM module the sudo stack loads.
COPY --from=sudo-build /src/pam_rssh/target/release/libpam_rssh.so /usr/lib64/security/libpam_rssh.so
COPY units/hosts/server/state/systemd/ /usr/lib/systemd/system/
# The boot plane is rendered, not copied: one authored body per role lives in
# units/platform/state/systemd/units/ with {{token}} where a host differs, and this host's values
# in units/platform/state/hosts.d/. Only {{token}} and the two block forms are substituted, so the
# rest of the unit text carries through byte for byte.
{{include:core-boot:render-units-server}}
# The image's SELinux store is the single source of truth (SDLC #1374, T2).
# Writing the module, the two port labels and the Materia scripts label here,
# through the store's own tools, records the live transaction that
# `semodule --refresh` and ostree's deployment finalizer compare against: a
# precompiled policy.35 would leave the transaction stale, the finalizer would
# relink it, and every staged deployment would again differ from the booted
# one. `-N` keeps libsemanage from reloading a policy inside the build container
# while still writing the store to disk. A base that drops a tool or relocates
# the store fails the build here instead of leaving the host to regenerate
# policy at every boot.
{{include:materia-runtime:server}}
# /usr/local is a symlink to /var on bootc, so helpers go under /usr/libexec
# and lose the .sh suffix that the units would otherwise have to know about.
# The shared boot helpers are installed from the workspace venv: each shim
# execs the installed package CLI through the image's pinned Python runtime.
{{include:core-boot:shell-lib}}
{{include:core-boot:boot-counter}}
{{include:update-plane:server}}
# The storage table and the pool/dataset, cache-quota and LUKS helpers are
# Python modules in units/tooling. /usr/libexec keeps their historical command
# names as tiny shims so the systemd units and Materia host-jobs scripts keep
# their installed contracts (see units/hosts/server/runbook.md).
{{include:storage-zfs:server}}
# Host service commands live in the tiny boot-contract helper package. The
# systemd unit contract stays the /usr/libexec names; each Python-backed one is
# a tiny documented shim that execs the helper CLI with the image's pinned
# Python runtime.
RUN set -eux; \
    for command in access-lockdown sops-decrypt selinux-policy-converge user-password data-health; do \
      printf '%s\n' '#!/bin/sh' \
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli '"$command"' "$@"' \
        > "/usr/libexec/$command"; \
      chmod 0755 "/usr/libexec/$command"; \
    done
# The dead-man page is a static shell helper; the final image receives it
# static and needs no Python for it.
COPY units/platform/state/modules/boot-helper-runtime/scripts/deploy-page /usr/libexec/deploy-page
# Application Quadlets are Materia component state (units/materia/state/components):
# the controller installs each component's generated Quadlets under
# /etc/containers/systemd, so the image ships none and a Quadlet fix is a
# Materia update rather than a `bootc switch` and a reboot.
{{include:container-policy:server}}

# The sudoers gate is shared and its factor is not: 10-human-gate is the pair
# every host ships, 20-sops-env drops the identity sources at the sudo boundary,
# and 11-agent-socket is the keep pam_rssh needs, which only this image's stack
# has. Neither host carries a copy of the first two.
{{include:local-auth:server-sudoers}}

# greenboot's required check is one program (units/platform/state/greenboot/required.d) with this
# host's assertions beside it (units/platform/state/greenboot/assertions.d/server). greenboot runs
# every executable in required.d, so only the check is executable there: the
# assertion file lives outside the directory it would otherwise be run from.
{{include:core-boot:greenboot}}
# The data units are asserted here, not in the required check: a wanted.d
# failure is logged and does not spend the boot counter (SDLC #1378, T3).
COPY units/platform/state/greenboot/check/wanted.d/10-data.sh \
     /etc/greenboot/check/wanted.d/10-data.sh

# The agent runtime's own programs -- the source facades, the collectors, the
# source watcher, the Syncthing GUI host check and the agent config seeder -- are
# not here. They are built into `agent-runtime` by its Containerfile and pinned
# in the tooling image catalog, so a
# change to them rebuilds that container image instead of this one. Every Quadlet
# that runs them is a Materia component under units/materia/state/components
# (SDLC #1241).
# The GitHub capture's own git and credential helper (SDLC #1198) are
# agent-runtime content (SDLC #1240), with the tool they wrap: the capture runs
# inside that image, and this one ships neither the wheel nor the shims.
# The base ships %sudo ALL=(ALL) NOPASSWD: ALL in /etc/sudoers.d/coreos-sudo-group.
# A NOPASSWD line reaches authsucc without consulting pam_authenticate, so the
# touch, the password fallback and the faillock tally all stop applying: the
# stack is decoration for anyone in that group. The file is deleted below rather
# than edited, because it is base-owned and a sed would change meaning silently
# the next time the base moves. The base's own `%wheel ALL=(ALL) ALL` stays, and
# smores is in wheel, so the gate still governs every escalation. The NOPASSWD
# guard further down runs after this and refuses the build if it comes back.
RUN set -eux; \
    for f in /run/build/libexec/*.sh; do install -m 0755 "$f" "/usr/libexec/$(basename "${f%.sh}")"; done; \
    rm -rf /run/build/libexec; \
    chmod 0755 /usr/libexec/boot-counter \
      /usr/libexec/deploy-page /usr/libexec/data-health; \
    chmod 0644 /etc/pki/containers/homelab.pub /usr/share/homelab/secrets.manifest; \
    chmod 0644 /etc/pam.d/sudo /etc/ssh/authorized_keys.d/smores /etc/ssh/authorized_keys.d/root; \
    chmod 0600 /etc/ssh/sudo_authorized_keys; \
    chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/11-agent-socket /etc/sudoers.d/20-sops-env; \
    visudo -cf /etc/sudoers.d/10-human-gate; \
    visudo -cf /etc/sudoers.d/11-agent-socket; \
    visudo -cf /etc/sudoers.d/20-sops-env; \
    chmod 0755 /etc/greenboot/check/required.d/10-health.sh \
      /etc/greenboot/check/wanted.d/10-data.sh; \
    chmod 0644 /etc/greenboot/assertions.d/10-health.sh; \
    rm -f /etc/sudoers.d/coreos-sudo-group

# The tailnet is the only route in and the keys shipped in this image are the
# only credentials (design #767), so an sshd that refuses to parse or a missing
# per-user key file would take the host off the network with no recovery but a
# console. `sshd -t` parses the shipped /etc/ssh/sshd_config, which includes the
# sshd_config.d drop-in; a container build carries no host keys yet (sshd-keygen
# runs at first boot) and sshd refuses to parse without one, so the check runs
# against a throwaway key that is deleted in the same layer. OpenSSH 10 prints
# CamelCase keywords in `sshd -T`, so exact matches lowercase the output first.
RUN set -eux; \
    mkdir -p /run/sshd; \
    tmp=$(mktemp -d); \
    ssh-keygen -q -t ed25519 -N '' -f "$tmp/hostkey"; \
    if ! sshd -t -o HostKey="$tmp/hostkey"; then \
      echo "the shipped sshd configuration does not parse; this build must not ship" >&2; \
      exit 1; \
    fi; \
    cmp -s /run/warpgate.pub /etc/ssh/authorized_keys.d/root || { echo "the shipped root key differs from the shared Warpgate public key" >&2; exit 1; }; \
    rm -f /run/warpgate.pub; \
    test -s /etc/ssh/authorized_keys.d/smores && test -s /etc/ssh/authorized_keys.d/root || { echo "a shipped ssh key file is missing or empty" >&2; exit 1; }; \
    ! grep -qvE '^(ssh-ed25519|ecdsa-sha2-nistp384) [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/smores || { echo "the smores key file carries a type sshd will not use" >&2; exit 1; }; \
    ! grep -qvE '^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/root || { echo "the root key file must be one OpenSSH Ed25519 public-key line" >&2; exit 1; }; \
    test "$(wc -l < /etc/ssh/authorized_keys.d/root)" -eq 1 || { echo "the root key file must carry exactly one key line" >&2; exit 1; }; \
    ! grep -q 'PRIVATE KEY' /etc/ssh/authorized_keys.d/smores /etc/ssh/authorized_keys.d/root || { echo "a shipped authorized-keys file carries private key material" >&2; exit 1; }; \
    for keyfile in smores root; do keytype=$(awk '{print $1}' "/etc/ssh/authorized_keys.d/$keyfile"); sshd -T -o HostKey="$tmp/hostkey" | awk -v t="$keytype" 'tolower($1) == "pubkeyacceptedalgorithms" { n = split(tolower($2), a, ","); for (i = 1; i <= n; i++) if (a[i] == t) found = 1 } END { exit !found }' || { echo "sshd does not accept the shipped $keyfile login key type; this build would lock the host out" >&2; exit 1; }; done; \
    sshd -T -o HostKey="$tmp/hostkey" -C user=root,host=localhost,addr=127.0.0.1 | awk '{ print tolower($0) }' | grep -qxE 'permitrootlogin (prohibit-password|without-password)' || { echo "effective sshd policy does not allow root by key only" >&2; exit 1; }; \
    allowusers=$(sshd -T -o HostKey="$tmp/hostkey" -C user=root,host=localhost,addr=127.0.0.1 | awk 'tolower($1) == "allowusers" { print tolower($2) }' | sort | paste -sd, -); \
    test "$allowusers" = "root,smores" || { echo "effective sshd policy does not allow exactly smores and root" >&2; exit 1; }; \
    sshd -T -o HostKey="$tmp/hostkey" -C user=root,host=localhost,addr=127.0.0.1 | awk '{ print tolower($0) }' | grep -qx 'authorizedkeysfile /etc/ssh/authorized_keys.d/%u' || { echo "effective sshd policy does not read the per-user authorized key file" >&2; exit 1; }; \
    rm -rf "$tmp"

# Host binaries: release artifacts with a pinned SHA-256, not distribution
# packages, so the version that boots matches the version reviewed here.
RUN set -eux; \
    curl -fsSLo /tmp/sops \
      "https://github.com/getsops/sops/releases/download/v${SOPS_VERSION}/sops-v${SOPS_VERSION}.linux.amd64"; \
    echo "${SOPS_SHA256}  /tmp/sops" | sha256sum -c -; \
    install -m 0755 /tmp/sops /usr/bin/sops; \
    curl -fsSLo /tmp/age.tar.gz \
      "https://github.com/FiloSottile/age/releases/download/v${AGE_VERSION}/age-v${AGE_VERSION}-linux-amd64.tar.gz"; \
    echo "${AGE_SHA256}  /tmp/age.tar.gz" | sha256sum -c -; \
    tar -xzf /tmp/age.tar.gz -C /tmp; \
    install -m 0755 /tmp/age/age /tmp/age/age-keygen /usr/bin/; \
    # The binary stays in the image for the recovery reader and cold operator
    # checks: units/recovery/src/homelab/recovery/core.py mounts and lists repositories
    # with a host restic, and the recovery path must work before any application
    # is running. The backup profiles run resticprofile's container image, never
    # this binary.
    curl -fsSLo /tmp/restic.bz2 \
      "https://github.com/restic/restic/releases/download/v${RESTIC_VERSION}/restic_${RESTIC_VERSION}_linux_amd64.bz2"; \
    echo "${RESTIC_SHA256}  /tmp/restic.bz2" | sha256sum -c -; \
    bzip2 -dc /tmp/restic.bz2 > /usr/bin/restic; \
    chmod 0755 /usr/bin/restic; \
    rm -rf /tmp/sops /tmp/age /tmp/age.tar.gz /tmp/restic.bz2

# bootc images enable units with systemctl at build time. rpm-ostree and zincati
# automatic updates are masked: a deployment change lands in a maintenance
# window through bootc. Podman's own auto-update timer is *not* masked, but it
# is not enabled either -- `state-snapshot.timer` runs `podman auto-update` after
# the pre-update snapshot, so it is the only schedule an application image moves
# on (SDLC #1282).
#
# greenboot 0.16 (the Rust rewrite, first shipped in Fedora 45's uCore stream)
# renamed greenboot-grub2-set-counter.service to
# greenboot-set-rollback-trigger.service, and the new unit records the staged
# deployment id instead of arming boot_counter. Nothing in greenboot leaves a
# counter at rest any more, so boot-counter-arm.service does: it runs
# after a green healthcheck has cleared the counter and re-arms
# boot_success=1 boot_counter=3, keeping a boot that never reaches userspace from
# having nothing to spend.
RUN set -eux; \
    systemctl enable \
      greenboot-healthcheck.service \
      greenboot-set-rollback-trigger.service \
      boot-counter.service \
      boot-rw.service \
      boot-counter-arm.service \
      zfs.target \
      zfs-import-scan.service \
      zfs-mount.service \
      zfs-zed.service \
      data-init.service \
      zpool.service \
      data-health.timer \
      cryptsetup-hdd.service \
      access-bootstrap.service \
      crypttab-fix.service \
      firewalld.service \
      tailscale-up.service \
      tailscale-ssh-off.service \
      sops-decrypt.service \
      user-password.service \
      tailscaled.service \
      zfs-ready@raw-files.service \
      zfs-ready@raw-photos.service \
      zfs-ready@raw-books.service \
      zfs-ready@raw-music.service \
      zfs-ready@raw-wallpapers.service \
      zfs-ready@raw-email.service \
      zfs-ready@raw-calendar.service \
      zfs-ready@state.service \
      zfs-ready@raw-github.service \
      zfs-ready@cache.service \
      cache-quota.service \
      nvidia-cdi.service \
      selinux-nvidia-map.service \
      image-update.timer \
      sysext-update.timer \
      sysext-boot.service \
      sysext-first-boot.service \
      materia-update.timer \
      podman.socket \
      var-lib-restic-ssd.mount \
      var-lib-restic-hdd.mount; \
    systemctl enable 'zfs-scrub-weekly@tank.timer'; \
    systemctl mask \
      rpm-ostreed-automatic.timer \
      zincati.service \
      bootc-fetch-apply-updates.timer

# The terminal is a mise-declared dev.mise user unit: it stays in the owner's
# manager because SELinux refuses a system service an exec into a home file and
# every pane is the owner's shell. Its binary is installed by mise under the
# owner's shims, not in this image; `mise bootstrap` writes, enables and restarts
# the user units and their drop-in hardening. Linger (tmpfiles) starts the
# manager with no login.
#
# The agent-socket publisher is still the image's and rides the global enable; it
# needs no pin: it reads the running user's own ~/.ssh/agent and writes into that
# user's runtime dir, so a manager that has nothing forwarded publishes nothing.
RUN set -eux; \
    systemctl --global enable ssh-agent-sock.path; \
    test -e /etc/systemd/user/default.target.wants/ssh-agent-sock.path

# Only tailscale0 carries SSH and application traffic; everything else lands
# in the drop zone. The zone file binds tailscale0 and lists the permitted
# services; ports are added there, never published on 0.0.0.0/::.
{{include:firewall:server}}

# Fail the build if the base is not a stream tag, the policy no longer rejects by
# default, or the escalation tooling the runbooks depend on is absent. The base
# must stay a tag: a digest-pinned base rots when upstream garbage-collects it,
# and `:latest` is not a stream the uCore project maintains. The PAM modules are
# the `required` rows of the sudo stack: a base that dropped one would fail closed
# and leave every non-root account unable to escalate at all. A NOPASSWD grant
# would bypass pam_authenticate entirely and void the whole stack.
RUN set -eux; \
    case "${BASE_IMAGE}" in \
      *:latest) echo "BASE_IMAGE must be a stream tag, not :latest: ${BASE_IMAGE}" >&2; exit 1 ;; \
      *@sha256:*) echo "BASE_IMAGE must be a stream tag, not a digest: ${BASE_IMAGE}" >&2; exit 1 ;; \
      *:*) ;; \
      *) echo "BASE_IMAGE must be a tagged reference: ${BASE_IMAGE}" >&2; exit 1 ;; \
    esac; \
    test -n "${BASE_DIGEST}" || { echo "BASE_DIGEST is empty: the image would not record the base it was built on" >&2; exit 1; }; \
    test -x /usr/libexec/homelab/venv/bin/python || { echo "the image has no workspace venv Python" >&2; exit 1; }; \
    test -d /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/boot_helper || { echo "the boot helper package is missing from the venv" >&2; exit 1; }; \
    test -z "$(find /usr/libexec/homelab/venv -name 'check*.py' -print -quit)" || { echo "a check module reached the runtime venv" >&2; exit 1; }; \
    test ! -e /usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling || { echo "the full tooling package reached the runtime venv" >&2; exit 1; }; \
    jq -e '.default[0].type == "reject"' /etc/containers/policy.json >/dev/null; \
    jq -e '.transports.docker["ghcr.io/smores56/homelab"][0].keyPath == "/etc/pki/containers/homelab.pub"' /etc/containers/policy.json >/dev/null; \
    jq -e '.transports.docker["ghcr.io/smores56/homelab-platform"][0].keyPath == "/etc/pki/containers/homelab.pub"' /etc/containers/policy.json >/dev/null; \
    test -e /etc/systemd/system/timers.target.wants/image-update.timer || { echo "the image update timer is not enabled: nothing would land a merge" >&2; exit 1; }; \
    test -e /etc/systemd/system/timers.target.wants/materia-update.timer || { echo "the Materia update timer is not enabled: a config merge would sit until the next manual run" >&2; exit 1; }; \
    test -e /usr/lib/systemd/system/deploy-page@.service || { echo "the OnFailure target is not rendered: a failed switch would page nobody" >&2; exit 1; }; \
    test -x /usr/libexec/deploy-page || { echo "the failure page program is missing or not executable" >&2; exit 1; }; \
    test -x /usr/libexec/data-health || { echo "the data health probe is missing or not executable" >&2; exit 1; }; \
    test -x /usr/libexec/homelab/venv/bin/python || { echo "the workspace venv Python is missing: the host helpers could not run their CLI" >&2; exit 1; }; \
    grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto' /usr/lib/systemd/system/image-update.service || { echo "the update unit does not take the restart the host was given" >&2; exit 1; }; \
    grep -qxF 'SuccessExitStatus=SIGTERM' /usr/lib/systemd/system/image-update.service || { echo "the update unit calls its own restart a failure: the queued reboot would drop the OnFailure page" >&2; exit 1; }; \
    bootc upgrade --help 2>/dev/null | grep -q -- '--soft-reboot' || { echo "this base's bootc cannot prepare a soft reboot: the update unit would fail every window" >&2; exit 1; }; \
    grep -qxF 'Environment=DEPLOY_PING_KEY=smortress-deploy' /usr/lib/systemd/system/deploy-page@.service || { echo "the page names no check key: the document would be read as a single url" >&2; exit 1; }; \
    grep -qxF 'Environment=DEPLOY_PING_SECRET=/run/homelab/secrets/notifications.yaml' /usr/lib/systemd/system/deploy-page@.service || { echo "the page does not read the decrypted url" >&2; exit 1; }; \
    test -L /etc/systemd/system/bootc-fetch-apply-updates.timer || { echo "the vendor update timer is not masked: the host would upgrade outside its window" >&2; exit 1; }; \
    rpm -q greenboot >/dev/null || { echo "greenboot is not installed: this host would have no boot counter and no after-boot rollback" >&2; exit 1; }; \
    test -x /usr/libexec/boot-counter || { echo "the boot counter installer is missing or not executable: the counter would never reach the grub.cfg that reads it" >&2; exit 1; }; \
    grep -qxF 'Environment=BOOT_COUNTER_SNIPPET=/usr/share/homelab/boot-counter.cfg' /usr/lib/systemd/system/boot-counter.service || { echo "the counter unit does not name this image's snippet path: the shared installer would look for the edge's and fail, leaving the host with no counter" >&2; exit 1; }; \
    test -f /usr/share/homelab/boot-counter.cfg || { echo "the boot counter snippet is missing: the installer has nothing to put where grub.cfg reads it" >&2; exit 1; }; \
    test ! -e /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg || { echo "greenboot's snippet is still in bootupd's directory: a regeneration would install the counter twice" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-counter.service || { echo "the boot counter installer is not enabled: nothing would put the counter where grub.cfg reads it" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-rw.service || { echo "/boot is left read-only: greenboot cannot write grubenv and the counter never arms" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/boot-counter-arm.service || { echo "the counter arm unit is not enabled: a boot that never reaches userspace would have no counter to spend" >&2; exit 1; }; \
    test -e /etc/systemd/system/multi-user.target.wants/greenboot-healthcheck.service || { echo "greenboot's healthcheck is not enabled: a deployment that boots but is broken would never be rolled back" >&2; exit 1; }; \

    test -e /etc/systemd/system/ostree-finalize-staged.service.requires/greenboot-set-rollback-trigger.service || { echo "greenboot's rollback trigger is not enabled: nothing records the staged deployment when it is finalized, so a deployment the bootloader dropped would not be made permanent" >&2; exit 1; }; \
    test -x /etc/greenboot/check/required.d/10-health.sh || { echo "this host's greenboot check is missing or not executable: greenboot would mark every boot good" >&2; exit 1; }; \
    test -r /etc/greenboot/assertions.d/10-health.sh || { echo "this host's greenboot assertions are missing: the shared check would refuse to run and every boot would read as a failed deployment" >&2; exit 1; }; \
    grep -qxF 'TimeoutStartSec=600' /usr/lib/systemd/system/greenboot-healthcheck.service.d/10-timeout.conf || { echo "greenboot's healthcheck keeps systemd's 90s default: this host's units wait on the pool and the check would be killed mid-wait" >&2; exit 1; }; \
    test -s /etc/ssh/authorized_keys.d/smores || { echo "the shipped ssh key file is missing or empty: it is the only key sshd reads (design #767)" >&2; exit 1; }; \
    ! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/smores || { echo "the shipped key file carries a FIDO handle; the image ships a plain login key (design #767)" >&2; exit 1; }; \
    ! grep -qvE '^(ssh-ed25519|ecdsa-sha2-nistp384) [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/smores || { echo "the shipped key file carries a type sshd will not use; the image ships only the login key types (design #767)" >&2; exit 1; }; \
    test -s /etc/ssh/authorized_keys.d/root || { echo "the shipped root key file is missing or empty: it is the only key root sshd reads (design #767)" >&2; exit 1; }; \
    ! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/root || { echo "the shipped root key file carries a FIDO handle; the image ships a plain login key" >&2; exit 1; }; \
    ! grep -qvE '^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/root || { echo "the shipped root key file carries a type sshd will not use; the image ships only the login key types" >&2; exit 1; }; \
    test "$(wc -l < /etc/ssh/authorized_keys.d/root)" -eq 1 || { echo "the shipped root key file must carry exactly one key line" >&2; exit 1; }; \
    test -f /usr/lib64/security/libpam_rssh.so || { echo "libpam_rssh.so is missing: it is sudo's touch factor (design #767)" >&2; exit 1; }; \
    test -f /usr/lib64/security/pam_faillock.so || { echo "pam_faillock.so is missing: it counts the sudo gate's failures (design #767)" >&2; exit 1; }; \
    test -f /usr/lib64/security/pam_unix.so || { echo "pam_unix.so is missing: it is the sudo gate's password fallback (design #767)" >&2; exit 1; }; \
    test -e /etc/ssh/sudo_authorized_keys || { echo "the sudo key file is missing: libpam_rssh.so reads it on every prompt (design #767)" >&2; exit 1; }; \
    ! test -f /usr/lib64/security/pam_oath.so || { echo "pam_oath.so is still in the image: sudo's TOTP is retired (design #767)" >&2; exit 1; }; \
    ! grep -rhvE '^[[:space:]]*#' /etc/sudoers /etc/sudoers.d | grep -q 'NOPASSWD' || { echo "a sudoers line grants NOPASSWD: it would bypass pam_authenticate and void the whole stack (design #767)" >&2; exit 1; }; \
    test -x /usr/bin/semanage || { echo "semanage is missing from the base: the Materia scripts directory label could not be baked" >&2; exit 1; }
