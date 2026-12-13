# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# image: the base and the vendored tarball pin, the rootfs that ships, the
# policy the host trusts its own updates with, and the update window that must
# never reboot this box on its own.

# --- pins ---------------------------------------------------------------------

if pins=$(bash -c 'set -euo pipefail; source "$1"; printf "%s %s %s\n" "$BASE_IMAGE" "$TAILSCALE_VERSION" "$TAILSCALE_SHA256_ARM64"' _ pins.env 2>/dev/null); then
  read -r base tsv tsh <<<"$pins"
  if [[ $base =~ ^quay\.io/fedora/fedora-iot:[0-9]+-aarch64$ ]] &&
    [[ $tsv =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && [[ $tsh =~ ^[0-9a-f]{64}$ ]]; then
    ok "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned"
  else
    bad "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned" "$pins"
  fi
else
  bad "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned"
fi

# The install media is pinned by URL and hash together, and provision-sd.sh is
# the only writer: a URL without its hash would download a moving compose, and a
# hash without the URL would name bytes no operator can fetch.
if media=$(bash -c 'set -euo pipefail; source "$1"; printf "%s %s\n" "$FEDORA_IOT_RAW_URL" "$FEDORA_IOT_RAW_SHA256"' _ pins.env 2>/dev/null); then
  read -r raw_url raw_sha <<<"$media"
  if [[ $raw_url =~ ^https://download\.fedoraproject\.org/pub/alt/iot/[0-9]+/IoT/aarch64/images/Fedora-IoT-raw-[0-9]+-[0-9.]+\.aarch64\.raw\.xz$ ]] &&
    [[ $raw_sha =~ ^[0-9a-f]{64}$ ]]; then
    ok "the install media is pinned by URL and sha256"
  else
    bad "the install media is pinned by URL and sha256" "$media"
  fi
else
  bad "the install media is pinned by URL and sha256"
fi

# shellcheck disable=SC2016 # the literal ${TAILSCALE_VERSION} is what must appear
if grep -qF 'dnf5 -y --setopt=install_weak_deps=False install tang' Containerfile &&
  grep -q 'tailscale_${TAILSCALE_VERSION}_arm64.tgz' Containerfile &&
  grep -qF 'sha256sum -c -' Containerfile &&
  grep -qF 'test "$(uname -m)" = aarch64' Containerfile; then
  ok "the Containerfile installs tang and verifies the arm64 tarball's hash"
else
  bad "the Containerfile installs tang and verifies the arm64 tarball's hash"
fi

# --- the identity the image must never carry -----------------------------------

if ! find rootfs -name '*.jwk' -print -quit | grep -q . &&
  ! find rootfs -name '*authkey*' -print -quit | grep -q . &&
  grep -qF 'test -z "$(find /var/db/tang -name' Containerfile &&
  grep -qF 'test ! -e /etc/homelab/tailscale-authkey' Containerfile; then
  ok "no Tang key and no auth key is image content, and the build proves it"
else
  bad "no Tang key and no auth key is image content, and the build proves it"
fi

if ! grep -rqIE 'BEGIN [A-Z ]*PRIVATE KEY|tskey-|AGE-SECRET-KEY' rootfs; then
  ok "no private key or token in the tree"
else
  bad "no private key or token in the tree"
fi

# --- the Tang listener ---------------------------------------------------------

port=rootfs/etc/systemd/system/tangd.socket.d/10-port.conf
if grep -qx 'ListenStream=' "$port" 2>/dev/null && grep -qx 'ListenStream=7654' "$port"; then
  ok "the socket resets ListenStream before moving Tang to 7654"
else
  bad "the socket resets ListenStream before moving Tang to 7654"
fi

# 10.0.0.125 and 10.0.0.135 are smortress; a refused request here fails an
# unattended boot, so both drop-ins have to carry the same list.
allow_ok=1
for dropin in rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf \
  rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf; do
  grep -qx 'IPAddressDeny=any' "$dropin" || allow_ok=0
  grep -qx 'IPAddressAllow=127.0.0.1/32 10.0.0.125/32 10.0.0.135/32' "$dropin" || allow_ok=0
done
if [[ $allow_ok -eq 1 ]]; then
  ok "the socket and the per-connection instance allow loopback and both smortress addresses"
else
  bad "the socket and the per-connection instance allow loopback and both smortress addresses"
fi

# --- firewalld -----------------------------------------------------------------

lan_zone=rootfs/etc/firewalld/zones/lan.xml
tail_zone=rootfs/etc/firewalld/zones/tailscale.xml
if grep -qF '<port port="7654" protocol="tcp"/>' "$lan_zone" 2>/dev/null &&
  [[ $(grep -cF 'address="10.0.0.125/32"' "$lan_zone") -ge 1 ]] &&
  [[ $(grep -cF 'address="10.0.0.135/32"' "$lan_zone") -ge 1 ]] &&
  grep -qF '<service name="ssh"/>' "$lan_zone"; then
  ok "the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN"
else
  bad "the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN"
fi

# Any tailnet node could fetch /adv and /rec: Tang has no authentication.
if ! grep -qF '7654' "$tail_zone" 2>/dev/null &&
  grep -qF '<interface name="tailscale0"/>' "$tail_zone" &&
  grep -qF '<service name="ssh"/>' "$tail_zone" &&
  [[ $(grep -hoF '<interface' rootfs/etc/firewalld/zones/*.xml | wc -l) -eq 1 ]]; then
  ok "the tailnet zone is ssh only and is the only interface anyone declares"
else
  bad "the tailnet zone is ssh only and is the only interface anyone declares"
fi

# --- the rendered plane -------------------------------------------------------

# This host authors no unit for the tailnet, the bind or the update: all three are
# the plane's, rendered at build time from infra/lib/systemd/units/ and this host's
# facts, so the check renders the set the Containerfile copies and judges that
# text. A committed copy is what lib-drift.sh fails; a host whose facts stopped
# rendering one is what this catches.
plane=$(mktemp -d)
templates=$(mktemp -d)
cp "$repo"/infra/lib/systemd/units/image-update*.in \
  "$repo"/infra/lib/systemd/units/tailscale-up.service.in \
  "$repo"/infra/lib/systemd/units/firewall-tailscale.service.in "$templates"/
if python3 "$repo/infra/lib/systemd/render-units.py" --facts "$repo/infra/lib/hosts.d/tang.env" \
  --templates "$templates" --out "$plane" 2>/dev/null; then
  ok "the plane renders this host's set"
else
  bad "the plane renders this host's set"
fi

# --- the tailnet join ---------------------------------------------------------

# The body is the same one the server and the edge run; what this host's facts
# decide is the node's name, the operator's credential, no tag (the key is minted
# for tag:pi) and the marker the bind unit conditions on.
join=$plane/tailscale-up.service
if grep -qxF 'ExecStart=/usr/bin/tailscale up --hostname=smorespi --accept-routes=false --ssh=false --auth-key=file:${CREDENTIALS_DIRECTORY}/tailscale-authkey' "$join" 2>/dev/null &&
  grep -qxF 'LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey' "$join" &&
  grep -qxF 'ConditionPathExists=!/var/lib/homelab/tailscale-enrolled' "$join" &&
  grep -qxF 'ExecStart=/usr/bin/touch /var/lib/homelab/tailscale-enrolled' "$join" &&
  ! grep -qE '^ExecStart(=|Pre=|Post=).*(--advertise-tags|--operator)' "$join"; then
  ok "the join renders smorespi, the operator's key and the enrollment marker"
else
  bad "the join renders smorespi, the operator's key and the enrollment marker"
fi

# The bind unit is the edge's body and this host's, so the zone it binds and the
# helper it runs read the same on both.
bind=$plane/firewall-tailscale.service
if grep -qxF 'ExecStart=/usr/libexec/firewall-bind tailscale' "$bind" 2>/dev/null &&
  grep -qxF 'After=firewalld.service tailscaled.service tailscale-up.service' "$bind" &&
  grep -qxF 'ConditionPathExists=/var/lib/homelab/tailscale-enrolled' "$bind"; then
  ok "the bind unit runs the helper for the tailscale zone after the join"
else
  bad "the bind unit runs the helper for the tailscale zone after the join"
fi

# --- updates: stage, never reboot ---------------------------------------------

update=$plane/image-update.service
timer=$plane/image-update.timer
if grep -qx 'ExecStart=/usr/bin/bootc upgrade' "$update" 2>/dev/null &&
  ! grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|--reboot|/usr/bin/reboot|systemctl reboot)' "$update" &&
  grep -q '^OnCalendar=Sun ' "$timer" &&
  grep -qx 'Persistent=true' "$timer" &&
  grep -qx 'RandomizedDelaySec=15m' "$timer" &&
  grep -qF 'systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer' Containerfile &&
  grep -q 'image-update.timer' Containerfile &&
  grep -q 'tangd.socket tailscaled.service tailscale-up.service' Containerfile; then
  ok "the update unit only stages a deployment, and the build enables it while masking both updaters"
else
  bad "the update unit only stages a deployment, and the build enables it while masking both updaters"
fi
rm -rf "$plane" "$templates"

# --- greenboot ----------------------------------------------------------------

gb=$repo/infra/lib/greenboot/assertions.d/tang/10-health.sh
if [[ -f $gb ]] &&
  grep -qE '^assertions\(\)' "$gb" &&
  grep -qE '^check_name=' "$gb" &&
  grep -qE '^budget=' "$gb" &&
  grep -qF 'no keys staged yet' "$gb" &&
  grep -qF 'tang-show-keys 7654' "$gb" &&
  grep -qF '/etc/homelab/expected-thumbprint' "$gb"; then
  ok "greenboot's tang assertion defines assertions() and checks the advert once keys exist"
else
  bad "greenboot's tang assertion defines assertions() and checks the advert once keys exist"
fi

# The runner is the program greenboot executes; installing only the assertion
# leaves it outside required.d, so the boot would be judged by nothing.
if grep -qF 'infra/lib/greenboot/required.d/10-health.sh' Containerfile &&
  grep -qF '/etc/greenboot/check/required.d/10-health.sh' Containerfile; then
  ok "the Containerfile installs the greenboot runner at /etc/greenboot/check/required.d/10-health.sh"
else
  bad "the Containerfile installs the greenboot runner at /etc/greenboot/check/required.d/10-health.sh"
fi

# --- the policy the host trusts its own updates with ---------------------------

table="$repo/infra/lib/containers/policy.d/tang.json"
rendered=$("$repo/infra/lib/containers/render-policy.sh" tang 2>/dev/null) || rendered=''
if [[ $(jq -r '."ghcr.io/smores56/homelab"[0].keyPath' "$table" 2>/dev/null) == /etc/pki/containers/homelab.pub ]] &&
  [[ $(jq -r '."ghcr.io/smores56/homelab-platform"[0].keyPath' "$table" 2>/dev/null) == /etc/pki/containers/homelab.pub ]] &&
  [[ $(jq -r '.default[0].type' <<<"$rendered" 2>/dev/null) == reject ]] &&
  [[ $(jq -r '.transports.docker[""] // "absent"' <<<"$rendered" 2>/dev/null) == absent ]] &&
  grep -qF 'render-policy.sh tang' Containerfile &&
  grep -qF '/etc/pki/containers/homelab.pub' Containerfile; then
  ok "the host rejects by default and trusts only the homelab repository under the tang key"
else
  bad "the host rejects by default and trusts only the homelab repository under the tang key"
fi

# --- the CI that runs this checker ---------------------------------------------

# The suite that carries this file is selected through tests/tags.tsv, and a
# pull_request workflow runs the selector over the diff. A path no row claims
# runs every suite, so the row is a speed fact, not a coverage one -- but a row
# that names the wrong suite is worse than none.
if [[ -f $repo/tests/tags.sh ]]; then
  selected=$(sh "$repo/tests/tags.sh" hosts/tang/Containerfile 2>/dev/null) || selected=''
  if grep -qxF hosts/tang/tests/tang-image.bats <<<"$selected"; then
    ok "a changed tang path selects the tang suite"
  else
    bad "a changed tang path selects the tang suite" "$selected"
  fi
fi

if [[ -f $publish_workflow ]]; then
  if grep -qE '^\s+image: tang$' "$publish_workflow" &&
    grep -qF 'uses: ./.github/workflows/publish-bootc.yml' "$publish_workflow"; then
    ok "the caller is a thin trigger that asks the shared definition for tang"
  else
    bad "the caller is a thin trigger that asks the shared definition for tang"
  fi
else
  bad "the caller is a thin trigger that asks the shared definition for tang" "$publish_workflow is missing"
fi
