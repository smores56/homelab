#!/usr/bin/env bats
# bats file_tags=core
# The tailscale CLI wrapper (SDLC #1241, T7).
#
# `tailscale` is no longer a base binary: hosts/server/scripts/tailscale-cli.sh
# runs the pinned signed mirror with the host's argv and gets out of the way. The
# reconciler makes many calls through it, so what this suite proves is that the
# handoff is transparent -- the image and its entrypoint, the socket and the
# wallpaper mount, host networking, the hardening flags, arguments verbatim,
# stdout/stderr and exit status unchanged -- and that a host with no image fails
# instead of pulling a tag.
#
# Both programs and the unit that runs them ride the extension (SDLC #1241), so
# what the Containerfile installs is not what a boot runs: the delivery test below
# reads the payload table, and the image's own copies are pruned back out.
#
#   bats tests/core/tailscale-cli.bats
load ../helpers

script=hosts/server/scripts/tailscale-cli.sh
digest=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
image=ghcr.io/smores56/homelab-platform/tailscale@sha256:$digest
# The fixed flags every call carries, in the order the wrapper builds them.
fixed="run --rm --read-only --security-opt label=disable --cap-drop=all --security-opt no-new-privileges --network host --volume /var/run/tailscale:/var/run/tailscale --volume /srv/wallpapers:/srv/wallpapers:ro --entrypoint /usr/local/bin/tailscale $image"

setup() {
    tmp=$BATS_TEST_TMPDIR
    log=$tmp/podman.log
    mkdir -p "$tmp/bin"
    # One line per invocation: `podman ` and the argv joined by spaces. A single
    # write, so two concurrent calls cannot interleave their records.
    cat >"$tmp/bin/podman" <<'STUB'
#!/usr/bin/env bash
printf 'podman %s\n' "$*" >>"$FAKE_LOG"
if [[ -n ${FAKE_STDOUT:-} ]]; then
    printf '%s\n' "$FAKE_STDOUT"
fi
if [[ -n ${FAKE_STDERR:-} ]]; then
    printf '%s\n' "$FAKE_STDERR" >&2
fi
exit "${FAKE_EXIT:-0}"
STUB
    chmod 0755 "$tmp/bin/podman"
    export FAKE_LOG=$log
    export PODMAN_BIN=$tmp/bin/podman
    export TAILSCALE_IMAGE=$image
}

@test "the CLI runs from the pinned image behind the hardening flags" {
    run "$script" serve status --json
    assert_success
    assert_equal "$(cat "$log")" "podman $fixed serve status --json"
}

@test "the arguments reach the CLI verbatim" {
    run "$script" serve --bg --https=443 --set-path=/wallpapers /srv/wallpapers
    assert_success
    assert_equal "$(cat "$log")" \
        "podman $fixed serve --bg --https=443 --set-path=/wallpapers /srv/wallpapers"
}

@test "a call with no argument still runs the CLI with none" {
    run "$script"
    assert_success
    assert_equal "$(cat "$log")" "podman $fixed"
}

@test "the CLI's stdout and stderr are the caller's" {
    export FAKE_STDOUT='100.64.0.1 smortress'
    export FAKE_STDERR='no serve config'
    run "$script" serve status
    assert_success
    assert_line --partial '100.64.0.1 smortress'
    assert_line --partial 'no serve config'
}

@test "a non-zero exit from the CLI is the wrapper's exit status" {
    export FAKE_EXIT=7
    run "$script" serve status --json
    assert_failure 7
}

@test "an unset TAILSCALE_IMAGE fails closed and starts no container" {
    unset TAILSCALE_IMAGE
    run "$script" serve status
    assert_failure 1
    assert_output --partial 'TAILSCALE_IMAGE is not set'
    [[ ! -e $log ]]
}

# The extension installs a staged helper under the name it already has without
# the `.sh`, so the reconciler's default has to be that name: a path neither the
# merge nor the image puts there is every Serve declaration failing on an
# unavailable CLI.
@test "the reconciler's default bin is the name the extension installs" {
    name=${script##*/}
    name=${name%.sh}
    run grep -F "TAILSCALE_BIN:-/usr/libexec/$name" hosts/server/scripts/tailscale-serve.sh
    assert_success
}

# The delivery moved with the reconciler (SDLC #1241). The image prunes its own
# copy of the two programs back out and cannot enable a unit it no longer ships,
# so the payload table is the only statement that they reach a boot at all, and
# the unit starts from the tmpfiles symlink its own [Install] section names.
@test "the extension ships the wrapper, the reconciler and their unit" {
    for dest in /usr/libexec/tailscale-cli /usr/libexec/tailscale-serve \
        /usr/lib/systemd/system/smortress-tailscale-serve.service; do
        if ! awk -F'\t' '!/^[[:space:]]*(#|$)/ { print $2 }' hosts/server/sysext/payload.tsv |
            grep -qxF -- "$dest"; then
            fail "hosts/server/sysext/payload.tsv does not ship $dest"
        fi
    done

    for source in hosts/server/scripts/tailscale-cli.sh hosts/server/scripts/tailscale-serve.sh; do
        run grep -qF "$source" hosts/server/Containerfile
        assert_failure
    done
    run grep -qwF 'smortress-tailscale-serve.service' hosts/server/Containerfile
    assert_failure

    local target unit
    unit=smortress-tailscale-serve.service
    target=$(sed -n 's/^WantedBy=//p' "hosts/server/units/systemd/$unit")
    run grep -qxF "L /etc/systemd/system/$target.wants/$unit - - - - /usr/lib/systemd/system/$unit" \
        hosts/server/rootfs/etc/tmpfiles.d/smortress.conf
    assert_success
}

# No --name: podman names each run itself, and the reconciler's calls may overlap
# with another unit's. A fixed name would be a collision, so the wrapper must not
# carry one, and two concurrent calls must both reach their own container.
@test "concurrent invocations name no container and both run" {
    "$script" status &
    first=$!
    "$script" serve status --json &
    second=$!
    wait "$first" "$second"
    assert_equal "$(wc -l <"$log")" 2
    refute grep -q -- '--name' "$log"
}
