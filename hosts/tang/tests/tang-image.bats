#!/usr/bin/env bats
# bats file_tags=image
# The tang image's checker, and the mutations it must refuse.
#
# hosts/tang/check.sh carries the host's static invariants: the arm64 Fedora IoT
# base, the vendored Tailscale pin, the two Tang listeners' allowlists, the LAN
# and tailnet firewalld zones, the stage-only update window, the greenboot
# assertion and the signature policy the host trusts its own updates with. The
# thin `check` job of .github/workflows/ci.yml runs the shared gate on every
# pull request that touches the tree.
#
# A check that cannot fail for the reason it exists is worse than no check, so
# the invariants a wrong edit would break are each reverted here and the run must
# fail naming the invariant that owned it.
#
#   bats hosts/tang/tests/tang-image.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
checker=hosts/tang/check.sh

# fixture <dir>: the tree the checker derives from its own location -- the host
# tree, the lib halves it renders the policy from and the two workflows -- and
# nothing else.
fixture() {
    local dir=$1
    mkdir -p "$dir/hosts"
    cp -a hosts/tang "$dir/hosts/tang"
    mkdir -p "$dir/units/platform/state" "$dir/units/platform/src/homelab/platform" \
        "$dir/infra/scripts" "$dir/.github/workflows"
    cp -a units/platform/state/containers units/platform/state/hosts.d units/platform/state/greenboot \
        units/platform/state/systemd "$dir/units/platform/state/"
    cp -a units/platform/src/homelab/platform/render_units.py "$dir/units/platform/src/homelab/platform/"
    cp -a .github/workflows/publish-tang-image.yml .github/workflows/publish-bootc.yml "$dir/.github/workflows/"
    mkdir -p "$dir/units/tooling"
    cp -a units/tooling/src "$dir/units/tooling/"
}

@test "the tang checker passes on the tree" {
    run ./"$checker"
    assert_success
    assert_output --partial "0 failed"
}

# The specs: "<description>|<invariant>|<file>|<sed expression>". Each reverts one
# thing a bad edit would do, and the checker has to name the invariant.
mutations() {
    cat <<'EOF'
the base stops being Fedora IoT|the base is a Fedora IoT arm64 release tag|hosts/tang/pins.env|s#quay.io/fedora/fedora-iot:${FEDORA_VERSION}-aarch64#quay.io/fedora/fedora-bootc:${FEDORA_VERSION}#
the base stops naming its architecture|the base is a Fedora IoT arm64 release tag|hosts/tang/pins.env|s#-aarch64##g
the tarball stops being verified|the Containerfile installs tang and verifies the arm64 tarball's hash|hosts/tang/Containerfile|s#sha256sum -c -##
the socket adds a listener instead of replacing it|the socket resets ListenStream before moving Tang to 7654|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf|/^ListenStream=$/d
the port goes back to 80|the socket resets ListenStream before moving Tang to 7654|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/10-port.conf|s#ListenStream=7654#ListenStream=80#
the per-connection instance loses its acl|the socket and the per-connection instance allow loopback and both smortress addresses|hosts/tang/rootfs/etc/systemd/system/tangd@.service.d/20-allow.conf|/^IPAddressAllow=/d
the acl drops an address|the socket and the per-connection instance allow loopback and both smortress addresses|hosts/tang/rootfs/etc/systemd/system/tangd.socket.d/20-allow.conf|s# 10.0.0.135/32##
the lan zone opens tang to everyone|the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN|hosts/tang/rootfs/etc/firewalld/zones/lan.xml|s#<source address="10.0.0.125/32"/>#<source address="10.0.0.0/24"/>#
the tailnet zone publishes tang|the tailnet zone is ssh only and is the only interface anyone declares|hosts/tang/rootfs/etc/firewalld/zones/tailscale.xml|s#<service name="ssh"/>#<service name="ssh"/><port port="7654" protocol="tcp"/>#
the join advertises a tag|the join renders smorespi, the operator's key and the enrollment marker|units/platform/state/hosts.d/tang.env|s#^TS_TAGS=$#TS_TAGS=tag:vps#
the bind unit stops waiting for the join|the bind unit runs the helper for the tailscale zone after the join|units/platform/state/systemd/units/firewall-tailscale.service.in|s#tailscale-up.service$#tailscaled.service#
the update unit applies what it staged|the update unit only stages a deployment|units/platform/state/hosts.d/tang.env|s#^PLANE_UPGRADE_ARGS=""#PLANE_UPGRADE_ARGS=" --apply"#
the vendor updater stops being masked|the update unit only stages a deployment|hosts/tang/Containerfile|s#systemctl mask bootc-fetch-apply-updates.timer ##
a token lands in the tree|no private key or token in the tree|hosts/tang/rootfs/etc/ssh/sshd_config.d/10-hardening.conf|a # tskey-abc
the greenboot check stops reading the advert|greenboot's tang assertion defines assertions() and checks the advert once keys exist|units/platform/state/greenboot/assertions.d/tang/10-health.sh|s#tang-show-keys 7654#true#
the greenboot assertion stops defining assertions()|greenboot's tang assertion defines assertions() and checks the advert once keys exist|units/platform/state/greenboot/assertions.d/tang/10-health.sh|s#^assertions() {#assertions_gone() {#
the greenboot runner stops shipping|the Containerfile installs the greenboot runner at /etc/greenboot/check/required.d/10-health.sh|hosts/tang/Containerfile|s#/etc/greenboot/check/required.d/10-health.sh#/etc/greenboot/assertions.d/10-health.sh#
the policy table names another key|the host rejects by default and trusts only the homelab repository under the tang key|units/platform/state/containers/policy.d/tang.json|s#/etc/pki/containers/homelab.pub#/etc/pki/containers/other.pub#
EOF
}

@test "the tang checker refuses every reverted invariant" {
    local dir=$BATS_TEST_TMPDIR/fixture description invariant file expr out
    while IFS='|' read -r description invariant file expr; do
        rm -rf "$dir"
        fixture "$dir"
        sed -i "$expr" "$dir/$file"
        if out=$(cd "$dir" && ./hosts/tang/check.sh 2>&1); then
            printf 'mutation not refused: %s\n%s\n' "$description" "$out" >&2
            return 1
        fi
        if ! grep -qF "FAIL $invariant" <<<"$out"; then
            printf 'mutation refused by the wrong invariant: %s\n%s\n' "$description" "$out" >&2
            return 1
        fi
    done < <(mutations)
}

@test "the build program knows the tang host and its arm64 base" {
    run grep -c 'pins_files=("hosts/tang/pins.env",)' units/tooling/src/homelab/tooling/images.py
    assert_output "1"
    run grep -q 'platform="linux/arm64"' units/tooling/src/homelab/tooling/images.py
    assert_success
    run grep -q -- '"--platform"' units/tooling/src/homelab/tooling/images.py
    assert_success
    run grep -q 'fedora-iot:\[0-9\]+-aarch64' units/tooling/src/homelab/tooling/images.py
    assert_success
}

# The shared runner sources the assertion and calls assertions(); a file without
# it makes the runner exit 1 after every keyed boot. These tests drive the real
# runner against the real assertion with curl and tang-show-keys stubbed, so the
# green and red verdicts are the ones a boot produces.

tang_greenboot_env() {
    local bin=$BATS_TEST_TMPDIR/bin root=$BATS_TEST_TMPDIR/greenboot-root
    rm -rf "$bin" "$root"
    mkdir -p "$bin" "$root/keys"
    cat >"$bin/curl" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_LOG"
exit "${STUB_CURL_EXIT:-0}"
STUB
    cat >"$bin/tang-show-keys" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "${STUB_TANG_KEYS:-}"
exit "${STUB_TANG_EXIT:-0}"
STUB
    chmod 0755 "$bin"/*
    export STUB_LOG=$BATS_TEST_TMPDIR/probes
    : >"$STUB_LOG"
    export PATH=$bin:$PATH
    export GREENBOOT_ASSERTIONS_DIR=$repo_root/units/platform/state/greenboot/assertions.d/tang
    export GREENBOOT_TANG_BUDGET=0
    export GREENBOOT_TANG_KEYS_DIR=$root/keys
    export GREENBOOT_TANG_EXPECTED=$root/expected-thumbprint
}

@test "greenboot passes a fresh tang host with no key staged" {
    tang_greenboot_env
    run units/platform/state/greenboot/required.d/10-health.sh
    assert_success
    assert_contains "$output" "10-tang-health: no keys staged yet"
    assert_equal "$(wc -l <"$STUB_LOG")" 0
}

@test "greenboot passes when the advert carries the staged thumbprint" {
    tang_greenboot_env
    thp=fixture-thumbprint
    touch "$GREENBOOT_TANG_KEYS_DIR/$thp.jwk"
    printf '%s\n' "$thp" >"$GREENBOOT_TANG_EXPECTED"
    STUB_TANG_KEYS=$thp run units/platform/state/greenboot/required.d/10-health.sh
    assert_success
    assert_contains "$output" "10-tang-health: advert answers"
}

@test "greenboot fails a keyed host with no staged thumbprint" {
    tang_greenboot_env
    touch "$GREENBOOT_TANG_KEYS_DIR/any.jwk"
    STUB_TANG_KEYS=any run units/platform/state/greenboot/required.d/10-health.sh
    assert_failure
    assert_contains "$output" "expected"
    assert_contains "$output" "expected-thumbprint is empty or missing"
}

@test "greenboot fails a keyed host whose advert does not answer" {
    tang_greenboot_env
    touch "$GREENBOOT_TANG_KEYS_DIR/any.jwk"
    printf '%s\n' any >"$GREENBOOT_TANG_EXPECTED"
    STUB_CURL_EXIT=22 run units/platform/state/greenboot/required.d/10-health.sh
    assert_failure
    assert_contains "$output" "10-tang-health: advert: did not answer on 7654"
}

@test "greenboot fails an advert that lacks the staged thumbprint" {
    tang_greenboot_env
    thp=fixture-thumbprint
    touch "$GREENBOOT_TANG_KEYS_DIR/$thp.jwk"
    printf '%s\n' other-thumbprint >"$GREENBOOT_TANG_EXPECTED"
    STUB_TANG_KEYS=$thp run units/platform/state/greenboot/required.d/10-health.sh
    assert_failure
    assert_contains "$output" "does not carry the staged thumbprint other-thumbprint"
}

@test "the tang assertion is data the shared runner can call" {
    assertions=units/platform/state/greenboot/assertions.d/tang/10-health.sh
    grep -qE '^assertions\(\)' "$assertions" || fail "$assertions defines no assertions()"
    grep -qE '^check_name=' "$assertions" || fail "$assertions names no check"
    grep -qE '^budget=' "$assertions" || fail "$assertions sets no budget"
}

# --- the offline artifact proof ------------------------------------------------

tang_template=hosts/tang/ignition/tang.bu
butane=${BUTANE:-butane}
tang_key_fixture='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOnlyForButaneValidation homelab-fixture'
tang_hash_fixture='$6$synthetic$aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
tang_psk_fixture=synthetic-smoresnet-psk

# render_tang <output>: substitute the three operator values, then let butane
# validate the spec. Every assertion below reads the rendered document, because
# a placeholder that butane renders literally is invisible to a grep of the
# template.
render_tang() {
    local out=$1 work=$BATS_TEST_TMPDIR/tang.bu
    sed -e "s|__SMORES_PIV_9A_KEY__|$tang_key_fixture|g" \
        -e "s|__SMORESNET_PSK__|$tang_psk_fixture|g" \
        -e "s|__SMORES_PASSWORD_HASH__|$tang_hash_fixture|g" \
        "$tang_template" >"$work"
    "$butane" --pretty --strict "$work" >"$out"
}

@test "the template carries every operator placeholder" {
    for placeholder in __SMORES_PIV_9A_KEY__ __SMORESNET_PSK__ __SMORES_PASSWORD_HASH__; do
        run grep -qF "$placeholder" "$tang_template"
        assert_success
    done
}

@test "butane renders the tang ignition from substituted operator values" {
    command -v "$butane" >/dev/null 2>&1 || skip 'butane is not installed on this host'
    local out=$BATS_TEST_TMPDIR/tang.ign report
    run render_tang "$out"
    assert_success
    report=$(python3 - "$out" "$tang_key_fixture" "$tang_hash_fixture" "$tang_psk_fixture" <<'PY'
import base64
import gzip
import json
import re
import sys
import urllib.parse

path, key, password_hash, psk = sys.argv[1:]
config = json.load(open(path))
text = open(path).read()
problems = []


def inlined(entry):
    # butane embeds an inline file verbatim or gzipped; both spellings are the
    # file's own bytes.
    source = entry.get("contents", {}).get("source", "")
    if source.startswith("data:;base64,"):
        raw = base64.b64decode(source[len("data:;base64,") :])
        return gzip.decompress(raw).decode() if raw[:2] == b"\x1f\x8b" else raw.decode()
    if source.startswith("data:,"):
        return urllib.parse.unquote(source[len("data:,") :])
    return ""


users = config.get("passwd", {}).get("users", [])
if [user.get("name") for user in users] != ["smores"]:
    problems.append(f"accounts are {[user.get('name') for user in users]}, want ['smores']")
if not users:
    problems.append("no smores account")
else:
    user = users[0]
    if user.get("passwordHash") != password_hash:
        problems.append(f"passwordHash is {user.get('passwordHash')!r}, want the substituted hash")
    if user.get("sshAuthorizedKeys") != [key]:
        problems.append(f"sshAuthorizedKeys are {user.get('sshAuthorizedKeys')!r}, want the PIV key")

files = {entry.get("path"): entry for entry in config.get("storage", {}).get("files", [])}
wifi = files.get("/etc/NetworkManager/system-connections/SmoresNet.nmconnection")
if wifi is None:
    problems.append("the SmoresNet keyfile is missing")
else:
    inline = inlined(wifi)
    for want in ("zone=lan", f"psk={psk}"):
        if want not in inline:
            problems.append(f"the SmoresNet keyfile does not carry {want}")

units = {unit.get("name"): unit for unit in config.get("systemd", {}).get("units", [])}
for name in ("sshd.service", "tangd.socket"):
    if not units.get(name, {}).get("enabled"):
        problems.append(f"{name} is not enabled")

if re.search(r"__[A-Z0-9_]+__", text):
    problems.append("an operator placeholder is still in the rendered document")

print("\n".join(problems))
PY
)
    assert_equal "$report" ""
}

# The base is arm64 by tag, so proving it carries bootc needs an arm64-capable
# host: native on the Pi's architecture, emulated elsewhere. A host that cannot
# run the image skips with the reason, and a pull failure skips rather than
# turning an offline gate into a registry test.
@test "the pinned Fedora IoT base carries /usr/bin/bootc" {
    command -v podman >/dev/null 2>&1 || skip 'podman is not installed on this host'
    case $(uname -m) in
        aarch64 | arm64) ;;
        x86_64 | amd64)
            grep -qs '^enabled$' /proc/sys/fs/binfmt_misc/qemu-aarch64 ||
                skip 'arm64 emulation is not registered with binfmt_misc'
            ;;
        *) skip "this host cannot run the arm64 base ($(uname -m))" ;;
    esac
    local base
    base=$(bash -c 'set -eu; source hosts/tang/pins.env; printf "%s\n" "$BASE_IMAGE"')
    if ! podman image exists "$base"; then
        podman pull --platform linux/arm64 "$base" >/dev/null 2>&1 ||
            skip "the arm64 base could not be pulled on this host"
    fi
    run podman run --rm --platform linux/arm64 "$base" test -x /usr/bin/bootc
    assert_success
}

# --- the thumbprint the staged keys carry --------------------------------------

# A real P-521 signing key and exchange key, with their RFC 7638 SHA-256
# thumbprints. The runbook pins one advertised signing thumbprint in
# /etc/homelab/expected-thumbprint, and tangd-keygen names each file after its
# own; the checker derives both from the files rather than trusting a hand copy.
tang_signing_thp=9zCJgoh544L7g3JzABp_Ypp0K7s31cYB5Eh1NiuRUVE
tang_exchange_thp=_yhz0I6vSGupRMsRm0iqjyKSgo3LPkeZAwgkBQ7mnKM

staged_keys() { # <dir> <signing file name>
    local dir=$1 name=$2
    mkdir -p "$dir"
    cat >"$dir/$name" <<'JSON'
{"alg":"ES512","crv":"P-521","d":"ANF04zfIVxNldUi3xBgJnuIxLoXIxkBna13yXHg4AZ6ZAnsUJOjSDEM5ffFE77LOzQBZAAfV-Z6FFeH9c9GNH15h","key_ops":["sign","verify"],"kty":"EC","x":"AFtTx0lQyEyhofuF5b08vskNAhxTRwapc1d3DfUSu2QVm2Ug3VPB8RStOkepQ5BHpak12n_vYpe9tXqK30YbM2MI","y":"ARvBXebens3f14B5n2g-4P1F60t0tWK7exIdSbiPcpHhdH_KulT0kZHKgRlnklDbcZRDLE-0MZOhLjmmLToJtUIy"}
JSON
    cat >"$dir/$tang_exchange_thp.jwk" <<'JSON'
{"alg":"ECMR","crv":"P-521","d":"ACrmjv0t1j3lppaA_xPk8IrgXfHm4uhAXCwm6Co_2anjiW9c2GTxME37TXYR7HD72nzINRPJ6GjgcoX1WbLgXDSp","key_ops":["deriveKey"],"kty":"EC","x":"AfXhF3hF3iJWcRTca7lrK0Pcp4JoFbnCMvVTs0NrSPG5Kj1iHQjzlyL1vckvhNuKEXtFl4iCg0iyTLqNEPtLgK0u","y":"ADuu6MOER_hsrBhNwzXUgA9iAkyzXh3vqv1ZAiwQm7ekdkXnTA6AFdEwO5gvFqLpRL-cFVhVid6_CAkjntQNzS6v"}
JSON
}

@test "the thumbprint check ties the staged signing key to the expected file" {
    local dir=$BATS_TEST_TMPDIR/keys expected=$BATS_TEST_TMPDIR/expected-thumbprint
    staged_keys "$dir" "$tang_signing_thp.jwk"
    printf '%s\n' "$tang_signing_thp" >"$expected"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        expected-thumbprint --keys-dir "$dir" --expected "$expected"
    assert_success
    assert_output --partial "$tang_signing_thp matches $tang_signing_thp.jwk"
}

@test "the thumbprint check refuses a pin no staged signing key carries" {
    local dir=$BATS_TEST_TMPDIR/keys expected=$BATS_TEST_TMPDIR/expected-thumbprint
    staged_keys "$dir" "$tang_signing_thp.jwk"
    printf '%s\n' "$tang_exchange_thp" >"$expected"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        expected-thumbprint --keys-dir "$dir" --expected "$expected"
    assert_failure
    assert_output --partial "advertised signing keys carry $tang_signing_thp"
}

@test "the thumbprint check refuses a key named away from its thumbprint" {
    local dir=$BATS_TEST_TMPDIR/keys expected=$BATS_TEST_TMPDIR/expected-thumbprint
    staged_keys "$dir" renamed.jwk
    printf '%s\n' "$tang_signing_thp" >"$expected"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        expected-thumbprint --keys-dir "$dir" --expected "$expected"
    assert_failure
    assert_output --partial "renamed.jwk is named renamed but its thumbprint is $tang_signing_thp"
}

@test "the thumbprint check keeps a rotated key out of the advert" {
    local dir=$BATS_TEST_TMPDIR/keys expected=$BATS_TEST_TMPDIR/expected-thumbprint
    staged_keys "$dir" ".$tang_signing_thp.jwk"
    printf '%s\n' "$tang_signing_thp" >"$expected"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        expected-thumbprint --keys-dir "$dir" --expected "$expected"
    assert_failure
    assert_output --partial "no advertised signing key"
}

# --- the provisioning path ----------------------------------------------------

tang_source=units/tooling/src/homelab/tooling/tang_scripts.py

@test "the provisioning command verifies before it writes" {
    run grep -qF 'if not verify(image_arg)' "$tang_source"
    assert_success
    run grep -qF 'arm-image-installer' "$tang_source"
    assert_success
    verify_line=$(grep -n 'if not verify(image_arg)' "$tang_source" | head -1 | cut -d: -f1)
    install_line=$(grep -n 'arm-image-installer' "$tang_source" | head -1 | cut -d: -f1)
    [ "$verify_line" -lt "$install_line" ]
}

@test "the provisioning command refuses a bad checksum before writing" {
    local dir=$BATS_TEST_TMPDIR/provision
    local bad=$dir/bad.raw.xz marker=$dir/installer-called
    mkdir -p "$dir/bin"
    printf 'not the pinned image\n' >"$bad"
    cat >"$dir/bin/arm-image-installer" <<'STUB'
#!/usr/bin/env bash
: >"${INSTALLER_MARKER:?}"
STUB
    chmod +x "$dir/bin/arm-image-installer"
    run env PATH="$dir/bin:$PATH" INSTALLER_MARKER="$marker" \
        PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        provision-sd --image "$bad" --media "$dir/not-a-device"
    assert_failure
    assert_output --partial "refusing to write"
    assert_output --partial "does not match the pinned sha256"
    [ ! -e "$marker" ]
}

# The operator inputs are never committed, so the renderer is tested with a
# fixture directory: two PIV keys, a PSK and a sha512crypt hash. The assertions
# read the rendered document, so a placeholder butane renders literally fails.
@test "the renderer writes the ignition from operator inputs" {
    command -v "${BUTANE:-butane}" >/dev/null 2>&1 || skip 'butane is not installed on this host'
    local dir=$BATS_TEST_TMPDIR/operator out=$BATS_TEST_TMPDIR/tang.ign hash wifi
    hash='$6$synthetic$'"$(printf 'a%.0s' {1..86})"
    mkdir -p "$dir"
    {
        printf '%s\n' 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOne homelab-fixture-one'
        printf '%s\n' 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureTwo homelab-fixture-two'
    } >"$dir/piv-9a-key"
    printf '%s\n' 'synthetic-smoresnet-psk' >"$dir/wifi-psk"
    printf '%s\n' "$hash" >"$dir/password-hash"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        tang-render-ignition --operator-dir "$dir" --output "$out"
    assert_success
    run grep -qF 'homelab-fixture-one' "$out"
    assert_success
    run grep -qF 'homelab-fixture-two' "$out"
    assert_success
    wifi=$(python3 - "$out" <<'PY'
import base64
import gzip
import json
import sys

config = json.load(open(sys.argv[1]))
for entry in config["storage"]["files"]:
    if entry["path"].endswith("SmoresNet.nmconnection"):
        raw = base64.b64decode(entry["contents"]["source"].split(",", 1)[1])
        print(gzip.decompress(raw).decode() if raw[:2] == b"\x1f\x8b" else raw.decode())
PY
    )
    assert_contains "$wifi" 'synthetic-smoresnet-psk'
    run grep -qF "$hash" "$out"
    assert_success
    run grep -qE '__[A-Z0-9_]+__' "$out"
    assert_failure
    [ "$(stat -c %a "$out")" = 600 ]
}

@test "the renderer refuses a missing operator input" {
    local dir=$BATS_TEST_TMPDIR/no-inputs
    mkdir -p "$dir"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli \
        tang-render-ignition --operator-dir "$dir" --output "$BATS_TEST_TMPDIR/never.ign"
    assert_failure
    assert_output --partial "missing or empty operator input"
}
