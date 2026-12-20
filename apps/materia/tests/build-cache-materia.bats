#!/usr/bin/env bats
# bats file_tags=materia
# apps/materia/components/build-cache is the hand-maintained native Materia
# source for the local mise remote build cache: the digest-pinned mbx-cache
# server, its dedicated PostgreSQL metadata container, network, OIDC provider
# config and scheduled metadata sweep. These assert the committed component
# without relying on a container runtime.
#
#   bats apps/materia/tests/build-cache-materia.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/build-cache
mbx_image=ghcr.io/jdx/mbx-cache@sha256:752475a5f46a9f15c56b11c376b1a78907f5daaaf8d202cc5ccaf7f090ba81f7
mbx_container=$component/build-cache.container
db_container=$component/build-cache-db.container
sweep_service=$component/build-cache-sweep.service
sweep_timer=$component/build-cache-sweep.timer
oidc_config=$component/oidc-providers.json

@test "the build-cache component has its resources and is assigned to smortress" {
    for file in MANIFEST.toml build-cache.container build-cache-db.container \
        build-cache.network oidc-providers.json build-cache-sweep.service \
        build-cache-sweep.timer; do
        assert [ -f "$component/$file" ]
    done
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "build-cache"]' \
        "$materia/MANIFEST.toml"
    grep -qF 'Secrets = ["build-cache-db-password", "build-cache-database-url"]' \
        "$component/MANIFEST.toml"
    grep -qF 'Scripts = []' "$component/MANIFEST.toml"
    grep -qF 'Service = "build-cache.service"' "$component/MANIFEST.toml"
    grep -qF 'Service = "build-cache-db.service"' "$component/MANIFEST.toml"
    grep -qF 'Service = "build-cache-network.service"' "$component/MANIFEST.toml"
    grep -qF 'RestartedBy = ["build-cache.container", "build-cache.network", "oidc-providers.json"]' \
        "$component/MANIFEST.toml"
    grep -qF 'Service = "build-cache-sweep.service"' "$component/MANIFEST.toml"
    grep -qF 'Oneshot = true' "$component/MANIFEST.toml"
    grep -qF 'Service = "build-cache-sweep.timer"' "$component/MANIFEST.toml"
}

@test "mbx-cache uses the digest-pinned image and nonroot filesystem storage" {
    grep -qxF "Image=$mbx_image" "$mbx_container"
    refute grep -qE '^AutoUpdate=' "$mbx_container"
    grep -qxF 'ContainerName=build-cache' "$mbx_container"
    grep -qxF 'Network=build-cache.network' "$mbx_container"
    grep -qxF 'User=65532:65532' "$mbx_container"
    grep -qxF 'Exec=--storage filesystem --data-dir /var/lib/mbx-cache --listen 0.0.0.0:8080' \
        "$mbx_container"
    grep -qxF 'PublishPort=127.0.0.1:18080:8080' "$mbx_container"
    grep -qxF 'Volume=/var/lib/cache/mbx-cache:/var/lib/mbx-cache:z' "$mbx_container"
    grep -qxF 'Volume=/var/lib/materia/components/build-cache/oidc-providers.json:/etc/oidc-providers.json:ro' \
        "$mbx_container"
    grep -qxF 'Secret=materia-build-cache-database-url,type=env,target=MBX_CACHE_DATABASE_URL' \
        "$mbx_container"
    grep -qxF 'ReadOnly=true' "$mbx_container"
    grep -qxF 'NoNewPrivileges=true' "$mbx_container"
    grep -qxF 'DropCapability=ALL' "$mbx_container"
    grep -qE '^Requires=.*zfs-ready@cache\.service' "$mbx_container"
    grep -qE '^After=.*zfs-ready@cache\.service.*build-cache-db\.service' "$mbx_container"
    refute grep -qE '^EnvironmentFile=|postgres://' "$mbx_container"
    refute grep -qE '^Environment=.*(MBX_CACHE_DATABASE_URL|MBX_CACHE_TOKENS_JSON|MBX_CACHE_ALLOW_ANONYMOUS|MBX_CACHE_ANONYMOUS_READ_NAMESPACES_JSON)=' \
        "$mbx_container"
}

@test "the OIDC provider config is deny-by-default with protected-branch writes" {
    run jq -e '
        length == 1 and
        .[0].issuer == "https://token.actions.githubusercontent.com" and
        .[0].audiences == ["https://cache.sammohr.dev"] and
        .[0].jwks_refresh_seconds > 0 and
        .[0].clock_skew_seconds >= 0 and
        (.[0].rules | length == 2) and
        .[0].rules[0].claims == {"repository": "smores56/homelab", "repository_owner_id": "22140449"} and
        .[0].rules[0].read == ["smores56/homelab"] and
        .[0].rules[0].write == [] and
        .[0].rules[1].claims == {"repository": "smores56/homelab", "repository_owner_id": "22140449", "event_name": "push", "ref_type": "branch", "ref": "refs/heads/main"} and
        .[0].rules[1].read == ["smores56/homelab"] and
        .[0].rules[1].write == ["smores56/homelab"]
    ' "$oidc_config"
    assert_success
    run python3 - "$mbx_container" "$oidc_config" <<'PY'
import json, re, sys
from pathlib import Path

container = Path(sys.argv[1]).read_text(encoding="utf-8")
config = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
match = re.search(
    r"^Environment='MBX_CACHE_OIDC_PROVIDERS_JSON=(.*)'$", container, re.MULTILINE
)
if match is None or json.loads(match.group(1)) != config:
    sys.exit(1)
PY
    assert_success
}

@test "the dedicated PostgreSQL metadata container keeps data on the cache dataset" {
    grep -qxF 'Image=docker.io/library/postgres:17' "$db_container"
    grep -qxF 'AutoUpdate=registry' "$db_container"
    grep -qxF 'ContainerName=build-cache-db' "$db_container"
    grep -qxF 'Network=build-cache.network' "$db_container"
    grep -qxF 'User=65532:65532' "$db_container"
    grep -qxF 'Secret=materia-build-cache-db-password,type=mount,target=/run/secrets/build-cache-db-password,uid=65532,gid=65532,mode=0400' \
        "$db_container"
    grep -qxF 'Environment=POSTGRES_USER=mbx' "$db_container"
    grep -qxF 'Environment=POSTGRES_DB=mbx_cache' "$db_container"
    grep -qxF 'Environment=POSTGRES_PASSWORD_FILE=/run/secrets/build-cache-db-password' \
        "$db_container"
    grep -qxF 'Environment=PGDATA=/var/lib/postgresql/data/pgdata' "$db_container"
    grep -qxF 'Volume=/var/lib/cache/mbx-cache:/var/lib/postgresql/data:z' "$db_container"
    grep -qxF 'ReadOnly=true' "$db_container"
    grep -qxF 'NoNewPrivileges=true' "$db_container"
    grep -qxF 'DropCapability=ALL' "$db_container"
    refute grep -qE '^AddCapability=' "$db_container"
    grep -qxF 'Tmpfs=/run/secrets:rw,nosuid,nodev,mode=0755' "$db_container"
    grep -qE '^Requires=.*zfs-ready@cache\.service' "$db_container"
    refute grep -qE '^Environment=POSTGRES_PASSWORD=|^EnvironmentFile=|postgres://' \
        "$db_container"
}

@test "the network, sweep unit and timer encode the cleanup policy" {
    network=$component/build-cache.network
    grep -qxF 'NetworkName=build-cache' "$network"
    grep -qxF 'NetworkDeleteOnStop=true' "$network"
    grep -qE '^Requires=.*zfs-ready@cache\.service.*build-cache-db\.service' \
        "$sweep_service"
    grep -qE '^After=.*build-cache-db\.service.*build-cache-network\.service' \
        "$sweep_service"
    grep -qxF 'ExecStartPre=/usr/bin/systemd-tmpfiles --clean --prefix=/var/lib/cache/mbx-cache' \
        "$sweep_service"
    grep -qF 'podman run --rm --network=build-cache' "$sweep_service"
    grep -qF -- '--secret materia-build-cache-database-url,type=env,target=MBX_CACHE_DATABASE_URL' \
        "$sweep_service"
    grep -qF -- '--entrypoint=/usr/local/bin/mbx-cache' "$sweep_service"
    grep -qF "$mbx_image" "$sweep_service"
    grep -qF -- '--sweep-metadata-older-than-days 35' "$sweep_service"
    refute grep -qE '^EnvironmentFile=|postgres://' "$sweep_service"
    grep -qxF 'OnCalendar=*-*-* 04:30:00' "$sweep_timer"
    grep -qxF 'Persistent=true' "$sweep_timer"
    grep -qxF 'RandomizedDelaySec=15m' "$sweep_timer"
    grep -qxF 'Unit=build-cache-sweep.service' "$sweep_timer"
    grep -qxF 'WantedBy=timers.target' "$sweep_timer"
}

@test "the build-cache images are table references with exact policy entries" {
    local image
    for container in "$mbx_container" "$db_container"; do
        image=$(sed -n 's/^Image=//p' "$container")
        run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli quadlet-images app-image-matches "$image"
        assert_success
    done
    for repo in ghcr.io/jdx/mbx-cache docker.io/library/postgres; do
        run jq -r --arg repo "$repo" '.[$repo][0].type' \
            "$repo_root/units/platform/state/containers/policy.d/server.json"
        assert_success
        assert_output insecureAcceptAnything
    done
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/library/postgres") != null' \
        "$repo_root/apps/materia/components/zot/config.json"
    assert_success
}
