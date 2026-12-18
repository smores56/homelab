# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# onepassword: the native Waterfox image package, the 1Password app payload the
# runtime extension carries from its pinned vendor RPM with the RPM %post modes
# reproduced, the system-authentication unlock the YubiKey rides on, and the one
# native browser its extension can talk to.

pins=$host/pins.env
op=$host/sysext/1password.env
if [[ -s $op ]] &&
  ! grep -q '^ONEPASSWORD_' "$pins" &&
  ! grep -q 'ONEPASSWORD_' "$repo/infra/scripts/build-image.sh" &&
  grep -qE '^ONEPASSWORD_VERSION=[0-9]+\.[0-9]+\.[0-9]+$' "$op" &&
  grep -qE '^ONEPASSWORD_RPM_URL=https://downloads\.1password\.com/linux/rpm/stable/x86_64/1password-[0-9]+\.[0-9]+\.[0-9]+\.x86_64\.rpm$' "$op" &&
  grep -qE '^ONEPASSWORD_SHA256_AMD64=[0-9a-f]{64}$' "$op" &&
  grep -qE '^ONEPASSWORD_KEY_URL=https://downloads\.1password\.com/linux/keys/1password\.asc$' "$op"; then
  ok "the 1Password RPM is pinned in the sysext env, not the image's pins"
else
  bad "the 1Password RPM is pinned in the sysext env, not the image's pins" \
    "the app is not an image package: its version, URL, sha256 and key URL belong in hosts/laptop/sysext/1password.env"
fi

if grep -qE '^WATERFOX_VERSION=[0-9]+\.[0-9]+\.[0-9]+$' "$pins" &&
  grep -qE '^WATERFOX_SHA256_AMD64=[0-9a-f]{64}$' "$pins"; then
  ok "the Waterfox tarball is version- and hash-pinned"
else
  bad "the Waterfox tarball is version- and hash-pinned"
fi

# The app is a sysext payload now: the image must not download or install the
# vendor RPM, and the build proves the app tree and its symlinks are absent from
# the image while its auth contract below is present.
if ! grep -vE '^[[:space:]]*#' Containerfile |
  grep -qE '1password-.*\.x86_64\.rpm|ONEPASSWORD_|dnf5 .*install .*1password'; then
  ok "the image installs no 1Password vendor RPM"
else
  bad "the image installs no 1Password vendor RPM"
fi

if grep -qF 'test ! -e /opt/1Password' Containerfile &&
  grep -qF 'test ! -e /usr/bin/1password' Containerfile &&
  grep -qF 'test ! -L /usr/bin/1password' Containerfile &&
  grep -qF 'test ! -e /usr/bin/1password-mcp' Containerfile &&
  grep -qF 'test ! -L /usr/bin/1password-mcp' Containerfile &&
  grep -qF 'test ! -e /etc/yum.repos.d/1password.repo' Containerfile; then
  ok "the build proves the 1Password app and its auto-update repo are not in the image"
else
  bad "the build proves the 1Password app and its auto-update repo are not in the image"
fi

recipe=$repo/infra/lib/sysext/onepassword-payload.sh
if [[ -x $recipe ]] &&
  grep -qF 'rpm-payload.sh' "$recipe" &&
  grep -qF 'chmod 4755 "$app/chrome-sandbox"' "$recipe" &&
  grep -qF 'chgrp onepassword "$app/1Password-BrowserSupport"' "$recipe" &&
  grep -qF 'chmod g+s "$app/1Password-BrowserSupport"' "$recipe" &&
  grep -qF 'chgrp onepassword-mcp "$app/1password-mcp"' "$recipe" &&
  grep -qF 'chmod g+s "$app/1password-mcp"' "$recipe" &&
  grep -qF 'ln -sfn /opt/1Password/1password "$extract/usr/bin/1password"' "$recipe" &&
  grep -qF 'ln -sfn /opt/1Password/1password-mcp "$extract/usr/bin/1password-mcp"' "$recipe" &&
  grep -qF 'ln -sfn /opt/1Password/1password-mcp "$app/onepassword-mcp"' "$recipe"; then
  ok "the sysext recipe reproduces the RPM post-install symlinks, sandbox and helper groups"
else
  bad "the sysext recipe reproduces the RPM post-install symlinks, sandbox and helper groups"
fi

if "$recipe" --config "$op" --check >/dev/null 2>&1; then
  ok "the sysext payload recipe accepts the pinned 1Password config"
else
  bad "the sysext payload recipe accepts the pinned 1Password config"
fi

workflow=$repo/.github/workflows/publish-sysext.yml
if grep -qF 'groupadd --gid 1500 onepassword' "$workflow" &&
  grep -qF 'groupadd --gid 1501 onepassword-mcp' "$workflow" &&
  grep -qF 'test "$(stat -c %a "$payload/opt/1Password/chrome-sandbox")" = 4755' "$workflow" &&
  grep -qF 'test "$(stat -c %G "$payload/opt/1Password/1Password-BrowserSupport")" = onepassword' "$workflow" &&
  grep -qF 'test "$(stat -c %G "$payload/opt/1Password/1password-mcp")" = onepassword-mcp' "$workflow" &&
  grep -qF 'test "$(readlink "$payload/usr/bin/1password")" = /opt/1Password/1password' "$workflow" &&
  grep -qF 'test "$(readlink "$payload/usr/bin/1password-mcp")" = /opt/1Password/1password-mcp' "$workflow"; then
  ok "the sysext publish proves the payload's groups, modes and symlinks"
else
  bad "the sysext publish proves the payload's groups, modes and symlinks"
fi

sysusers=$host/rootfs/usr/lib/sysusers.d/onepassword.conf
if grep -qx 'g onepassword 1500' "$sysusers" &&
  grep -qx 'g onepassword-mcp 1501' "$sysusers" &&
  grep -qF 'getent group onepassword >/dev/null || groupadd --gid 1500 onepassword' Containerfile &&
  grep -qF 'getent group onepassword-mcp >/dev/null || groupadd --gid 1501 onepassword-mcp' Containerfile; then
  ok "the image declares the 1Password groups at fixed GIDs above 1000"
else
  bad "the image declares the 1Password groups at fixed GIDs above 1000" \
    "a system-range GID (<1000) makes the app reject the browser helper with PipeAuthError(NoCreds); 1500/1501 clear smores' GID 1000"
fi

if grep -qF 'Waterfox ${WATERFOX_VERSION}' Containerfile &&
  grep -qF 'cdn.waterfox.com/waterfox/releases/${WATERFOX_VERSION}/Linux_${wf_arch}/waterfox-${WATERFOX_VERSION}.tar.bz2' Containerfile &&
  grep -qF 'ln -sfn /opt/waterfox/waterfox /usr/bin/waterfox' Containerfile &&
  grep -qF '! ldd /opt/waterfox/waterfox-bin | grep -q '\''not found'\''' Containerfile; then
  ok "the image installs the hash-verified Waterfox and proves it runs"
else
  bad "the image installs the hash-verified Waterfox and proves it runs"
fi

# 1Password's unlock action delegates to polkit, not to a 1Password-specific
# credential, so the PAM service polkit reads is the whole YubiKey path.
pam=$host/rootfs/etc/pam.d/polkit-1
u2f_line=$(grep -n 'pam_u2f\.so' "$pam" 2>/dev/null | cut -d: -f1)
include_line=$(grep -nE '^auth +include +system-auth$' "$pam" 2>/dev/null | cut -d: -f1)
if [[ $(grep -c 'pam_u2f\.so' "$pam" 2>/dev/null) -eq 1 ]] &&
  grep -qxE 'auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings cue userpresence=1 pinverification=0' "$pam" &&
  [[ -n $u2f_line && -n $include_line && $u2f_line -lt $include_line ]]; then
  ok "polkit's PAM stack asks for the mapped key touch before the password"
else
  bad "polkit's PAM stack asks for the mapped key touch before the password" \
    "1Password's system-authentication unlock reads /etc/pam.d/polkit-1"
fi

policy=$host/rootfs/usr/share/polkit-1/actions/com.1password.1Password.policy
if grep -q 'action id="com.1password.1Password.unlock"' "$policy" &&
  grep -q '<allow_active>auth_self</allow_active>' "$policy" &&
  [[ $(grep -c 'org.freedesktop.policykit.owner">unix-user:smores<' "$policy") -eq 2 ]]; then
  ok "the 1Password polkit policy names smores as the CLI and SSH-agent owner"
else
  bad "the 1Password polkit policy names smores as the CLI and SSH-agent owner"
fi

browsers=$host/rootfs/etc/1password/custom_allowed_browsers
if grep -qx 'waterfox' "$browsers" && grep -qx 'waterfox-bin' "$browsers"; then
  ok "1Password's allowlist names both Waterfox process names"
else
  bad "1Password's allowlist names both Waterfox process names"
fi

manifest=$host/rootfs/opt/waterfox/mozilla/native-messaging-hosts/com.1password.1password.json
if grep -q '"path": "/opt/1Password/1Password-BrowserSupport"' "$manifest" &&
  grep -q '"allowed_extensions": \["{d634138d-c276-4fc8-924b-40a0ea21d284}"\]' "$manifest" &&
  [[ -s $host/rootfs/usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json ]]; then
  ok "the native-messaging manifest names the app binary and the installed extension"
else
  bad "the native-messaging manifest names the app binary and the installed extension"
fi

desktop=$host/rootfs/usr/share/applications/waterfox.desktop
if grep -qx 'Exec=/usr/bin/waterfox %u' "$desktop" &&
  grep -qx 'StartupWMClass=waterfox' "$desktop" &&
  grep -qx 'Icon=waterfox' "$desktop"; then
  ok "the native Waterfox desktop entry launches from /usr/bin"
else
  bad "the native Waterfox desktop entry launches from /usr/bin"
fi

if grep -q 'WATERFOX_VERSION' "$repo/infra/scripts/build-image.sh" &&
  grep -q 'WATERFOX_SHA256_AMD64' "$repo/infra/scripts/build-image.sh"; then
  ok "the one build program passes the Waterfox pin"
else
  bad "the one build program passes the Waterfox pin"
fi

# The operator still has to sign in and turn the system-auth switch on; a check
# cannot perform that step, so the runbook has to name it.
if grep -q 'Unlock using system authentication' "$host/runbook.md" &&
  grep -q 'Keep 1Password in the system tray' "$host/runbook.md" &&
  grep -q 'YubiKey' "$host/runbook.md" &&
  grep -q 'waterfox' "$host/runbook.md" &&
  grep -q 'sysext/1password.env' "$host/runbook.md"; then
  ok "the runbook carries the sign-in, tray, system-auth, sysext pin and Waterfox steps"
else
  bad "the runbook carries the sign-in, tray, system-auth, sysext pin and Waterfox steps" \
    "the system-unlock secret is memory-only; without Keep 1Password in the system tray, locking quits the app and the key is discarded"
fi
