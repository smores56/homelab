#!/usr/bin/env bats
# bats file_tags=image
# The sysext publish pipeline (T2): one reusable, per-host workflow that builds
# the DDI from the host's /usr tree, signs it with the verity key, and publishes
# a fixed release asset the host's updater can fetch.
#
#   bats infra/lib/sysext/tests/publish-sysext.bats
load ../../../../tests/helpers

workflow=.github/workflows/publish-sysext.yml
recipe=infra/lib/sysext/build.sh

@test "the workflow publishes a host's manifest, never a named tree" {
    grep -qF 'workflow_call:' "$workflow"
    grep -qF 'host:' "$workflow"
    grep -qF 'hosts/$HOST/sysext/payload.tsv' "$workflow"
    grep -qF 'infra/lib/sysext/stage.sh --host "$HOST"' "$workflow"
    grep -qF 'infra/lib/sysext/check-boundary.sh' "$workflow"
    ! grep -qF 'inputs.source' "$workflow"
}

@test "the publish job holds the verity key and writes a release" {
    grep -qF 'environment: server-image' "$workflow"
    grep -qF 'SYSEXT_VERITY_KEY' "$workflow"
    grep -qF 'SYSEXT_VERITY_CERT' "$workflow"
    grep -qF 'contents: write' "$workflow"
    grep -qF 'infra/lib/sysext/build.sh' "$workflow"
    grep -qF 'gh release upload' "$workflow"
    grep -qF 'erofs-utils' "$workflow"
}

@test "the publish job labels from the target's own policy" {
    # Not a copy committed here, and not the runner's: the policy comes out of the
    # release the host runs, and only a privileged writer can set the xattrs.
    grep -qF 'fedora-bootc:45' "$workflow"
    grep -qF '/etc/selinux/targeted/contexts/files/file_contexts' "$workflow"
    grep -qF -- '--file-contexts "$policy/file_contexts"' "$workflow"
    grep -qF 'sudo infra/lib/sysext/build.sh' "$workflow"
}

@test "the workflow never runs on a pull request" {
    ! grep -qF 'pull_request' "$workflow"
}

@test "the trigger is the host's caller, not the shared definition" {
    # A `workflow_call` definition cannot own a trigger, and `inputs.host` is
    # unset on a push, so the paths live in the caller that names the payload:
    # publish-server-sysext.yml for the server. The definition stays callable and
    # trigger-free (SDLC #1234, T8).
    caller=.github/workflows/publish-server-sysext.yml
    grep -qF 'workflow_call:' "$workflow"
    if grep -qF '  push:' "$workflow"; then
        fail "the definition owns a push trigger: inputs.host is unset on a push"
    fi
    run test -s "$caller"
    assert_success
    grep -qF 'host: server' "$caller"
    grep -qF 'uses: ./.github/workflows/publish-sysext.yml' "$caller"
    grep -qF 'uses: ./.github/workflows/classify-push.yml' "$caller"
    grep -qF 'artifact: sysext' "$caller"
    # What the classifier routes to the caller is the manifest's left column and
    # the recipe, held there by the publish split's checker: a payload row
    # without a runtime path is a change that publishes nothing.
    run infra/scripts/check/publish-scope.sh --sets --host server
    assert_success
    assert_output --partial "runtime"$'\t'"hosts/server/sysext/**"
    assert_output --partial "runtime"$'\t'"infra/lib/sysext/build.sh"
    assert_output --partial "runtime"$'\t'".github/workflows/publish-sysext.yml"
    run infra/scripts/check/publish-scope.sh --check --host server
    assert_success
}

# Every host with a payload publishes through its own caller, and the caller is
# the one that names the host: the shared definition cannot (SDLC #1234). The
# edge moved to Materia and has no extension caller.
@test "every host with a payload has a caller that names it" {
    local host
    for host in server laptop; do
        run test -s ".github/workflows/publish-$host-sysext.yml"
        assert_success
        grep -qF "host: $host" ".github/workflows/publish-$host-sysext.yml"
        grep -qF 'uses: ./.github/workflows/classify-push.yml' \
            ".github/workflows/publish-$host-sysext.yml"
        grep -qF 'artifact: sysext' ".github/workflows/publish-$host-sysext.yml"
        grep -qF 'uses: ./.github/workflows/publish-sysext.yml' \
            ".github/workflows/publish-$host-sysext.yml"
        run infra/scripts/check/publish-scope.sh --sets --host "$host"
        assert_success
        assert_output --partial "runtime"$'\t'"hosts/$host/sysext/**"
    done
    run test -e .github/workflows/publish-edge-sysext.yml
    assert_failure
    run test -e hosts/edge/sysext/payload.tsv
    assert_failure
    run infra/scripts/check/publish-scope.sh --check
    assert_success
}

@test "the recipe runs the sysext DDI mode and stages the host release file" {
    grep -qF -- '--make-ddi=sysext' "$recipe"
    grep -qF 'extension-release.d/extension-release.$host' "$recipe"
    grep -qF 'SYSEXT_ID' "$recipe"
}

# One source for the release (SDLC #1389): the tag of the image the payload is
# resolved from. A host fact would be one edit away from an extension systemd
# ignores at log_debug, and the laptop's old pin comparison was the only check.
@test "the recipe derives the release from the payload release image" {
    grep -qF -- '--release-image' "$recipe"
    grep -qF 'release_version=${release_name##*:}' "$recipe"
    run grep -rqF 'SYSEXT_VERSION_ID' infra/lib/hosts.d
    assert_failure
    grep -qF -- '--release-image "$RELEASE"' .github/workflows/publish-sysext.yml
    # The image workflow no longer builds a baseline DDI for the edge.
    run grep -qF 'baseline.sh' .github/workflows/publish-bootc.yml
    assert_failure
}

@test "both images trust the certificate the publish signs with" {
    local host
    for host in server laptop; do
        # `.crt`, not `.pem`: systemd's userspace verifier enumerates only *.crt,
        # and no cert for a runtime extension is in the kernel keyring, so a
        # policy of `root=signed` can only hold if this name is the one it reads.
        grep -qF 'infra/lib/containers/sysext-verity.pem /usr/lib/verity.d/homelab-sysext.crt' \
            "hosts/$host/Containerfile"
    done
    # A PEM, and the same one in both images: the trust anchor is one key.
    grep -qF -- 'BEGIN CERTIFICATE' infra/lib/containers/sysext-verity.pem
}

# A host whose extension carries a third-party nightly declares it by package
# name; the pair is resolved from Terra's repodata (the NEVRA is pruned, so a pin
# rots) and an unchanged night builds nothing (SDLC #1265).
@test "the publish resolves the pair and builds nothing when it is unchanged" {
    grep -qF "hashFiles(format('hosts/{0}/sysext/packages.txt', inputs.host))" "$workflow"
    grep -qF 'infra/lib/sysext/terra-pair.sh' "$workflow"
    grep -qF 'gh release download "sysext-$HOST-latest" --pattern "$HOST.nevra"' "$workflow"
    grep -qF 'cmp -s' "$workflow"
    grep -qF 'changed=false' "$workflow"
    # The compared line is the pair *and* the inputs the DDI is made of: a row, a
    # recipe fix or a host-fact edit that reaches only the extension has to move
    # it, or the image's pruned rows would never ship (SDLC #1265).
    grep -qF 'infra/lib/sysext/payload-inputs.sh --host "$HOST"' "$workflow"
    grep -qF "printf ' inputs=%s" "$workflow"
    # The build is the publish job's, and it does not start for a night the pair
    # did not move, nor for a dispatch that only resolves.
    grep -qF "needs.validate.outputs.changed != 'false'" "$workflow"
    grep -qF '!inputs.dry_run' "$workflow"
    # Only main publishes with the key; a branch dispatch is the dry run.
    grep -qF "github.ref == 'refs/heads/main'" "$workflow"
}

@test "the pair is extracted into the payload and the rows are layered over it" {
    grep -qF 'rpm-payload.sh' infra/lib/sysext/terra-pair.sh
    grep -qF -- '--payload' infra/lib/sysext/terra-pair.sh
    grep -qF 'rpmkeys --checksig' infra/lib/sysext/terra-pair.sh
    grep -qF 'cp -a -- "$work/extract/$name/opt/." "$payload/opt/"' infra/lib/sysext/terra-pair.sh
    grep -qF 'cmp -s -- "$path" "$out$dest"' infra/lib/sysext/stage.sh
}

@test "noarch payloads resolve alongside the host architecture" {
    # dnf5's --arch is a filter, not a fallback: without noarch the terminfo
    # package is invisible and the whole publish stops.
    grep -qF 'download --arch "$arch" --arch noarch' infra/lib/sysext/terra-pair.sh
    grep -qF '*.noarch' infra/lib/sysext/terra-pair.sh
    grep -qF 'download --arch="$(uname -m)" --arch=noarch' hosts/laptop/Containerfile
}

@test "Fedora-signed payloads import the release key before checksig" {
    # The table carries Fedora packages too. Terra's key alone leaves them
    # untrusted, and the publish stops on the first one.
    grep -qF 'RPM-GPG-KEY-fedora-$releasever-$(uname -m)' infra/lib/sysext/terra-pair.sh
    grep -qF 'rpm --import "$fedora_key"' infra/lib/sysext/terra-pair.sh
}

@test "the publish proves the pair against the image the host runs" {
    grep -qF '"$rootfs/usr/bin/ldd" "$file"' "$workflow"
    grep -qF '"docker://$IMAGE_REPO:latest"' "$workflow"
    # The payload's /opt tree is executable too: the 1Password app lives there.
    grep -qF 'roots=("$payload/usr")' "$workflow"
    grep -qF 'roots+=("$payload/opt")' "$workflow"
    grep -qF 'find "${roots[@]}" -type f -perm -u+x -print0' "$workflow"
}

@test "the recipe names the architecture it built for" {
    grep -qF 'ARCHITECTURE=%s' "$recipe"
    grep -qF 'x86_64) architecture=x86-64' "$recipe"
    grep -qF 'aarch64) architecture=arm64' "$recipe"
}

@test "the laptop caller owns the pair's cadence and a no-op dispatch" {
    local caller=.github/workflows/publish-laptop-sysext.yml
    grep -qF 'schedule:' "$caller"
    grep -qF 'cron: "30 0,6,12,18 * * *"' "$caller"
    grep -qF 'dry_run:' "$caller"
    grep -qF 'dry_run: ${{ inputs.dry_run || false }}' "$caller"
}

# The terminal is the extension's, not the image's: the host's pin is staged into
# the same payload the rows are layered over, and the image installs none.
@test "the publish stages the pinned zellij release into the payload" {
    grep -qF "hashFiles(format('hosts/{0}/sysext/zellij.env', inputs.host))" "$workflow"
    grep -qF 'infra/lib/sysext/zellij-payload.sh' "$workflow"
    grep -qF -- '--config "hosts/$HOST/sysext/zellij.env"' "$workflow"
    run test -s hosts/server/sysext/zellij.env
    assert_success
    run test -s hosts/laptop/sysext/zellij.env
    assert_success
}

# The 1Password app is the extension's pinned vendor RPM, not image content: the
# publish stages it into the same payload tree with the fixed helper groups the
# image's sysusers.d declares.
@test "the publish stages the pinned 1Password RPM into the payload" {
    grep -qF "hashFiles(format('hosts/{0}/sysext/1password.env', inputs.host))" "$workflow"
    grep -qF 'infra/lib/sysext/onepassword-payload.sh' "$workflow"
    grep -qF -- '--config "/repo/hosts/$HOST/sysext/1password.env"' "$workflow"
    grep -qF 'groupadd --gid 1500 onepassword' "$workflow"
    grep -qF 'groupadd --gid 1501 onepassword-mcp' "$workflow"
    grep -qF 'chrome-sandbox")" = 4755' "$workflow"
    run test -s hosts/laptop/sysext/1password.env
    assert_success
}

# Native Waterfox is a pinned tarball rather than an RPM: its step runs before
# the `ldd` discovery that searches both /usr and /opt, and the image installs
# none of it.
@test "the publish stages the pinned waterfox release before the library proof" {
    grep -qF "hashFiles(format('hosts/{0}/sysext/waterfox.env', inputs.host))" "$workflow"
    grep -qF 'infra/lib/sysext/waterfox-payload.sh' "$workflow"
    grep -qF -- '--config "hosts/$HOST/sysext/waterfox.env"' "$workflow"
    run test -s hosts/laptop/sysext/waterfox.env
    assert_success
    run test -e hosts/server/sysext/waterfox.env
    assert_failure
    local waterfox_line ldd_line
    waterfox_line=$(grep -n 'waterfox-payload.sh' "$workflow" | head -n1 | cut -d: -f1)
    ldd_line=$(grep -n "roots=(\"\$payload/usr\")" "$workflow" | head -n1 | cut -d: -f1)
    assert [ -n "$waterfox_line" ]
    assert [ -n "$ldd_line" ]
    assert [ "$waterfox_line" -lt "$ldd_line" ]
}

# The deep image (a publish per commit) is over Docker's 125-layer import cap,
# so no `docker pull` of it completes on a runner (2026-12-11). The check reads
# the image's files without importing it: skopeo copies it to a dir and the
# loader from that tree resolves the payload's binaries.
@test "the library proof reads the host image without importing it" {
    grep -qF 'skopeo copy --retry-times 2 "docker://$IMAGE_REPO:latest"' "$workflow"
    grep -qF 'ldconfig" -r "$rootfs"' "$workflow"
    run grep -qF 'docker pull -q "$IMAGE_REPO:latest"' "$workflow"
    assert_failure
    run grep -qF 'docker run --rm \' "$workflow"
    assert_failure
}

# A bind of one file under /usr/share is fatal to the container when the path is
# absent (Podman refuses the mount), and the font payload is optional to the
# unit: a host whose extension predates it must still start the browser. The
# RPM's own fontconfig snippets do the aliasing, so no file bind is needed.
@test "the browser mounts only the font directory the extension guarantees" {
    local quadlet=apps/materia/components/agent/browser.container
    run grep -E '^Volume=/usr/share/' "$quadlet"
    assert_success
    assert_output "Volume=/usr/share/fonts/google-noto-sans-cjk-vf-fonts:/usr/share/fonts/google-noto-sans-cjk-vf-fonts:ro"
    run test -e hosts/server/rootfs/usr/share/fontconfig/conf.avail/60-browser-cjk.conf
    assert_failure
}

# A Quadlet is authored under units/ and reaches /usr through a payload row, so
# the manifest's source files are inputs to the extension too: without them a
# unit fix hashes equal to the release already published and the build never
# starts (2026-12-11).
@test "the input digest covers the files the manifest's rows name" {
    local script=infra/lib/sysext/payload-inputs.sh
    run grep -qF 'while IFS=$'"'"'\t'"'"' read -r source _dest; do' "$script"
    assert_success
    run grep -qF 'payload_rows "hosts/$host/sysext/payload.tsv"' "$script"
    assert_success
    run grep -qF 'source infra/lib/shell/payload.bash' "$script"
    assert_success
    # A host whose manifest names a file is a host whose digest changes with it:
    # the authored unit is a real row, so the script must read it.
    local repo
    repo=$(mktemp -d)
    mkdir -p "$repo/infra/lib/sysext" "$repo/infra/lib/shell" "$repo/infra/lib/hosts.d" \
        "$repo/hosts/server/sysext" "$repo/hosts/server/units/quadlet" \
        "$repo/.github/workflows"
    cp infra/lib/shell/*.bash "$repo/infra/lib/shell/"
    cp "$script" "$repo/infra/lib/sysext/"
    printf 'x\n' >"$repo/infra/lib/hosts.d/server.env"
    : >"$repo/.github/workflows/publish-sysext.yml"
    : >"$repo/.github/workflows/publish-server-sysext.yml"
    printf '# a\n' >"$repo/hosts/server/units/quadlet/browser.container"
    printf 'hosts/server/units/quadlet/browser.container\t/usr/share/containers/systemd/browser.container\n' \
        >"$repo/hosts/server/sysext/payload.tsv"
    local first
    first=$(cd "$repo" && bash infra/lib/sysext/payload-inputs.sh --host server)
    printf '# b\n' >"$repo/hosts/server/units/quadlet/browser.container"
    run bash -c "cd '$repo' && bash infra/lib/sysext/payload-inputs.sh --host server"
    assert_success
    [ "$output" != "$first" ]
    rm -rf "$repo"
}
