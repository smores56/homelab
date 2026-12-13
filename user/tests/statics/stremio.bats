#!/usr/bin/env bats
# The Stremio quadlet: its build is a want, its image comes from a pinned vendor
# digest, and its state lives in a volume.
load ../helpers

unit=$dotfiles_root/desktop-linux/.config/containers/systemd/stremio-server.container
containerfile=$dotfiles_root/desktop-linux/.config/containers/systemd/Containerfile

# A hard Requires on the build would keep the server down whenever a rebuild
# fails, even with a usable image still tagged locally.
@test "the Stremio quadlet wants its build, pins its image, and keeps state in a volume" {
    run grep -qE '^Wants=.* stremio-server-build\.service' "$unit"
    assert_success
    run grep -q '^Requires=' "$unit"
    assert_failure
    run grep -q 'docker.io/stremio/server@sha256:' "$containerfile"
    assert_success
    run sh -c 'grep -qF "\"-fps_mode\"," "$1" && grep -qF "\"-bsf:v\"," "$1"' sh "$containerfile"
    assert_success
    run grep -qx 'Volume=stremio-state.volume:/root/.stremio-server' "$unit"
    assert_success
}
