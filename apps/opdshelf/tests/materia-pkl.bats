#!/usr/bin/env bats
# bats file_tags=materia
# apps/opdshelf/opdshelf.pkl is the one source for OPDShelf's image, network,
# port, storage, secret and backup metadata. These run the Pkl tests, prove the
# committed Materia repository at apps/materia is its output, and hand the
# generated units to the tools the host would use.
#
#   bats apps/opdshelf/tests/materia-pkl.bats
#
# pkl, resticprofile and systemd-analyze are not host tools; a host without one
# reports a skip that names it, and CI installs all three.
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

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

@test "render preserves the committed secrets overlay" {
    command -v pkl >/dev/null 2>&1 ||
        skip "pkl is not on PATH (mise installs it; CI installs the pinned binary)"
    local out=$BATS_TEST_TMPDIR/rendered
    mkdir -p "$out/secrets"
    printf 'ciphertext\n' >"$out/secrets/vault.yml"
    run "$repo_root/apps/render.sh" "$out"
    assert_success
    assert [ -f "$out/secrets/vault.yml" ]
    assert_equal "$(cat "$out/secrets/vault.yml")" "ciphertext"
}
@test "the rendered repository is a complete Materia layout" {
    assert [ -f "$materia/MANIFEST.toml" ]
    assert [ -f "$materia/components/opdshelf/MANIFEST.toml" ]
    assert [ -f "$materia/components/opdshelf/opdshelf.container" ]
    assert [ -f "$materia/components/opdshelf/opdshelf.network" ]
    assert [ -f "$materia/components/opdshelf/profiles.toml" ]
    grep -qF 'Image=docker.io/koalilla/opds-server:latest' \
        "$materia/components/opdshelf/opdshelf.container"
    grep -qF 'PublishPort=127.0.0.1:8083:8083' \
        "$materia/components/opdshelf/opdshelf.container"
    grep -qF 'NetworkDeleteOnStop=true' \
        "$materia/components/opdshelf/opdshelf.network"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
        "$materia/components/opdshelf"/*.service \
        "$materia/components/opdshelf"/*.timer \
        "$repo_root/hosts/server/units/systemd/materia-update.service" \
        "$repo_root/hosts/server/units/systemd/materia-update.timer"
    assert_success
}

@test "resticprofile renders the generated profiles" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/opdshelf/profiles.toml" profiles
    assert_success
    assert_output --partial "books-ssd"
    assert_output --partial "books-hdd"
    assert_output --partial "books-r2"

    run resticprofile --config "$materia/components/opdshelf/profiles.toml" \
        --name books-ssd show
    assert_success
    assert_output --partial "repository:"
    assert_output --partial "/raw/books"
    assert_output --partial "/state/opdshelf"
    assert_output --partial "unit:books"
    assert_output --partial "read-data-subset:  1/30"
}

@test "the controller and resticprofile backup images are allowed by the host policy" {
    for image in ghcr.io/stryan/materia docker.io/creativeprojects/resticprofile; do
        run jq -r --arg image "$image" '.[$image][0].type' \
            "$repo_root/infra/lib/containers/policy.d/server.json"
        assert_success
        assert_output "insecureAcceptAnything"
    done
}

# The extension's static copies are retired, so the component is the only
# source. Leaving a payload row behind would re-expose the old unit when the
# component is removed: the /etc copy only shadows /usr by basename.
@test "the static copy is retired and the component is the only source" {
    refute [ -e "$repo_root/hosts/server/units/quadlet/opdshelf.container" ]
    refute [ -e "$repo_root/hosts/server/units/quadlet/opdshelf.network" ]
    run grep -qF 'hosts/server/units/quadlet/opdshelf.container' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
    run grep -qF 'hosts/server/units/quadlet/opdshelf.network' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
    for name in opdshelf.container opdshelf.network; do
        assert [ -f "$materia/components/opdshelf/$name" ]
        # The basename is the Quadlet unit name, not the path it came from.
        assert [ "$(basename "$materia/components/opdshelf/$name")" = "$name" ]
    done
}

@test "the Materia unit reads the monorepo's committed state over Git" {
    unit=$repo_root/hosts/server/units/systemd/materia-update.service
    assert [ -f "$unit" ]
    grep -qF 'MATERIA_SOURCE__KIND=git' "$unit"
    grep -qF 'MATERIA_SOURCE__URL=https://github.com/smores56/homelab' "$unit"
    grep -qF 'MATERIA_SOURCE_SUBPATH=apps/materia' "$unit"
    grep -qF 'MATERIA_HOSTNAME=smortress' "$unit"
    grep -qF 'MATERIA_ROLLBACK__KIND=service' "$unit"
    grep -qF -- '--env MATERIA_ATTRIBUTES=sops' "$unit"
    grep -qF -- '--env MATERIA_SOPS__BASE_DIR=secrets' "$unit"
    grep -qF -- '--env MATERIA_SOPS__VAULTS=vault.yml' "$unit"
    grep -qF -- '--env SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt' "$unit"
    grep -qF -- '--env MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts' "$unit"
    grep -qF -- '--volume /var/lib/homelab/age:/run/materia-age:ro' "$unit"
    grep -qF 'OnFailure=deploy-page@%n.service' "$unit"
    grep -qF 'Requires=podman.socket' "$unit"
    grep -qF 'podman.socket' "$repo_root/hosts/server/Containerfile"
    grep -qF 'StateDirectory=materia' "$unit"
    grep -qF 'StateDirectoryMode=0700' "$unit"
    grep -qF 'ConfigurationDirectory=materia' "$unit"
    grep -qF 'ConfigurationDirectoryMode=0700' "$unit"
    grep -qF 'ExecStartPre=/usr/bin/install -d -m 0755 /etc/containers/systemd' "$unit"
    grep -qF -- '--volume /var/lib/materia:/var/lib/materia' "$unit"
    # The clone and the rollback revision survive a failed run.
    grep -qF -- '--volume /etc/containers/systemd:/etc/containers/systemd' "$unit"
    # The unit's host and the generated manifest's host are one name.
    host=$(sed -n 's/.*--env MATERIA_HOSTNAME=\([^ ]*\).*/\1/p' "$unit")
    assert [ -n "$host" ]
    grep -qF "[Hosts.$host]" "$materia/MANIFEST.toml"
}

@test "the Materia timer is image-owned and enabled" {
    timer=$repo_root/hosts/server/units/systemd/materia-update.timer
    assert [ -f "$timer" ]
    grep -qF 'Persistent=true' "$timer"
    grep -qE '^materia-update\.timer[[:space:]]+#' \
        "$repo_root/hosts/server/boot-units.list"
    grep -qF 'materia-update.timer' "$repo_root/hosts/server/Containerfile"
    # It is not a greenboot prerequisite: a failed first sync must page, not
    # roll the boot digest back.
    for unit in materia-update.service materia-update.timer; do
        if grep -qF "$unit" \
            "$repo_root/hosts/server/rootfs/usr/share/homelab/deploy-units.txt"; then
            fail "$unit is in deploy-units.txt"
        fi
    done
}
