# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# containerfile: the derived image build, its digest wiring, its build context
# and the switch runbook beside it.

# shellcheck disable=SC2016 # the literal ${BASE_IMAGE} is what must appear
if grep -qx 'FROM ${BASE_IMAGE}' Containerfile; then
  ok "Containerfile builds from the base argument"
else
  bad "Containerfile builds from the base argument"
fi

if [[ $(grep -c '^FROM ' Containerfile) -eq 1 ]]; then
  ok "Containerfile has exactly one FROM"
else
  bad "Containerfile has exactly one FROM"
fi

if ! grep -qE '(^|[^/-])dnf[[:space:]]' Containerfile; then
  ok "Containerfile uses dnf5, not dnf"
else
  bad "Containerfile uses dnf5, not dnf"
fi

if grep -q 'bootc container lint' Containerfile; then
  ok "Containerfile runs bootc container lint"
else
  bad "Containerfile runs bootc container lint"
fi

if ! grep -qE 'curl .*\| *(ba)?sh' Containerfile; then
  ok "Containerfile never pipes curl into a shell"
else
  bad "Containerfile never pipes curl into a shell"
fi

if grep -qx 'ARG BASE_DIGEST' Containerfile; then
  ok "the Containerfile takes the resolved base digest as a build arg"
else
  bad "the Containerfile takes the resolved base digest as a build arg" "without it the build has no digest to record"
fi

# The tag moves, so the labels are the only place a built image still says which
# base it came from; an arg nobody passes would ship an empty digest.
# shellcheck disable=SC2016 # the literal ${BASE_IMAGE} and ${BASE_DIGEST} must appear
if grep -qF 'org.opencontainers.image.base.name="${BASE_IMAGE}"' Containerfile &&
  grep -qF 'org.opencontainers.image.base.digest="${BASE_DIGEST}"' Containerfile; then
  ok "the Containerfile labels its base name and digest"
else
  bad "the Containerfile labels its base name and digest"
fi

# A digest would pin a manifest quay collects within hours; latest would track a
# release nobody chose.
if grep -qF '*@sha256:*)' Containerfile &&
  grep -qF 'quay.io/fedora/fedora-bootc:latest)' Containerfile; then
  ok "the build refuses a base digest and a latest tag"
else
  bad "the build refuses a base digest and a latest tag"
fi

# One program builds every host (infra/scripts/build-image.sh with the host named), so
# the local build and the publish workflow both read this one: it resolves the
# tag and passes the digest along, and a caller that already resolved it hands it
# over in BASE_DIGEST.
build_script=$repo/infra/scripts/build-image.sh
if grep -qF "skopeo inspect --format '{{.Digest}}' \"docker://\$base_image\"" "$build_script" &&
  grep -qF -- '--build-arg "BASE_DIGEST=' "$build_script"; then
  ok "the build program resolves the base digest and passes it"
else
  bad "the build program resolves the base digest and passes it"
fi

if grep -qF "skopeo inspect --format '{{.Digest}}' \"docker://\$base\"" "$bootc_workflow" &&
  grep -qF 'echo "BASE_DIGEST=$digest" >>"$GITHUB_ENV"' "$bootc_workflow" &&
  grep -qF 'laptop) . hosts/laptop/pins.env; base=$BASE_IMAGE ;;' "$bootc_workflow" &&
  grep -qF 'run: infra/scripts/build-image.sh "$IMAGE"' "$bootc_workflow" &&
  grep -qF 'uses: ./.github/workflows/publish-bootc.yml' "$publish_workflow" &&
  grep -qF 'image: laptop' "$publish_workflow"; then
  ok "the laptop's caller triggers the shared definition, which builds through it"
else
  bad "the laptop's caller triggers the shared definition, which builds through it" \
    "the caller or publish-bootc.yml stopped resolving this host's base and building through the one program"
fi

# The build context is the repository root (SDLC #1024): the Containerfile's
# COPY sources are infra/lib/containers and infra/lib/sudoers, which are outside this tree, so
# a host-tree context builds nothing. podman reports the missing src as a file it
# cannot find long before any image is wrong, and the one build program is the
# only place the context is chosen.
if grep -qF 'context=$repo' "$build_script" &&
  grep -qF -- '-f "$context/$containerfile"' "$build_script" &&
  grep -qxF -- '  "$context"' "$build_script"; then
  ok "the build program builds from the repository root"
else
  bad "the build program builds from the repository root" \
    "the build context is not \$repo, and the Containerfile copies infra/lib/, which is not under hosts/laptop"
fi

ignore=$repo/.containerignore
if [[ -f $ignore ]] && grep -qx 'infra/tofu/.terraform' "$ignore"; then
  ok "the repository-root build context ignores infra/tofu/.terraform"
else
  bad "the repository-root build context ignores infra/tofu/.terraform" \
    "$ignore is missing or does not exclude the tofu provider cache"
fi

if [[ -s $host/switch.md ]]; then
  ok "the switch runbook lives beside the laptop image"
else
  bad "the switch runbook lives beside the laptop image"
fi

# The laptop's terminal is the upstream GNU build; the image installs none and
# the extension's pin names that asset. A musl regression or a silent fall back
# to the server's asset fails here instead of in the session.
if ! grep -qF 'install -m 0755 zellij /usr/bin/zellij' Containerfile &&
  grep -qx 'ZELLIJ_ASSET=zellij-x86_64-unknown-linux-gnu' sysext/zellij.env &&
  ! grep -qF 'zellij-x86_64-unknown-linux-musl' sysext/zellij.env; then
  ok "the terminal is the GNU Zellij build, shipped by the extension"
else
  bad "the terminal is the GNU Zellij build, shipped by the extension"
fi

# Flatpak is the user desktop app runtime: the image installs the client and
# declares its system state directory, while mise owns the user apps. Fedora's
# passwordless system-install polkit rule and system helper are removed and
# masked so no system-scope Flatpak action can bypass the escalation stack.
if grep -qE '^ +(.* )?gnome-keyring libsecret flatpak[ ;]' Containerfile &&
  grep -qx 'd /var/lib/flatpak 0755 root root -' \
    rootfs/usr/lib/tmpfiles.d/homelab.conf &&
  grep -q 'test -x /usr/bin/flatpak' Containerfile &&
  grep -q 'rm -f /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules' Containerfile &&
  grep -q 'org.freedesktop.Flatpak.SystemHelper.service' Containerfile &&
  grep -q 'flatpak-system-helper.service' Containerfile &&
  grep -qF "grep -rlq 'org\\.freedesktop\\.Flatpak' /usr/share/polkit-1/rules.d" Containerfile &&
  grep -q 'readlink /etc/systemd/system/flatpak-system-helper.service' Containerfile; then
  ok "the image installs Flatpak, declares its state directory and disables system-scope installs"
else
  bad "the image installs Flatpak, declares its state directory and disables system-scope installs"
fi

# Steam and Discord are the RPM Fusion exception: the release package is the
# repo's trust anchor, and it must leave so the image carries only the apps and
# their rpmdb key. Assert the install, the cleanup and the first-boot checks.
if grep -q 'rpmfusion-nonfree-release' Containerfile &&
  grep -q 'dnf5 -y remove rpmfusion-nonfree-release' Containerfile &&
  grep -q 'install steam steam-devices discord' Containerfile &&
  grep -q 'test -x /usr/bin/steam' Containerfile &&
  grep -q 'test -x /usr/bin/discord' Containerfile; then
  ok "the image installs Steam and Discord from RPM Fusion"
else
  bad "the image installs Steam and Discord from RPM Fusion"
fi
