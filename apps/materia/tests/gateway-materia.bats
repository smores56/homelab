#!/usr/bin/env bats
# bats file_tags=materia
# apps/materia/components/gateway is the hand-maintained native Materia source
# for the edge's component: the Caddyfile, static site, caddy-apply program and
# the copyparty and recovery units. These assert the committed component the
# controller ships.
#
#   bats apps/materia/tests/gateway-materia.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

@test "the gateway component has its resources and is assigned to smoresnet" {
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
