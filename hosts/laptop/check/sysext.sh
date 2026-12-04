# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals and the literal greps
#
# sysext: the runtime extension this image carries. The compositor, its portal and
# the session config live in the extension, so the image needs the pieces that let
# the plane land and stay: a trust anchor for the merge, the updater rendered from
# the platform templates, and the boot fetch that installs the extension before
# greetd when the merged tree does not carry the compositor.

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

# The acquisition (SDLC #1265): the compositor rides the extension, so the boot
# whose merged tree lacks it fetches before greetd. The condition is the
# capability from the host facts, the fetch is bounded, and the login is ordered
# behind it -- a boot that cannot fetch falls through to start-session's shell.
if grep -qxF 'SYSEXT_REQUIRED=/usr/bin/start-umbriel' "$repo/lib/hosts.d/laptop.env" &&
  grep -qxF 'ConditionPathExists=!{{SYSEXT_REQUIRED}}' \
    "$repo/lib/systemd/units/sysext-first-boot.service.in" &&
  grep -qxF 'Before=greetd.service' \
    "$repo/lib/systemd/units/sysext-first-boot.service.in" &&
  grep -qF 'timeout --kill-after=30 300 /usr/libexec/sysext-update' \
    "$repo/lib/systemd/units/sysext-first-boot.service.in"; then
  ok "the boot fetch is gated on the compositor and ordered before greetd"
else
  bad "the boot fetch is gated on the compositor and ordered before greetd"
fi

# The image ships no baseline: the extension is the compositor, the boot fetch is
# what a boot without it already does, and a signed copy in the image would be a
# second DDI build on every image rebuild. The edge keeps its own, because its
# units have no session to wait behind a fetch.
if ! grep -qF 'build/baseline' Containerfile &&
  grep -qF "if: inputs.image == 'edge'" "$bootc_workflow" &&
  ! grep -qF "inputs.image == 'laptop' || inputs.image == 'edge'" "$bootc_workflow"; then
  ok "the image ships no baseline and CI signs none for it"
else
  bad "the image ships no baseline and CI signs none for it" \
    "publish-bootc.yml must build the baseline for the edge alone, and the Containerfile must not COPY one"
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

# An image that did not install the updater could not merge the extension the
# boot fetch installs: the boot unit is what reads it.
if grep -qE '^ *sysext-boot\.service( |\\)' Containerfile &&
  grep -qxF 'COPY scripts/sysext-update.sh /usr/libexec/sysext-update' Containerfile; then
  ok "the image ships and enables the updater that applies the plane"
else
  bad "the image ships and enables the updater that applies the plane"
fi
