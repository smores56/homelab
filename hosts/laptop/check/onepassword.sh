# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# onepassword: the native 1Password payload (pinned vendor RPM with the RPM
# %post modes reproduced) and Waterfox payload the runtime extension carries,
# the system-authentication unlock the YubiKey rides on, and the one native
# browser its extension can talk to.

pins=$host/pins.env
op=$host/sysext/1password.env
if [[ -s $op ]] &&
  ! grep -q '^ONEPASSWORD_' "$pins" &&
  ! grep -q 'ONEPASSWORD_' "$repo/units/tooling/src/homelab/tooling/images.py" &&
  grep -qE '^ONEPASSWORD_VERSION=[0-9]+\.[0-9]+\.[0-9]+$' "$op" &&
  grep -qE '^ONEPASSWORD_RPM_URL=https://downloads\.1password\.com/linux/rpm/stable/x86_64/1password-[0-9]+\.[0-9]+\.[0-9]+\.x86_64\.rpm$' "$op" &&
  grep -qE '^ONEPASSWORD_SHA256_AMD64=[0-9a-f]{64}$' "$op" &&
  grep -qE '^ONEPASSWORD_KEY_URL=https://downloads\.1password\.com/linux/keys/1password\.asc$' "$op"; then
  ok "the 1Password RPM is pinned in the sysext env, not the image's pins"
else
  bad "the 1Password RPM is pinned in the sysext env, not the image's pins" \
    "the app is not an image package: its version, URL, sha256 and key URL belong in hosts/laptop/sysext/1password.env"
fi

waterfox_env=$host/sysext/waterfox.env
wf_version=$(grep -E '^WATERFOX_VERSION=' "$waterfox_env" 2>/dev/null | cut -d= -f2)
wf_url=$(grep -E '^WATERFOX_URL=' "$waterfox_env" 2>/dev/null | cut -d= -f2-)
if [[ $wf_version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] &&
  [[ $wf_url == https://*"/waterfox-${wf_version}.tar.bz2" ]] &&
  grep -qE '^WATERFOX_SHA256_AMD64=[0-9a-f]{64}$' "$waterfox_env" &&
  ! grep -q '^WATERFOX_' "$pins"; then
  ok "the Waterfox tarball is version-, URL- and hash-pinned in the extension"
else
  bad "the Waterfox tarball is version-, URL- and hash-pinned in the extension" \
    "the extension pin lives in hosts/laptop/sysext/waterfox.env; pins.env keeps image pins only"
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

waterfox_payload=$repo/infra/lib/sysext/waterfox-payload.sh
if [[ -x $waterfox_payload ]] &&
  grep -qF 'WATERFOX_URL' "$waterfox_payload" &&
  grep -qF 'WATERFOX_SHA256_AMD64' "$waterfox_payload" &&
  grep -qF 'sha256sum' "$waterfox_payload" &&
  grep -qF 'tar -xjpf' "$waterfox_payload" &&
  grep -qF 'payload/opt/waterfox' "$waterfox_payload" &&
  grep -qF 'ln -sfn /opt/waterfox/waterfox' "$waterfox_payload" &&
  grep -qF 'for size in 16 22 24 32 48 64 128 256' "$waterfox_payload" &&
  grep -qF 'usr/share/icons/hicolor/${size}x${size}/apps/waterfox.png' "$waterfox_payload" &&
  grep -qF '/opt/waterfox/distribution/policies.json' "$waterfox_payload"; then
  ok "the extension payload unpacks the hash-verified Waterfox under /opt with its launcher, icons and policy"
else
  bad "the extension payload unpacks the hash-verified Waterfox under /opt with its launcher, icons and policy"
fi

if grep -qF "hashFiles(format('hosts/{0}/sysext/waterfox.env', inputs.host))" \
  "$repo/.github/workflows/publish-sysext.yml" &&
  grep -qF 'infra/lib/sysext/waterfox-payload.sh' "$repo/.github/workflows/publish-sysext.yml" &&
  grep -qF -- '--config "hosts/$HOST/sysext/waterfox.env"' \
    "$repo/.github/workflows/publish-sysext.yml"; then
  ok "the sysext publish stages the pinned Waterfox payload"
else
  bad "the sysext publish stages the pinned Waterfox payload"
fi

if ! grep -vE '^[[:space:]]*#' Containerfile |
  grep -qE 'WATERFOX_|cdn\.waterfox\.com|/opt/waterfox|/usr/bin/waterfox' &&
  ! grep -q '^WATERFOX_' "$repo/units/tooling/src/homelab/tooling/images.py"; then
  ok "the image carries no Waterfox tarball install"
else
  bad "the image carries no Waterfox tarball install" \
    "Waterfox, its launcher, desktop entry, icons, policy and manifests belong to the runtime extension"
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

manifest_rel=usr/lib64/waterfox/native-messaging-hosts/com.1password.1password.json
manifest_ok=true
for rel in "$manifest_rel" \
  usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json \
  usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json; do
  file=$host/sysext/$rel
  if ! grep -q '"path": "/opt/1Password/1Password-BrowserSupport"' "$file" 2>/dev/null ||
    ! grep -q '"allowed_extensions": \["{d634138d-c276-4fc8-924b-40a0ea21d284}"\]' "$file" 2>/dev/null ||
    ! grep -qF "hosts/laptop/sysext/$rel	/$rel" "$host/sysext/payload.tsv"; then
    manifest_ok=false
  fi
done
if $manifest_ok &&
  [[ -z $(find "$host/rootfs" -name 'com.1password.1password.json' -print -quit 2>/dev/null) ]]; then
  ok "the extension ships the native-messaging manifests Waterfox reads for the app binary and extension"
else
  bad "the extension ships the native-messaging manifests Waterfox reads for the app binary and extension" \
    "the manifest names /opt/1Password/1Password-BrowserSupport and {d634138d-c276-4fc8-924b-40a0ea21d284}"
fi

desktop=$host/sysext/usr/share/applications/waterfox.desktop
if grep -qx 'Exec=/usr/bin/waterfox %u' "$desktop" &&
  grep -qx 'StartupWMClass=waterfox' "$desktop" &&
  grep -qx 'Icon=waterfox' "$desktop" &&
  grep -qF 'hosts/laptop/sysext/usr/share/applications/waterfox.desktop	/usr/share/applications/waterfox.desktop' \
    "$host/sysext/payload.tsv"; then
  ok "the extension ships the native Waterfox desktop entry launching from /usr/bin"
else
  bad "the extension ships the native Waterfox desktop entry launching from /usr/bin"
fi

waterfox_policy=$host/sysext/waterfox/distribution/policies.json
if grep -qE '"installation_mode"[[:space:]]*:[[:space:]]*"force_installed"' \
  "$waterfox_policy" &&
  grep -qF '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' "$waterfox_policy" &&
  grep -qF 'https://addons.mozilla.org/' "$waterfox_policy"; then
  ok "the Waterfox force-install policy names the 1Password extension"
else
  bad "the Waterfox force-install policy names the 1Password extension"
fi

if ! grep -qE 'ONEPASSWORD_|WATERFOX_' "$repo/units/tooling/src/homelab/tooling/images.py"; then
  ok "the one build program carries only image pins, not the sysext app pins"
else
  bad "the one build program carries only image pins, not the sysext app pins"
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

config=$host/sysext/usr/share/umbriel/config.toml
if grep -qF '"Mod+Shift+Space" = { action = "spawn /usr/bin/1password --quick-access", repeat = false }' "$config"; then
  ok "the fallback Umbriel config binds native Quick Access"
else
  bad "the fallback Umbriel config binds native Quick Access"
fi

if grep -qF 'Inserting the key while' "$host/runbook.md" &&
  grep -qF 'the lock screen is already showing may not take effect until the next lock' "$host/runbook.md" &&
  grep -qF '`/usr/bin/1password --silent`' "$host/runbook.md" &&
  grep -qF '`/usr/bin/1password --quick-access`' "$host/runbook.md"; then
  ok "the runbook documents autostart, Quick Access and the lock-screen residual"
else
  bad "the runbook documents autostart, Quick Access and the lock-screen residual"
fi
