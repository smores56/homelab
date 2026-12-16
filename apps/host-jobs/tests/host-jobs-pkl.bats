#!/usr/bin/env bats
# bats file_tags=materia
# apps/host-jobs/host-jobs.pkl is the one source for the operator host jobs and
# the tailnet reconciler: GitHub capture, state and home snapshots, the Serve
# reconciler and CLI wrapper. These run the Pkl tests, prove the committed
# Materia repository is its output, and hold the retired static copies out of
# the tree.
#
#   bats apps/host-jobs/tests/host-jobs-pkl.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/host-jobs

@test "the Pkl model passes its facts and pinned examples" {
    command -v pkl >/dev/null 2>&1 ||
        skip "pkl is not on PATH (mise installs it; CI installs the pinned binary)"
    run bash -c 'cd "$1" && pkl test' _ "$repo_root/apps"
    assert_success
    assert_output --partial "100.0% tests pass"
}

@test "the committed Materia repository is the rendered tree" {
    command -v pkl >/dev/null 2>&1 ||
        skip "pkl is not on PATH (mise installs it; CI installs the pinned binary)"
    run "$repo_root/apps/render.sh" --check
    assert_success
    assert_output --partial "matches apps/materia.pkl"
}

@test "the rendered repository has the host-jobs component and its resources" {
    for file in MANIFEST.toml github-capture.sh github-capture.service github-capture.timer \
        state-snapshot.sh state-snapshot.service state-snapshot.timer \
        home-state-snapshot.sh home-state-snapshot.service home-state-snapshot.timer \
        tailscale-serve.sh tailscale-serve.service tailscale-cli.sh; do
        assert [ -f "$component/$file" ]
    done
    grep -qF 'Secrets = ["agent-github-token"]' "$component/MANIFEST.toml"
    grep -qF 'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]' \
        "$component/MANIFEST.toml"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs"]' \
        "$materia/MANIFEST.toml"
}

@test "the units run Materia scripts and the capture uses the Podman secret" {
    grep -qxF 'ExecStart=/var/lib/materia/scripts/github-capture.sh' "$component/github-capture.service"
    grep -qxF 'ExecStart=/var/lib/materia/scripts/state-snapshot.sh' "$component/state-snapshot.service"
    grep -qxF 'ExecStart=/var/lib/materia/scripts/home-state-snapshot.sh' \
        "$component/home-state-snapshot.service"
    grep -qxF 'ExecStart=/var/lib/materia/scripts/tailscale-serve.sh' "$component/tailscale-serve.service"
    refute grep -qE 'LoadCredential|sops-decrypt|RuntimeDirectory' "$component/github-capture.service"
    grep -qF 'materia-agent-github-token' "$component/github-capture.sh"
    grep -qF 'secret inspect --showsecret' "$component/github-capture.sh"
    grep -qF 'target=$token_file' "$component/github-capture.sh"
    grep -qF 'CREDENTIALS_DIRECTORY="$token_dir"' "$component/github-capture.sh"
    grep -qF '/usr/libexec/storage-layout' "$component/home-state-snapshot.sh"
    grep -qF 'exec /usr/bin/tailscale "$@"' "$component/tailscale-cli.sh"
    grep -qF 'tailscale_bin=${TAILSCALE_BIN:-/var/lib/materia/scripts/tailscale-cli.sh}' \
        "$component/tailscale-serve.sh"
}

@test "the GitHub token is absent from the boot manifest" {
    run grep -qE '^agent-github-token\.yaml[[:space:]]' \
        "$repo_root/hosts/server/rootfs/usr/share/homelab/secrets.manifest"
    assert_failure
}

@test "the user OpenCode updater runs the Materia script" {
    grep -qxF 'ExecStart=-/var/lib/materia/scripts/agent-opencode-update.sh %h/.opencode/bin/opencode %h/.config/containers/systemd/agent-coding.container' \
        "$repo_root/hosts/server/rootfs/usr/lib/systemd/user/opencode-update.service"
}

@test "the static host-job and tailnet copies are retired" {
    for path in hosts/server/scripts/github-capture.sh \
        hosts/server/scripts/state-snapshot.sh \
        hosts/server/scripts/home-state-snapshot.sh \
        hosts/server/scripts/tailscale-serve.sh \
        hosts/server/scripts/tailscale-cli.sh \
        hosts/server/units/systemd/github-capture.service \
        hosts/server/units/systemd/github-capture.timer \
        hosts/server/units/systemd/state-snapshot.service \
        hosts/server/units/systemd/state-snapshot.timer \
        hosts/server/units/systemd/home-state-snapshot.service \
        hosts/server/units/systemd/home-state-snapshot.timer \
        hosts/server/units/systemd/tailscale-serve.service; do
        refute [ -e "$repo_root/$path" ]
    done
    run grep -qE 'github-capture|state-snapshot|home-state-snapshot|tailscale-serve|tailscale-cli' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
}
