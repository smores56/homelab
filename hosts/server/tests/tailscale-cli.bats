#!/usr/bin/env bats
# bats file_tags=core
# The tailscale CLI wrapper (SDLC #1299, T14).
#
# The CLI is the base image's, at /usr/bin/tailscale -- the same stream binary as
# the tailscaled every unit runs, so a stream bump moves the two together.
# apps/materia/components/host-jobs/tailscale-cli.sh is the transparent stand-in the reconciler
# calls, and what this suite proves is that it execs that binary with the caller's
# argv: no container, no image, no entrypoint, arguments verbatim, stdout/stderr
# and exit status unchanged.
#
# Both programs and the unit that runs them ride the extension (SDLC #1241), so
# what the Containerfile installs is not what a boot runs: the delivery test below
# reads the payload table, and the image's own copies are pruned back out.
#
#   bats hosts/server/tests/tailscale-cli.bats
load ../../../tests/helpers

script=apps/materia/components/host-jobs/tailscale-cli.sh
cli=/usr/bin/tailscale

setup() {
    tmp=$BATS_TEST_TMPDIR
    log=$tmp/cli.log
    # The wrapper's one statement, with the binary it execs swapped for a stub:
    # the argv shape, the streams and the exit status under test are the file's,
    # only the binary is this one. The path is read out of the file, so a wrapper
    # that stops naming the CLI fails here instead of passing on a stale copy.
    sed "s#^exec $cli #exec $tmp/cli #" "$script" >"$tmp/wrapper"
    grep -qxF "exec $tmp/cli \"\$@\"" "$tmp/wrapper" ||
        fail "$script no longer execs $cli with the caller's arguments"
    cat >"$tmp/cli" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_LOG"
if [[ -n ${FAKE_STDOUT:-} ]]; then
    printf '%s\n' "$FAKE_STDOUT"
fi
if [[ -n ${FAKE_STDERR:-} ]]; then
    printf '%s\n' "$FAKE_STDERR" >&2
fi
exit "${FAKE_EXIT:-0}"
STUB
    chmod 0755 "$tmp/cli" "$tmp/wrapper"
    export FAKE_LOG=$log
}

@test "the wrapper execs the CLI the base image ships" {
    run grep -qxF "exec $cli \"\$@\"" "$script"
    assert_success
}

# One binary, one path: the CLI a Serve declaration runs is the CLI every other
# unit on the host runs, so the CLI and its daemon cannot drift apart.
@test "the CLI is the binary the daemons' units run" {
    local unit=hosts/server/units/systemd/tailscale-ssh-off.service
    run grep -oE '^ExecStart=[^ ]+' "$unit"
    assert_success
    assert_equal "${output#ExecStart=}" "$cli"
}

@test "the wrapper runs no container" {
    run grep -nE 'podman|--entrypoint|TAILSCALE_IMAGE|--volume|--cap-drop|--security-opt|@sha256:' "$script"
    assert_failure
}

@test "the arguments reach the CLI verbatim" {
    run "$tmp/wrapper" serve --bg --https=443 --set-path=/wallpapers /srv/wallpapers
    assert_success
    assert_equal "$(cat "$log")" "serve --bg --https=443 --set-path=/wallpapers /srv/wallpapers"
}

@test "a call with no argument still runs the CLI with none" {
    run "$tmp/wrapper"
    assert_success
    assert_equal "$(cat "$log")" ""
}

@test "the CLI's stdout and stderr are the caller's" {
    export FAKE_STDOUT='100.64.0.1 smortress'
    export FAKE_STDERR='no serve config'
    run "$tmp/wrapper" serve status
    assert_success
    assert_line --partial '100.64.0.1 smortress'
    assert_line --partial 'no serve config'
}

@test "a non-zero exit from the CLI is the wrapper's exit status" {
    export FAKE_EXIT=7
    run "$tmp/wrapper" serve status --json
    assert_failure 7
}

# The component installs the helper as a Materia script under its resource
# name, so the reconciler's default has to be that same `tailscale-cli.sh`
# path: a path neither the merge nor the image puts there is every Serve
# declaration failing on an unavailable CLI.
@test "the reconciler's default bin is the name the component installs" {
    name=${script##*/}
    run grep -F "TAILSCALE_BIN:-/var/lib/materia/scripts/$name" \
        apps/materia/components/host-jobs/tailscale-serve.sh
    assert_success
}

# The host-jobs component installs the wrapper, the reconciler and the unit as
# Materia resources; the old extension payload rows and tmpfiles link are gone.
@test "the host-jobs component ships the wrapper, the reconciler and their unit" {
    local file
    for file in tailscale-cli.sh tailscale-serve.sh tailscale-serve.service; do
        if [[ ! -f apps/materia/components/host-jobs/$file ]]; then
            fail "host-jobs component is missing $file"
        fi
    done
    grep -qF 'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]' \
        apps/materia/components/host-jobs/MANIFEST.toml
    grep -qF 'Service = "tailscale-serve.service"' \
        apps/materia/components/host-jobs/MANIFEST.toml
    grep -qxF 'ExecStart=/var/lib/materia/scripts/tailscale-serve.sh' \
        apps/materia/components/host-jobs/tailscale-serve.service

    for dest in /usr/libexec/tailscale-cli /usr/libexec/tailscale-serve \
        /usr/lib/systemd/system/tailscale-serve.service; do
        run grep -qF -- "$dest" hosts/server/sysext/payload.tsv
        assert_failure
    done
    for source in hosts/server/scripts/tailscale-cli.sh hosts/server/scripts/tailscale-serve.sh; do
        run grep -qF "$source" hosts/server/Containerfile
        assert_failure
    done
    run grep -qwF 'tailscale-serve.service' hosts/server/Containerfile
    assert_failure
    run grep -qF 'tailscale-serve.service' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
    assert_failure
}
