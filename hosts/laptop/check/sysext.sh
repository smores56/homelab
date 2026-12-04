# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals and the literal greps
#
# sysext: the runtime extension this image carries. The session config lives in
# the extension, so the image needs the pieces that let the plane land at all: a
# trust anchor for the merge, the updater rendered from the platform templates,
# and the signed baseline a boot with no network installs.

if grep -qxF 'COPY lib/containers/sysext-verity.pem /usr/lib/verity.d/homelab-sysext.pem' Containerfile &&
  grep -qxF 'COPY lib/systemd/render-units.py lib/systemd/units/sysext-*.in lib/systemd/units/platform-update*.in /run/build/units/' Containerfile; then
  ok "the image ships the merge's trust anchor and renders the sysext units"
else
  bad "the image ships the merge's trust anchor and renders the sysext units"
fi

# The boot merge runs before the updater and would otherwise use the default
# policy, which accepts an image whose signature could not be validated.
if [[ -f rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf ]] &&
  grep -qxF 'ExecStart=/usr/bin/systemd-sysext refresh --image-policy=root=verity+signed' \
    rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf; then
  ok "the boot merge names the signed-only policy"
else
  bad "the boot merge names the signed-only policy"
fi

# This host's template set, stated by the one COPY line: the sysext units it runs
# and the platform update pair it stages. A full render would add the page and the
# tailnet join, which are not this host's -- and the update it does render takes
# no argument, so a stage never becomes a reboot.
if ! grep -qF 'lib/systemd/units/ /run/build/units/' Containerfile &&
  grep -qF "grep -qxF 'ExecStart=/usr/bin/bootc upgrade' /usr/lib/systemd/system/platform-update.service" Containerfile &&
  grep -qF "grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|bootc switch|skopeo)'" Containerfile; then
  ok "the laptop renders its own template set and its update only stages"
else
  bad "the laptop renders its own template set and its update only stages"
fi

# The baseline is the one artifact a first boot with no network has: CI stages it
# under build/baseline before the image build, and the image installs it only when
# it is there (a local build has no key).
if grep -qxF 'COPY build/baseline/ /run/build/baseline/' Containerfile &&
  grep -qF 'if [ -s /run/build/baseline/laptop.sysext.raw ]' Containerfile &&
  grep -qF 'install -D -m 0644 /run/build/baseline/laptop.sysext.raw /usr/share/sysext-baseline.raw' Containerfile; then
  ok "the image installs the signed baseline it was built with"
else
  bad "the image installs the signed baseline it was built with"
fi

if grep -qF "inputs.image == 'laptop'" "$bootc_workflow" &&
  grep -qF 'lib/sysext/baseline.sh --host "$IMAGE"' "$bootc_workflow" &&
  grep -qF 'SYSEXT_VERITY_KEY: ${{ secrets.SYSEXT_VERITY_KEY }}' "$bootc_workflow"; then
  ok "the shared build signs this host's baseline before the image"
else
  bad "the shared build signs this host's baseline before the image" \
    "publish-bootc.yml must build the DDI for the laptop, so the first boot has a plane before the network"
fi

# The release file the DDI carries must match the host's os-release, or every
# merge is refused; the Fedora release is this host's own pin, and the two are
# one edit apart.
fedora=$(sed -n 's/^FEDORA_VERSION=//p' pins.env)
sysext=$(sed -n 's/^SYSEXT_VERSION_ID=//p' "$repo/lib/hosts.d/laptop.env")
if [[ -n $fedora && $fedora == "$sysext" ]]; then
  ok "the extension's release matches the Fedora release this host boots"
else
  bad "the extension's release matches the Fedora release this host boots" \
    "hosts/laptop/pins.env FEDORA_VERSION=$fedora, lib/hosts.d/laptop.env SYSEXT_VERSION_ID=$sysext"
fi

# An image that shipped a baseline and did not install the updater would merge
# nothing: the boot unit is what reads it.
if grep -qE '^ *sysext-boot\.service( |\\)' Containerfile &&
  grep -qxF 'COPY scripts/sysext-update.sh /usr/libexec/sysext-update' Containerfile; then
  ok "the image ships and enables the updater that applies the plane"
else
  bad "the image ships and enables the updater that applies the plane"
fi
