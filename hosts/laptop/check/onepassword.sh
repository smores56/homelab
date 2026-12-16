# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# onepassword: the native image packages (1Password and Waterfox) that
# design:credential-boundary owns and the proposed native-1password-unlock
# feature will move into the laptop sysext, the system-authentication unlock
# the YubiKey rides on, and the one native browser its extension can talk to.

pins=$host/pins.env
if grep -qE '^ONEPASSWORD_VERSION=[0-9]+\.[0-9]+\.[0-9]+$' "$pins" &&
  grep -qE '^ONEPASSWORD_SHA256_AMD64=[0-9a-f]{64}$' "$pins"; then
  ok "the 1Password RPM is version- and hash-pinned"
else
  bad "the 1Password RPM is version- and hash-pinned"
fi

if grep -qE '^WATERFOX_VERSION=[0-9]+\.[0-9]+\.[0-9]+$' "$pins" &&
  grep -qE '^WATERFOX_SHA256_AMD64=[0-9a-f]{64}$' "$pins"; then
  ok "the Waterfox tarball is version- and hash-pinned"
else
  bad "the Waterfox tarball is version- and hash-pinned"
fi

# The versioned vendor URL, the hash check before dnf sees the file, and the
# removal of the auto-update repo the %post writes: bootc updates this host, not
# dnf, and an enabled third-party repo in the image is a second updater.
if grep -qF '1password-${ONEPASSWORD_VERSION}.x86_64.rpm' Containerfile &&
  grep -qF 'printf '\''%s  %s\n'\'' "$op_sha" /tmp/1password.rpm | sha256sum -c -' Containerfile &&
  grep -qF 'dnf5 -y --setopt=install_weak_deps=False install /tmp/1password.rpm' Containerfile &&
  grep -qF 'rm -f /tmp/1password.rpm /etc/yum.repos.d/1password.repo' Containerfile; then
  ok "the image installs the hash-verified 1Password RPM and drops its auto-update repo"
else
  bad "the image installs the hash-verified 1Password RPM and drops its auto-update repo"
fi

# The %post is what makes the app usable, and a future rebase or vendor change
# that loses one of these modes fails here rather than at the first unlock.
if grep -qF 'test -x /opt/1Password/1password' Containerfile &&
  grep -qF 'test -x /usr/bin/1password' Containerfile &&
  grep -qF 'test "$(stat -c %a /opt/1Password/chrome-sandbox)" = 4755' Containerfile &&
  grep -qF 'test "$(stat -c %G /opt/1Password/1Password-BrowserSupport)" = onepassword' Containerfile &&
  grep -qF 'test "$(stat -c %G /opt/1Password/1password-mcp)" = onepassword-mcp' Containerfile; then
  ok "the build proves the 1Password binary, sandbox and helper groups"
else
  bad "the build proves the 1Password binary, sandbox and helper groups"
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

if grep -q 'ONEPASSWORD_VERSION' "$repo/infra/scripts/build-image.sh" &&
  grep -q 'ONEPASSWORD_SHA256_AMD64' "$repo/infra/scripts/build-image.sh" &&
  grep -q 'WATERFOX_VERSION' "$repo/infra/scripts/build-image.sh" &&
  grep -q 'WATERFOX_SHA256_AMD64' "$repo/infra/scripts/build-image.sh"; then
  ok "the one build program passes the 1Password and Waterfox pins"
else
  bad "the one build program passes the 1Password and Waterfox pins"
fi

# The operator still has to sign in and turn the system-auth switch on; a check
# cannot perform that step, so the runbook has to name it.
if grep -q 'Unlock using system authentication' "$host/runbook.md" &&
  grep -q 'Keep 1Password in the system tray' "$host/runbook.md" &&
  grep -q 'YubiKey' "$host/runbook.md" &&
  grep -q 'waterfox' "$host/runbook.md"; then
  ok "the runbook carries the sign-in, tray, system-auth and Waterfox steps"
else
  bad "the runbook carries the sign-in, tray, system-auth and Waterfox steps" \
    "the system-unlock secret is memory-only; without Keep 1Password in the system tray, locking quits the app and the key is discarded"
fi
