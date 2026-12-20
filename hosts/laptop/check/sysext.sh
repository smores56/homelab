# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals and the literal greps
#
# sysext: the runtime extension this image carries. The compositor, its portal,
# the session config and the pinned 1Password app payload live in the extension,
# so the image needs the pieces that let the plane land and stay: a trust anchor
# for the merge, the updater rendered from the shared templates, and the boot
# fetch that installs the extension before greetd when the merged tree does not
# carry the compositor.

if grep -qxF 'COPY units/platform/state/containers/sysext-verity.pem /usr/lib/verity.d/homelab-sysext.crt' Containerfile &&
  grep -qxF 'COPY units/platform/src/homelab/platform/render_units.py units/platform/state/systemd/units/sysext-*.in units/platform/state/systemd/units/image-update*.in /run/build/units/' Containerfile; then
  ok "the image ships the merge's trust anchor and renders the sysext units"
else
  bad "the image ships the merge's trust anchor and renders the sysext units"
fi

# The boot merge runs before the updater and would otherwise use the default
# policy, which accepts an image whose signature could not be validated.
if [[ -f rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf ]] &&
  grep -qxF 'ExecStart=/usr/bin/systemd-sysext refresh --image-policy=root=signed' \
    rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf; then
  ok "the boot merge names the signed-only policy"
else
  bad "the boot merge names the signed-only policy"
fi

# This host's template set, stated by the one COPY line: the sysext units it runs
# and the image update pair it stages. A full render would add the page and the
# tailnet join, which are not this host's -- and the update it does render takes
# no argument, so a stage never becomes a reboot.
if ! grep -qF 'units/platform/state/systemd/units/ /run/build/units/' Containerfile &&
  grep -qF "grep -qxF 'ExecStart=/usr/bin/bootc upgrade' /usr/lib/systemd/system/image-update.service" Containerfile &&
  grep -qF "grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|bootc switch|skopeo)'" Containerfile; then
  ok "the laptop renders its own template set and its update only stages"
else
  bad "the laptop renders its own template set and its update only stages"
fi

# The acquisition (SDLC #1265): the compositor rides the extension, so the boot
# whose merged tree lacks it fetches before greetd. The condition is the
# capability from the host facts, the fetch is bounded, and the login is ordered
# behind it -- a boot that cannot fetch falls through to start-session's shell.
if grep -qxF 'SYSEXT_REQUIRED=/usr/bin/start-umbriel' "$repo/units/platform/state/hosts.d/laptop.env" &&
  grep -qxF 'ConditionPathExists=!{{SYSEXT_REQUIRED}}' \
    "$repo/units/platform/state/systemd/units/sysext-first-boot.service.in" &&
  grep -qxF 'Before=greetd.service' \
    "$repo/units/platform/state/systemd/units/sysext-first-boot.service.in" &&
  grep -qF 'timeout --kill-after=30 300 /usr/libexec/sysext-update' \
    "$repo/units/platform/state/systemd/units/sysext-first-boot.service.in"; then
  ok "the boot fetch is gated on the compositor and ordered before greetd"
else
  bad "the boot fetch is gated on the compositor and ordered before greetd"
fi

# No host image ships a baseline DDI: the edge moved to Materia's network-first
# first sync, and CI builds no baseline for any bootc image. The laptop's boot
# fetch is what a boot without the compositor already does, and a signed copy in
# the image would be a second DDI build on every image rebuild.
if ! grep -qF 'build/baseline' Containerfile &&
  ! grep -qF 'build/baseline' "$bootc_workflow" &&
  ! grep -qF 'baseline.sh' "$bootc_workflow" &&
  ! grep -qF "inputs.image == 'edge'" "$bootc_workflow"; then
  ok "no image ships a baseline and CI signs none"
else
  bad "no image ships a baseline and CI signs none"
fi

# An image that did not install the updater could not merge the extension the
# boot fetch installs: the boot unit is what reads it.
if grep -qE '^ *sysext-boot\.service( |\\)' Containerfile &&
  grep -qxF 'COPY hosts/laptop/scripts/sysext-update.sh /usr/libexec/sysext-update' Containerfile &&
  grep -qxF 'COPY units/tooling/src/ /usr/lib/homelab/tooling-src/' Containerfile; then
  ok "the image ships and enables the updater that merges the plane"
else
  bad "the image ships and enables the updater that merges the plane"
fi

# sysext-update mounts a fetched DDI with systemd-dissect to read its release
# before installing it; systemd-container is not in this image's dependency
# closure, so the package has to be named.
if grep -qE '^[[:space:]]+.*[[:space:]]systemd-container([[:space:]]|\\)' Containerfile; then
  ok "the image carries systemd-dissect for the updater"
else
  bad "the image carries systemd-dissect for the updater"
fi

# The 1Password app is a pinned RPM payload in the extension, not image content:
# the host's sysext tree pins the vendor RPM, the shared publish stages it
# through the onepassword-payload recipe, and the ldd gate resolves the /opt
# executable against the host image's rootfs.
if [[ -s sysext/1password.env ]] &&
  grep -qF "hashFiles(format('hosts/{0}/sysext/1password.env', inputs.host))" "$repo/.github/workflows/publish-sysext.yml" &&
  grep -qF 'infra/lib/sysext/onepassword-payload.sh' "$repo/.github/workflows/publish-sysext.yml" &&
  grep -qF 'roots+=("$payload/opt")' "$repo/.github/workflows/publish-sysext.yml"; then
  ok "the extension carries the pinned 1Password RPM payload under /opt"
else
  bad "the extension carries the pinned 1Password RPM payload under /opt"
fi
