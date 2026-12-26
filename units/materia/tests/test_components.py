"""Native Materia component contracts and their hand-maintained resources."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from homelab.materia.source import (
    UnitFile,
    load_json,
    load_toml,
    parse_unit_file,
    resource_files,
    unit_environment,
)
from homelab.tooling._catalog import (
    APP_REPO,
    PUBLISH_PLAN_ORDER,
    app_image_matches,
)

REQUIRED_COMPONENT_FILES: dict[str, set[str]] = {
    "agent-config": {
        "MANIFEST.toml",
        "agent-entrypoint.sh",
        "templates/coding/AGENTS.md",
        "templates/coding/mise-agent.toml",
        "templates/coding/opencode.json",
        "templates/coding/plugins/one-coordinator/plugin.toml",
        "templates/coding/plugins/one-coordinator/index.ts",
        "templates/coding/plugins/one-coordinator/lib/activity.ts",
        "templates/coding/plugins/one-coordinator/lib/context.ts",
        "templates/coding/plugins/one-coordinator/lib/relay.ts",
        "templates/coding/plugins/one-coordinator/lib/runtime.ts",
        "templates/coding/plugins/one-coordinator/lib/state.ts",
        "templates/coding/plugins/one-coordinator/lib/tools.ts",
        "templates/coding/plugins/one-coordinator/rpc.ts",
        "templates/coding/plugins/one-coordinator/init.ts",
        "templates/coding/shell/opencode/bash",
    },
    "agent-laptop": {
        "MANIFEST.toml",
        "agent-coding.container",
        "agent-laptop-agentgateway.container",
        "agent-laptop-agentgateway-egress.container",
        "agent-laptop-gateway.network",
        "agent-laptop-egress.network",
        "gateway/agents.yaml",
        "gateway/agents-egress.yaml",
    },
    "agent": {
        "MANIFEST.toml",
        "agent-local.container",
        "agent-coding.container",
        "agent-model.container",
        "agentgateway.container",
        "agentgateway-egress.container",
        "browser.container",
        "agent-local.network",
        "agent-gateway.network",
        "agent-immich.network",
        "agent-egress.network",
        "gateway/config.yaml",
        "gateway/egress.yaml",
        "gateway/immich.openapi.json",
        "assistant-automation.sh",
        "assistant-automation.service",
        "assistant-automation.timer",
        "templates/coding/ssh-config.txt",
        "templates/AGENTS.md",
        "templates/mise-agent.toml",
        "templates/opencode.json",
        "templates/shell/opencode/bash",
        "templates/todo.conf",
    },
    "owner-secrets": {
        "MANIFEST.toml",
        "owner-secrets-render.service",
        "owner-secrets-render.sh",
    },
    "backups": {
        "MANIFEST.toml",
        "profiles.toml",
        "backup-secrets-render.service",
        "backup-secrets-render.sh",
        "backups-backup@.timer",
        "files-backup-ssd.service",
    },
    "beszel": {
        "MANIFEST.toml",
        "beszel.container",
        "beszel-agent.container",
        "beszel.network",
    },
    "collectors": {
        "MANIFEST.toml",
        "beets-import.service",
        "beets.yaml",
        "collectors-finance.sh",
        "collectors.network",
        "ffsclient-history.service",
        "ffsclient-history.timer",
        "finance.service",
        "finance.timer",
        "hledger-accounts.json",
        "mbsync.service",
        "mbsync.timer",
        "mbsyncrc.conf",
        "vdirsyncer.conf",
        "vdirsyncer.service",
        "vdirsyncer.timer",
    },
    "gateway": {
        "MANIFEST.toml",
        "Caddyfile",
        "caddy.container",
        "recovery.container",
        "recovery.secret.json",
    },
    "websites": {
        "MANIFEST.toml",
        "caddy-apply.sh",
        "caddy-apply.service",
        "websites-cleanup.sh",
        "style.css",
        "favicon.ico",
        "fonts/work-sans-latin.woff2",
        "sammohr.dev/index.html",
        "sammohr.dev/collage.jpg",
        "sammohr.dev/collage-small.jpg",
        "root-access/root-access.css",
    },
    "root-access": {
        "MANIFEST.toml",
        "root-access-render.sh",
        "root-access-render.service",
        "root-access-broker.service",
        "root-access-web.service",
    },
    "host-jobs": {
        "MANIFEST.toml",
        "github-capture.sh",
        "github-capture.service",
        "github-capture.timer",
        "tailscale-serve.sh",
        "tailscale-serve.service",
        "tailscale-cli.sh",
    },
    "immich": {
        "MANIFEST.toml",
        "immich-server.container",
        "immich-postgres.container",
        "immich-valkey.container",
        "immich-machine-learning.container",
        "immich.network",
        "immich-dump.sh",
        "immich-dump.service",
        "immich-dump.timer",
    },
    "navidrome": {
        "MANIFEST.toml",
        "navidrome.container",
        "navidrome.network",
    },
    "opdshelf": {
        "MANIFEST.toml",
        "opdshelf.container",
        "opdshelf.network",
    },
    "stremio": {
        "MANIFEST.toml",
        "stremio.container",
    },
    "syncthing": {
        "MANIFEST.toml",
        "config.xml.gotmpl",
        "syncthing-config.service",
        "syncthing-config.sh",
        "syncthing.container",
    },
    "syncthing-laptop": {
        "MANIFEST.toml",
        "config.xml.gotmpl",
        "syncthing-laptop-config.service",
        "syncthing-laptop-config.sh",
        "syncthing-laptop.container",
    },
    "warpgate": {
        "MANIFEST.toml",
        "warpgate.container",
        "warpgate-bootstrap.service",
        "warpgate-gitops.service",
        "warpgate-agent-key.service",
        "warpgate-access.sh",
        "warpgate.yaml",
        "gitops/roles.yaml",
        "gitops/targets.yaml",
    },
    "wallpapers": {
        "MANIFEST.toml",
        "Caddyfile",
        "wallpapers.container",
    },
    "zot": {"MANIFEST.toml", "zot.container", "config.json"},
}

EXPECTED_CONTAINER_IMAGES: dict[str, str] = {
    "agent-laptop/agent-laptop-agentgateway.container": (
        "cr.agentgateway.dev/agentgateway@sha256:"
        "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
    ),
    "agent-laptop/agent-laptop-agentgateway-egress.container": (
        "cr.agentgateway.dev/agentgateway@sha256:"
        "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
    ),
    "agent-laptop/agent-coding.container": "cgr.dev/chainguard/wolfi-base:latest",
    "agent/agent-coding.container": "cgr.dev/chainguard/wolfi-base:latest",
    "agent/agent-local.container": "cgr.dev/chainguard/wolfi-base:latest",
    "agent/agentgateway.container": (
        "cr.agentgateway.dev/agentgateway@sha256:"
        "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
    ),
    "agent/agentgateway-egress.container": (
        "cr.agentgateway.dev/agentgateway@sha256:"
        "d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695"
    ),
    "agent/agent-model.container": "ghcr.io/ggml-org/llama.cpp:server-cuda",
    "agent/browser.container": "docker.io/zenika/alpine-chrome:latest",
    "beszel/beszel-agent.container": "docker.io/henrygd/beszel-agent:alpine",
    "beszel/beszel.container": "docker.io/henrygd/beszel:latest",
    "gateway/caddy.container": "docker.io/library/caddy:2",
    "gateway/recovery.container": "ghcr.io/smores56/homelab/recovery:latest",
    "immich/immich-machine-learning.container": (
        "ghcr.io/immich-app/immich-machine-learning:release"
    ),
    "immich/immich-postgres.container": ("ghcr.io/immich-app/postgres:17-vectorchord1.5.0"),
    "immich/immich-server.container": "ghcr.io/immich-app/immich-server:release",
    "immich/immich-valkey.container": "docker.io/valkey/valkey:latest",
    "navidrome/navidrome.container": "docker.io/navidrome/navidrome:latest",
    "opdshelf/opdshelf.container": "docker.io/koalilla/opds-server:latest",
    "stremio/stremio.container": "docker.io/stremio/server:latest",
    "syncthing-laptop/syncthing-laptop.container": "docker.io/syncthing/syncthing:latest",
    "syncthing/syncthing.container": "docker.io/syncthing/syncthing:latest",
    "wallpapers/wallpapers.container": "docker.io/library/caddy:2",
    "warpgate/warpgate.container": (
        "ghcr.io/warp-tech/warpgate@sha256:"
        "0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b"
    ),
    "zot/zot.container": "ghcr.io/project-zot/zot:latest",
}


def _unpin_built_image(ref: str) -> str:
    for name in PUBLISH_PLAN_ORDER:
        tag = f"{APP_REPO}/{name}:latest"
        digest_prefix = f"{APP_REPO}/{name}@sha256:"
        if ref == tag or (ref.startswith(digest_prefix) and len(ref) == len(digest_prefix) + 64):
            return tag
    return ref


def _unit(state_root: Path, component: str, filename: str) -> UnitFile:
    return parse_unit_file(state_root / "components" / component / filename)


def _manifest(state_root: Path, component: str) -> dict[str, Any]:
    return load_toml(state_root / "components" / component / "MANIFEST.toml")


def _service_rows(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("Services", []):
        if isinstance(entry, dict) and isinstance(entry.get("Service"), str):
            rows[entry["Service"]] = entry
    return rows


def _tokens(value: str) -> set[str]:
    return set(value.split())


def _image_repository(image: str) -> str:
    reference = image.split("@", 1)[0]
    last_slash = reference.rfind("/")
    tag_separator = reference.rfind(":")
    if tag_separator > last_slash:
        reference = reference[:tag_separator]
    return reference


def test_every_component_has_its_required_native_resources(state_root: Path) -> None:
    components_dir = state_root / "components"
    assert set(REQUIRED_COMPONENT_FILES) == {
        path.name for path in components_dir.iterdir() if path.is_dir()
    }
    for component, required in sorted(REQUIRED_COMPONENT_FILES.items()):
        component_dir = components_dir / component
        present = set(resource_files(component_dir)) | {"MANIFEST.toml"}
        missing = sorted(required - present)
        assert missing == [], f"{component}: missing native resources {missing}"
    for component, required in sorted(REQUIRED_COMPONENT_FILES.items()):
        for relative in sorted(required):
            path = components_dir / component / relative
            assert path.is_file() and path.stat().st_size > 0


def test_every_container_image_is_in_the_catalog_and_host_policy(
    repo_root: Path, state_root: Path
) -> None:
    components_dir = state_root / "components"
    actual_images: dict[str, str] = {}
    for path in sorted(components_dir.glob("*/*.container")):
        relative = path.relative_to(components_dir).as_posix()
        unit = parse_unit_file(path)
        image = unit.value("Container", "Image")
        assert image, f"{relative}: missing Container Image="
        actual_images[relative] = image
    assert {path: _unpin_built_image(image) for path, image in actual_images.items()} == (
        EXPECTED_CONTAINER_IMAGES
    )

    policy = load_json(repo_root / "units/platform/state/containers/policy.json")
    assert policy == {"default": [{"type": "insecureAcceptAnything"}]}
    assert not (repo_root / "units/platform/state/containers/policy.d").exists()
    assert not (repo_root / "units/platform/state/containers/render-policy.sh").exists()
    removed_custom = {
        "ghcr.io/smores56/homelab/agent-runtime:latest",
        "ghcr.io/smores56/homelab/agent-egress:latest",
        "ghcr.io/smores56/homelab/agent-jmap:latest",
        "ghcr.io/smores56/homelab/assistant:latest",
        "ghcr.io/smores56/homelab/browser:latest",
    }
    for relative, image in sorted(actual_images.items()):
        assert image not in removed_custom, f"{relative}: retired custom image {image}"
        assert app_image_matches(_unpin_built_image(image)), (
            f"{relative}: {image} is not in the image catalog"
        )


def test_agent_component_networks_and_restart_graph(state_root: Path) -> None:
    component = state_root / "components" / "agent"
    for network in ("agent-local", "agent-gateway", "agent-immich", "agent-egress"):
        assert (component / f"{network}.network").is_file()
    for removed in (
        "agent-proxy.network",
        "agent-tools.network",
        "agent-tools-egress.network",
        "agentgateway-agents.container",
        "agentgateway-agents-egress.container",
        "agent-config.container",
        "gateway/agents.yaml",
        "gateway/agents-egress.yaml",
        "agent-gateway-guard.sh",
        "agent-gateway-guard.nft",
        "agent-proxy-guard.nft",
        "agent-tools-guard.nft",
        "browser-cdp-proxy.socket",
        "browser-cdp-proxy.service",
        "assistant-opencode-update.sh",
        "assistant-opencode-update.service",
        "assistant-opencode-update.timer",
        "templates/coding/entrypoint.sh",
    ):
        assert not (component / removed).exists(), removed
    local = parse_unit_file(component / "agent-local.network")
    assert local.value("Network", "Options") == "no_default_route=true"
    assert local.value("Network", "Internal") != "true"
    for network, subnet in (
        ("agent-gateway", "10.89.75.0/24"),
        ("agent-immich", "10.89.76.0/24"),
    ):
        unit = parse_unit_file(component / f"{network}.network")
        assert unit.value("Network", "Subnet") == subnet
        assert unit.value("Network", "Options") == "no_default_route=true"
        assert unit.value("Network", "IPv6") == "false"
        assert unit.value("Network", "Internal") != "true"
    egress = parse_unit_file(component / "agent-egress.network")
    assert egress.value("Network", "IPv6") == "false"
    assert egress.value("Network", "NetworkDeleteOnStop") == "true"
    assert egress.value("Network", "Subnet") is None
    assert egress.value("Network", "Options") is None

    manifest = _manifest(state_root, "agent")
    assert manifest.get("Secrets") == [
        "agent-assistant-password",
        "agent-coding-github-token",
        "agent-coding-password",
        "agent-immich-api-key",
        "agent-tinyfish-api-key",
    ]
    assert manifest.get("Scripts") == ["assistant-automation.sh"]
    rows = _service_rows(manifest)
    assert rows["agent-local-network.service"]["RestartedBy"] == ["agent-local.network"]
    assert rows["agent-gateway-network.service"]["RestartedBy"] == ["agent-gateway.network"]
    assert rows["agent-immich-network.service"]["RestartedBy"] == ["agent-immich.network"]
    assert rows["agent-egress-network.service"]["RestartedBy"] == ["agent-egress.network"]
    assert rows["agent-local.service"]["RestartedBy"] == [
        "agent-local.container",
        "agent-local.network",
        "agent-gateway.network",
        "templates/AGENTS.md",
        "templates/mise-agent.toml",
        "templates/opencode.json",
        "templates/shell/opencode/bash",
        "templates/todo.conf",
    ]
    assert rows["agent-coding.service"]["RestartedBy"] == [
        "agent-coding.container",
        "templates/coding/ssh-config.txt",
    ]
    shared = _manifest(state_root, "agent-config")
    assert shared.get("Scripts") == ["agent-entrypoint.sh"]
    shared_rows = _service_rows(shared)
    assert shared_rows["agent-coding.service"]["RestartedBy"] == [
        "agent-entrypoint.sh",
        "templates/coding/AGENTS.md",
        "templates/coding/mise-agent.toml",
        "templates/coding/opencode.json",
        "templates/coding/plugins/one-coordinator/index.ts",
        "templates/coding/plugins/one-coordinator/init.ts",
        "templates/coding/plugins/one-coordinator/lib/activity.ts",
        "templates/coding/plugins/one-coordinator/lib/context.ts",
        "templates/coding/plugins/one-coordinator/lib/relay.ts",
        "templates/coding/plugins/one-coordinator/lib/runtime.ts",
        "templates/coding/plugins/one-coordinator/lib/state.ts",
        "templates/coding/plugins/one-coordinator/lib/tools.ts",
        "templates/coding/plugins/one-coordinator/plugin.toml",
        "templates/coding/plugins/one-coordinator/rpc.ts",
        "templates/coding/shell/opencode/bash",
    ]
    assert rows["agentgateway.service"]["RestartedBy"] == [
        "agentgateway.container",
        "gateway/config.yaml",
        "gateway/immich.openapi.json",
        "agent-gateway.network",
        "agent-immich.network",
    ]
    assert rows["agentgateway-egress.service"]["RestartedBy"] == [
        "agentgateway-egress.container",
        "gateway/egress.yaml",
        "agent-gateway.network",
        "agent-egress.network",
    ]
    assert rows["immich-server.service"]["State"] == "lazy"
    assert rows["immich-server.service"]["RestartedBy"] == ["agent-immich.network"]
    assert rows["ffsclient-history.service"] == {
        "Service": "ffsclient-history.service",
        "State": "lazy",
        "Disabled": True,
        "Oneshot": True,
        "RestartedBy": ["agent-gateway.network"],
    }
    assert rows["agent-model.service"]["RestartedBy"] == [
        "agent-model.container",
        "agent-local.network",
    ]
    assert rows["assistant-automation.service"]["Type"] == "unit"
    assert rows["assistant-automation.service"]["RestartedBy"] == [
        "assistant-automation.service",
        "assistant-automation.sh",
    ]
    assert rows["assistant-automation.timer"]["Type"] == "unit"
    assert rows["assistant-automation.timer"]["RestartedBy"] == ["assistant-automation.timer"]
    assert rows["browser.service"]["RestartedBy"] == ["browser.container"]
    assert "agent-config.service" not in rows
    assert "assistant-opencode-update.service" not in rows
    assert "agentgateway-agents.service" not in rows


def test_collectors_component_schedule_and_configs(state_root: Path) -> None:
    component = state_root / "components" / "collectors"
    manifest = _manifest(state_root, "collectors")
    assert manifest.get("Secrets") == []
    assert "owner-migration gates" in (component / "MANIFEST.toml").read_text(encoding="utf-8")
    assert manifest.get("Scripts") == ["collectors-finance.sh"]
    rows = _service_rows(manifest)
    assert rows["collectors-network.service"]["RestartedBy"] == ["collectors.network"]
    assert rows["mbsync.service"]["RestartedBy"] == [
        "mbsync.service",
        "mbsyncrc.conf",
        "collectors.network",
    ]
    assert rows["vdirsyncer.service"]["RestartedBy"] == [
        "vdirsyncer.service",
        "vdirsyncer.conf",
        "collectors.network",
    ]
    assert rows["finance.service"]["RestartedBy"] == [
        "finance.service",
        "collectors-finance.sh",
        "hledger-accounts.json",
        "collectors.network",
    ]
    assert rows["ffsclient-history.service"]["RestartedBy"] == ["ffsclient-history.service"]
    assert rows["beets-import.service"]["RestartedBy"] == [
        "beets-import.service",
        "beets.yaml",
    ]
    for service, timer in (
        ("mbsync", "mbsync.timer"),
        ("vdirsyncer", "vdirsyncer.timer"),
        ("finance", "finance.timer"),
        ("ffsclient-history", "ffsclient-history.timer"),
    ):
        timer_unit = parse_unit_file(component / timer)
        assert timer_unit.value("Timer", "Unit") == f"{service}.service"
        assert timer_unit.value("Install", "WantedBy") == "timers.target"
    for service in ("mbsync", "vdirsyncer", "finance"):
        assert rows[f"{service}.service"]["State"] == "inert"
        assert rows[f"{service}.service"]["Disabled"] is True
        assert rows[f"{service}.timer"]["State"] == "inert"
        assert rows[f"{service}.timer"]["Disabled"] is True
    assert rows["ffsclient-history.timer"].get("Disabled") is not True
    assert (
        parse_unit_file(component / "mbsync.timer").value("Timer", "OnCalendar")
        == "*-*-* *:00/15:00"
    )
    assert (
        parse_unit_file(component / "vdirsyncer.timer").value("Timer", "OnCalendar")
        == "*-*-* *:00/15:00"
    )
    assert (
        parse_unit_file(component / "ffsclient-history.timer").value("Timer", "OnCalendar")
        == "*-*-* *:00/15:00"
    )
    assert (
        parse_unit_file(component / "finance.timer").value("Timer", "OnCalendar")
        == "*-*-* 06:30:00 America/New_York"
    )
    mbsync = parse_unit_file(component / "mbsync.service")
    assert mbsync.value("Service", "Type") == "oneshot"
    assert "/srv/email:/mail:z" in (mbsync.value("Service", "ExecStart") or "")
    vdir = parse_unit_file(component / "vdirsyncer.service")
    assert "/srv/calendar:/calendar:z" in (vdir.value("Service", "ExecStart") or "")
    finance = parse_unit_file(component / "finance.service")
    finance_text = " ".join(finance.values("Service", "ExecStart"))
    assert "/var/lib/materia/scripts/collectors-finance.sh" in finance_text
    assert "dastapov/hledger:2.0" in finance_text
    assert "hledger -f /data/finance.journal check" in finance_text
    beets = parse_unit_file(component / "beets-import.service")
    assert beets.value("Service", "Type") == "oneshot"
    beets_text = beets.value("Service", "ExecStart") or ""
    assert "/srv/music:/music:z" in beets_text
    assert "linuxserver/beets:2.15.0" in beets_text
    config_mbsync = (component / "mbsyncrc.conf").read_text(encoding="utf-8")
    assert "imap.fastmail.com" in config_mbsync
    assert "Sync Pull" in config_mbsync
    assert 'PassCmd "cat /run/secrets/fastmail-mail-password"' in config_mbsync
    config_vdir = (component / "vdirsyncer.conf").read_text(encoding="utf-8")
    assert "https://caldav.fastmail.com/dav/" in config_vdir
    assert "read_only = true" in config_vdir
    assert 'collections = ["from a"]' in config_vdir
    beets_yaml = (component / "beets.yaml").read_text(encoding="utf-8")
    assert "directory: /music" in beets_yaml
    assert "library: /state/library.db" in beets_yaml


def test_beszel_component_configuration(state_root: Path) -> None:
    hub = _unit(state_root, "beszel", "beszel.container")
    assert hub.value("Container", "Image") == "docker.io/henrygd/beszel:latest"
    assert hub.value("Container", "PublishPort") == "127.0.0.1:8090:8090"
    assert unit_environment(hub).get("APP_URL") == "https://dashboard.stonecat-jazz.ts.net"
    network = _unit(state_root, "beszel", "beszel.network")
    assert network.value("Network", "NetworkName") == "beszel"

    agent = _unit(state_root, "beszel", "beszel-agent.container")
    assert agent.value("Container", "Image") == "docker.io/henrygd/beszel-agent:alpine"
    assert unit_environment(agent).get("SERVICE_PATTERNS") == "*.service"
    volumes = agent.values("Container", "Volume")
    assert "/run/dbus/system_bus_socket:/run/dbus/system_bus_socket:ro" in volumes
    assert not any("/var/lib/restic" in volume for volume in volumes)
    assert "Install" in agent.sections

    rows = _service_rows(_manifest(state_root, "beszel"))
    assert rows["beszel-agent.service"]["RestartedBy"] == ["beszel-agent.container"]


def test_gateway_component_manifest_and_units(state_root: Path) -> None:
    component = state_root / "components" / "gateway"
    rows = _service_rows(_manifest(state_root, "gateway"))
    assert rows["caddy.service"] == {
        "Service": "caddy.service",
        "RestartedBy": ["caddy.container"],
    }
    assert rows["recovery.service"] == {
        "Service": "recovery.service",
        "RestartedBy": ["recovery.container", "recovery.secret.json"],
    }
    assert rows["caddy-apply.service"] == {
        "Service": "caddy-apply.service",
        "State": "lazy",
        "Disabled": True,
        "Oneshot": True,
        "RestartedBy": ["Caddyfile"],
    }
    assert "Scripts" not in _manifest(state_root, "gateway")
    assert "Settings" not in _manifest(state_root, "gateway")
    caddy = _unit(state_root, "gateway", "caddy.container")
    assert caddy.value("Container", "Image") == "docker.io/library/caddy:2"
    assert caddy.value("Container", "AutoUpdate") == "registry"
    assert caddy.value("Container", "Network") == "host"
    assert caddy.value("Container", "User") == "1000:1000"
    assert caddy.value("Container", "AddCapability") == "NET_BIND_SERVICE"
    assert caddy.value("Container", "DropCapability") == "ALL"
    assert caddy.value("Container", "ReadOnly") == "true"
    assert caddy.values("Container", "Volume") == (
        "/var/lib/materia/components/gateway/Caddyfile:/etc/caddy/Caddyfile:ro,z",
        "/var/lib/materia/components/websites:/var/lib/materia/components/websites:ro,z",
        "/etc/caddy/site.env:/etc/caddy/site.env:ro,z",
        "/var/lib/caddy:/var/lib/caddy:rw,z",
    )
    recovery = _unit(state_root, "gateway", "recovery.container")
    recovery_image = recovery.value("Container", "Image")
    assert recovery_image is not None
    assert _unpin_built_image(recovery_image) == "ghcr.io/smores56/homelab/recovery:latest"
    assert recovery.value("Container", "AutoUpdate") == "registry"
    assert recovery.value("Container", "Network") == "host"
    assert recovery.value("Container", "User") == "1000:1000"
    assert recovery.value("Container", "AddDevice") == "/dev/fuse"
    assert recovery.value("Container", "AddCapability") == "SYS_ADMIN"
    assert recovery.value("Container", "DropCapability") == "ALL"
    assert recovery.value("Container", "ReadOnly") == "true"
    assert recovery.value("Container", "SecurityLabelDisable") == "true"
    assert recovery.value("Service", "Restart") == "always"
    assert recovery.value("Service", "LimitCore") == "0"
    assert recovery.values("Container", "Volume") == (
        "/var/cache/recovery:/var/cache/recovery:rw,z",
        "/var/lib/copyparty:/var/lib/copyparty:rw,z",
        "/var/lib/materia/components/gateway/recovery.secret.json:/etc/homelab/recovery.secret:ro,z",
    )
    assert (component / "Caddyfile").is_file()
    assert (component / "recovery.secret.json").is_file()
    assert "Secrets" not in _manifest(state_root, "gateway")


def test_websites_component_owns_shared_assets_and_apply(state_root: Path) -> None:
    component = state_root / "components" / "websites"
    manifest = _manifest(state_root, "websites")
    assert manifest.get("Scripts") == ["caddy-apply.sh", "websites-cleanup.sh"]
    assert manifest.get("Settings") == {
        "SetupScript": "caddy-apply.sh",
        "CleanupScript": "websites-cleanup.sh",
    }
    rows = _service_rows(manifest)
    assert rows["caddy-apply.service"] == {
        "Service": "caddy-apply.service",
        "Type": "unit",
        "State": "lazy",
        "Disabled": True,
        "Oneshot": True,
        "RestartedBy": [
            "caddy-apply.service",
            "caddy-apply.sh",
            "style.css",
            "favicon.ico",
            "fonts/work-sans-latin.woff2",
            "sammohr.dev/index.html",
            "sammohr.dev/collage.jpg",
            "sammohr.dev/collage-small.jpg",
            "root-access/root-access.css",
        ],
    }
    assert (
        _unit(state_root, "websites", "caddy-apply.service").value("Service", "ExecStart")
        == "/var/lib/materia/scripts/caddy-apply.sh"
    )
    script = (component / "caddy-apply.sh").read_text(encoding="utf-8")
    assert "/var/lib/materia/source/components/websites" in script
    assert "/var/lib/materia/source/components/websites" in script
    assert "/var/lib/materia/components/websites" in script
    assert "cannot restore websites content" in script
    assert (component / "sammohr.dev/index.html").is_file()
    assert (component / "sammohr.dev/collage.jpg").stat().st_size > 0
    assert (component / "fonts/work-sans-latin.woff2").stat().st_size > 0
    assert (component / "root-access/root-access.css").is_file()
    caddyfile = (state_root / "components" / "gateway" / "Caddyfile").read_text(encoding="utf-8")
    apex = caddyfile.split("\nsammohr.dev {", 1)[1].split("\n}\n", 1)[0]
    assert "root * /var/lib/materia/components/websites" in apex
    assert "rewrite * /sammohr.dev/index.html" in apex
    assert "rewrite * /sammohr.dev{uri}" in apex


def test_host_jobs_component_units_and_scripts(state_root: Path) -> None:
    component = state_root / "components" / "host-jobs"
    manifest = _manifest(state_root, "host-jobs")
    assert manifest.get("Secrets") == ["host-jobs-github-token"]
    assert manifest.get("Scripts") == [
        "github-capture.sh",
        "tailscale-serve.sh",
        "tailscale-cli.sh",
    ]
    expected_exec = {
        "github-capture.service": "/var/lib/materia/scripts/github-capture.sh",
        "tailscale-serve.service": "/var/lib/materia/scripts/tailscale-serve.sh",
    }
    assert not (component / "state-snapshot.service").exists()
    assert not (component / "home-state-snapshot.service").exists()
    for service, expected in expected_exec.items():
        unit = _unit(state_root, "host-jobs", service)
        assert unit.value("Service", "ExecStart") == expected

    capture_service = (component / "github-capture.service").read_text(encoding="utf-8")
    for forbidden in ("LoadCredential", "sops-decrypt", "RuntimeDirectory"):
        assert forbidden not in capture_service
    capture = (component / "github-capture.sh").read_text(encoding="utf-8")
    for needle in (
        "materia-host-jobs-github-token",
        "secret inspect --showsecret",
        "target=$token_file",
        'CREDENTIALS_DIRECTORY="$token_dir"',
    ):
        assert needle in capture
    assert 'exec /usr/bin/tailscale "$@"' in (component / "tailscale-cli.sh").read_text(
        encoding="utf-8"
    )
    assert "tailscale_bin=${TAILSCALE_BIN:-/var/lib/materia/scripts/tailscale-cli.sh}" in (
        component / "tailscale-serve.sh"
    ).read_text(encoding="utf-8")


def test_immich_component_dump_units_and_shared_network(state_root: Path) -> None:
    component = state_root / "components" / "immich"
    server = _unit(state_root, "immich", "immich-server.container")
    assert server.value("Container", "PublishPort") == "127.0.0.1:2283:2283"
    manifest = _manifest(state_root, "immich")
    assert manifest.get("Scripts") == ["immich-dump.sh"]
    dump = _unit(state_root, "immich", "immich-dump.service")
    assert dump.value("Service", "ExecStart") == "/var/lib/materia/scripts/immich-dump.sh"
    assert dump.value("Service", "Type") == "oneshot"
    server_networks = server.values("Container", "Network")
    assert server_networks == (
        "immich.network",
        "agent-immich.network:ip=10.89.76.3",
    )
    assert (component / "immich-dump.sh").is_file()
    assert (component / "immich-dump.timer").is_file()


def test_navidrome_component_network_and_container(state_root: Path) -> None:
    component = state_root / "components" / "navidrome"
    container = _unit(state_root, "navidrome", "navidrome.container")
    assert container.value("Container", "Image") == "docker.io/navidrome/navidrome:latest"
    assert container.value("Container", "PublishPort") == "127.0.0.1:4533:4533"
    network = _unit(state_root, "navidrome", "navidrome.network")
    assert network.value("Network", "NetworkName") == "navidrome"
    assert network.value("Network", "NetworkDeleteOnStop") == "true"
    assert (component / "navidrome.network").is_file()


def test_opdshelf_component_network_and_container(state_root: Path) -> None:
    component = state_root / "components" / "opdshelf"
    container = _unit(state_root, "opdshelf", "opdshelf.container")
    assert container.value("Container", "Image") == "docker.io/koalilla/opds-server:latest"
    assert container.value("Container", "PublishPort") == "127.0.0.1:8083:8083"
    network = _unit(state_root, "opdshelf", "opdshelf.network")
    assert network.value("Network", "NetworkDeleteOnStop") == "true"
    assert network.value("Network", "NetworkName") == "opdshelf"
    assert (component / "opdshelf.network").is_file()


def _config_xml(component: Path) -> ET.Element:
    root = ET.fromstring((component / "config.xml.gotmpl").read_text(encoding="utf-8"))
    assert root.tag == "configuration"
    assert root.attrib["version"] == "52"
    return root


def test_syncthing_component_units_and_declarative_config(state_root: Path) -> None:
    component = state_root / "components" / "syncthing"
    syncthing = _unit(state_root, "syncthing", "syncthing.container")
    assert syncthing.value("Container", "Image") == "docker.io/syncthing/syncthing:latest"
    assert syncthing.value("Container", "Network") == "host"
    assert syncthing.value("Container", "AutoUpdate") == "registry"
    assert not syncthing.has_key("Container", "PublishPort")
    environment = unit_environment(syncthing)
    assert environment["STGUIADDRESS"] == "127.0.0.1:8384"
    assert environment["STNOUPGRADE"] == "1"
    assert environment["PUID"] == "1000"
    assert environment["PGID"] == "1000"
    assert syncthing.values("Container", "Volume") == (
        "/var/lib/state/syncthing/config:/var/syncthing/config:z",
        "/srv/files:/srv/files:z",
        "/var/lib/state/syncthing/versions:/var/lib/syncthing/versions:z",
    )
    requires = {token for value in syncthing.values("Unit", "Requires") for token in value.split()}
    assert {
        "zfs-ready@raw-files.service",
        "zfs-ready@state.service",
        "syncthing-config.service",
    } <= requires
    after = {token for value in syncthing.values("Unit", "After") for token in value.split()}
    assert {"network-online.target", "syncthing-config.service"} <= after

    config_service = _unit(state_root, "syncthing", "syncthing-config.service")
    assert config_service.value("Service", "Type") == "oneshot"
    assert config_service.value("Service", "RemainAfterExit") == "yes"
    assert (
        config_service.value("Service", "ExecStart")
        == "/var/lib/materia/scripts/syncthing-config.sh"
    )
    assert "zfs-ready@state.service" in {
        token for value in config_service.values("Unit", "Requires") for token in value.split()
    }
    assert config_service.value("Unit", "Before") == "syncthing.service"

    rows = _service_rows(_manifest(state_root, "syncthing"))
    assert rows["syncthing-config.service"] == {
        "Service": "syncthing-config.service",
        "Type": "unit",
        "RestartedBy": [
            "syncthing-config.service",
            "syncthing-config.sh",
            "config.xml",
        ],
    }
    assert rows["syncthing.service"] == {
        "Service": "syncthing.service",
        "RestartedBy": ["syncthing.container"],
    }

    xml = _config_xml(component)
    folder = xml.find("folder")
    assert folder is not None
    assert folder.attrib["id"] == "files"
    assert folder.attrib["path"] == "/srv/files"
    assert folder.attrib["type"] == "sendreceive"
    versioning = folder.find("versioning")
    assert versioning is not None and versioning.attrib["type"] == "staggered"
    assert versioning.findtext("fsPath") == "/var/lib/syncthing/versions"
    assert xml.findtext("gui/address") == "127.0.0.1:8384"
    assert "install -d -m 0750 -o 1000 -g 1000" in (component / "syncthing-config.sh").read_text(
        encoding="utf-8"
    )
    for removed in (
        "Caddyfile",
        "syncthing-gui-proxy.container",
        "syncthing-hostcheck.container",
    ):
        assert not (component / removed).exists(), removed


def test_syncthing_laptop_component_units_and_declarative_config(
    state_root: Path,
) -> None:
    component = state_root / "components" / "syncthing-laptop"
    syncthing = _unit(state_root, "syncthing-laptop", "syncthing-laptop.container")
    assert syncthing.value("Container", "Image") == "docker.io/syncthing/syncthing:latest"
    assert syncthing.value("Container", "Network") == "host"
    assert syncthing.value("Container", "AutoUpdate") == "registry"
    assert not syncthing.has_key("Container", "PublishPort")
    environment = unit_environment(syncthing)
    assert environment["STGUIADDRESS"] == "127.0.0.1:8384"
    assert environment["STNOUPGRADE"] == "1"
    assert environment["PUID"] == "1000"
    assert environment["PGID"] == "1000"
    assert syncthing.values("Container", "Volume") == (
        "/var/lib/state/syncthing/config:/var/syncthing/config:z",
        "/var/home/smores/Sync:/var/home/smores/Sync:z",
        "/var/lib/state/syncthing/versions:/var/lib/syncthing/versions:z",
    )
    requires = {token for value in syncthing.values("Unit", "Requires") for token in value.split()}
    assert "syncthing-laptop-config.service" in requires
    assert not any(token.startswith("zfs-ready@") for token in requires)
    after = {token for value in syncthing.values("Unit", "After") for token in value.split()}
    assert {"network-online.target", "syncthing-laptop-config.service"} <= after

    config_service = _unit(state_root, "syncthing-laptop", "syncthing-laptop-config.service")
    assert config_service.value("Service", "Type") == "oneshot"
    assert config_service.value("Service", "RemainAfterExit") == "yes"
    assert (
        config_service.value("Service", "ExecStart")
        == "/var/lib/materia/scripts/syncthing-laptop-config.sh"
    )
    assert not config_service.has_key("Unit", "Requires")
    assert config_service.value("Unit", "Before") == "syncthing-laptop.service"

    rows = _service_rows(_manifest(state_root, "syncthing-laptop"))
    assert rows["syncthing-laptop-config.service"] == {
        "Service": "syncthing-laptop-config.service",
        "Type": "unit",
        "RestartedBy": [
            "syncthing-laptop-config.service",
            "syncthing-laptop-config.sh",
            "config.xml",
        ],
    }
    assert rows["syncthing-laptop.service"] == {
        "Service": "syncthing-laptop.service",
        "RestartedBy": ["syncthing-laptop.container"],
    }

    xml = _config_xml(component)
    folder = xml.find("folder")
    assert folder is not None
    assert folder.attrib["id"] == "files"
    assert folder.attrib["path"] == "/var/home/smores/Sync"
    assert folder.attrib["type"] == "sendreceive"
    versioning = folder.find("versioning")
    assert versioning is not None and versioning.attrib["type"] == "staggered"
    assert versioning.findtext("fsPath") == "/var/lib/syncthing/versions"
    assert xml.findtext("gui/address") == "127.0.0.1:8384"
    script = (component / "syncthing-laptop-config.sh").read_text(encoding="utf-8")
    assert "install -d -m 0700 -o 1000 -g 1000" in script
    assert "if [[ -e $config ]]; then" in script


def test_stremio_component_container_and_manifest(state_root: Path) -> None:
    component = state_root / "components" / "stremio"
    container = _unit(state_root, "stremio", "stremio.container")
    assert container.value("Container", "Image") == "docker.io/stremio/server:latest"
    assert container.value("Container", "AutoUpdate") == "registry"
    assert container.value("Container", "ContainerName") == "stremio"
    assert container.value("Container", "Volume") == (
        "/var/lib/state/stremio:/root/.stremio-server:z"
    )
    assert container.value("Container", "AddDevice") == "/dev/dri"
    assert container.values("Container", "PublishPort") == (
        "127.0.0.1:11470:11470",
        "127.0.0.1:12470:12470",
    )
    assert unit_environment(container)["CASTING_DISABLED"] == "1"
    assert container.value("Install", "WantedBy") == "multi-user.target"
    rows = _service_rows(_manifest(state_root, "stremio"))
    assert rows["stremio.service"] == {
        "Service": "stremio.service",
        "RestartedBy": ["stremio.container"],
    }
    assert not (component / "Containerfile").exists()


def test_zot_component_pull_through_cache(state_root: Path) -> None:
    component = state_root / "components" / "zot"
    container = _unit(state_root, "zot", "zot.container")
    assert container.value("Container", "Image") == "ghcr.io/project-zot/zot:latest"
    assert container.value("Container", "PublishPort") == "127.0.0.1:5000:5000"
    assert (
        "/var/lib/materia/components/zot/config.json:/etc/zot/config.json:ro,z"
        in container.values("Container", "Volume")
    )
    config = load_json(component / "config.json")
    assert config["storage"]["rootDirectory"] == "/var/lib/zot"
    sync = config["extensions"]["sync"]
    assert sync["enable"] is True
    prefixes = {
        content["prefix"] for registry in sync["registries"] for content in registry["content"]
    }
    assert prefixes == {
        "/valkey/valkey",
        "/koalilla/opds-server",
        "/henrygd/beszel",
        "/henrygd/beszel-agent",
        "/syncthing/syncthing",
        "/navidrome/navidrome",
        "/creativeprojects/resticprofile",
        "/library/postgres",
        "/immich-app/immich-server",
        "/immich-app/immich-machine-learning",
        "/immich-app/postgres",
        "/ggml-org/llama.cpp",
    }
    rows = _service_rows(_manifest(state_root, "zot"))
    assert rows["zot.service"]["RestartedBy"] == ["zot.container", "config.json"]


def test_root_access_component_declares_two_secrets_and_is_hardened(
    state_root: Path,
) -> None:
    component = state_root / "components" / "root-access"
    manifest = _manifest(state_root, "root-access")
    assert manifest.get("Secrets") == ["root-access-password-hash", "root-access-totp-secret"]
    assert manifest.get("Scripts") == ["root-access-render.sh"]
    rows = _service_rows(manifest)
    assert set(rows) == {
        "root-access-render.service",
        "root-access-broker.service",
        "root-access-web.service",
    }
    assert all(row.get("Disabled") is not True for row in rows.values())
    assert rows["root-access-render.service"].get("Oneshot") is True
    assert rows["root-access-render.service"].get("State") is None
    script = (component / "root-access-render.sh").read_text(encoding="utf-8")
    for secret in ("root-access-password-hash", "root-access-totp-secret"):
        assert f"materia-{secret}" in script, secret
    for obsolete in (
        "root-access-session-key",
        "root-access-control-private-key",
        "root-access-known-hosts",
    ):
        assert obsolete not in script, obsolete
    for forbidden in ("set -x", "cat --", "echo "):
        assert forbidden not in script
    render = _unit(state_root, "root-access", "root-access-render.service")
    assert render.value("Service", "Type") == "oneshot"
    assert render.value("Service", "ExecStart") == (
        "/var/lib/materia/scripts/root-access-render.sh"
    )
    broker = _unit(state_root, "root-access", "root-access-broker.service")
    assert broker.value("Service", "ExecStart") == (
        "/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli root-access-broker"
    )
    assert broker.value("Service", "User") == "root"
    assert broker.value("Service", "LoadCredential") is None
    assert broker.value("Service", "ProtectSystem") == "full"
    assert broker.value("Service", "ReadWritePaths") == "/run/root-access"
    assert broker.value("Service", "NoNewPrivileges") == "yes"
    web = _unit(state_root, "root-access", "root-access-web.service")
    assert web.value("Service", "User") == "65532"
    assert web.value("Service", "Group") == "65532"
    assert web.value("Service", "DynamicUser") == "yes"
    assert web.value("Service", "ExecStart") == (
        "/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli root-access-web"
    )
    assert web.value("Service", "NoNewPrivileges") == "yes"
    assert web.value("Service", "PrivateTmp") == "yes"
    assert web.value("Service", "ProtectHome") == "yes"
    assert web.value("Service", "ProtectSystem") == "strict"
    web_text = (component / "root-access-web.service").read_text(encoding="utf-8")
    assert "LoadCredential=password-hash" in web_text
    assert "LoadCredential=totp-secret" in web_text
    assert "LoadCredential=session-key" not in web_text
    assert "ROOT_ACCESS_ASSETS_DIR=/run/root-access/assets" in web_text
    assert (
        "BindReadOnlyPaths=/var/lib/materia/components/websites:/run/root-access/assets" in web_text
    )
    assert '"$runtime_dir/assets"' in script
