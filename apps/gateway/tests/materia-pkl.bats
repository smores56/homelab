#!/usr/bin/env bats
# bats file_tags=materia
# apps/gateway/gateway.pkl is the one source for the edge's generated Materia
# component: the Caddyfile, static site, caddy-apply program and the copyparty
# and recovery units. These run the Pkl tests, prove the committed repository at
# apps/materia is its output, and assert the component the controller ships.
#
#   bats apps/gateway/tests/materia-pkl.bats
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

@test "the rendered repository has the gateway component and assigns it to smoresnet" {
    assert [ -f "$materia/components/gateway/MANIFEST.toml" ]
    assert [ -f "$materia/components/gateway/Caddyfile" ]
    assert [ -f "$materia/components/gateway/caddy-apply.sh" ]
    assert [ -f "$materia/components/gateway/caddy-apply.service" ]
    assert [ -f "$materia/components/gateway/copyparty.service" ]
    assert [ -f "$materia/components/gateway/recovery.service" ]
    for file in index.html style.css favicon.ico collage.jpg collage-small.jpg fonts/work-sans-latin.woff2; do
        assert [ -f "$materia/components/gateway/site/$file" ]
    done
    grep -qF '[Hosts.smoresnet]' "$materia/MANIFEST.toml"
    grep -qF 'Components = ["gateway"]' "$materia/MANIFEST.toml"
}

@test "the gateway manifest installs the script and owns the component units" {
    manifest=$materia/components/gateway/MANIFEST.toml
    grep -qF 'Scripts = ["caddy-apply.sh"]' "$manifest"
    grep -qF 'Service = "copyparty.service"' "$manifest"
    grep -qF 'Service = "recovery.service"' "$manifest"
    grep -qF 'Service = "caddy-apply.service"' "$manifest"
    grep -qF 'State = "lazy"' "$manifest"
    grep -qF 'Disabled = true' "$manifest"
    grep -qF 'Oneshot = true' "$manifest"
    grep -qF '"Caddyfile"' "$manifest"
    grep -qF '"site/fonts/work-sans-latin.woff2"' "$manifest"
}
