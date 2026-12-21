"""Application Quadlet, registry, egress and readiness invariants."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

from homelab.tooling._catalog import APP_IMAGES, app_image_ref

MATERIA = "units/materia/state/components"
SERVER_STATE = "units/hosts/server/state"
WARPGATE_IMAGE = (
    "ghcr.io/warp-tech/warpgate@sha256:"
    "0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b"
)


def _lines(text: str) -> list[str]:
    return [
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]


def _directive(text: str, name: str) -> list[str]:
    prefix = f"{name}="
    return [line[len(prefix) :] for line in _lines(text) if line.startswith(prefix)]


def _container_files(repo_root: Path) -> list[Path]:
    return sorted((repo_root / MATERIA).glob("*/*.container"))


def _component_files(repo_root: Path) -> list[Path]:
    root = repo_root / MATERIA
    return sorted(
        path for path in root.glob("*/*") if path.is_file() and path.name != "MANIFEST.toml"
    )


def test_all_container_images_publish_ports_and_autoupdate(repo_root: Path, tooling_cli) -> None:
    containers = _container_files(repo_root)
    assert containers
    for container in containers:
        relative = container.relative_to(repo_root).as_posix()
        lines = _directive(container.read_text(encoding="utf-8"), "Image")
        assert len(lines) == 1, relative
        ref = lines[0]
        assert tooling_cli("quadlet-images", "app-image-matches", ref).returncode == 0, (
            relative,
            ref,
        )
        text = container.read_text(encoding="utf-8")
        active = _lines(text)
        if "@sha256:" in ref:
            assert "AutoUpdate=registry" not in active, relative
        else:
            assert "AutoUpdate=registry" in active, relative
        for port in _directive(text, "PublishPort"):
            assert re.fullmatch(
                r"(127\.0\.0\.1|\[::1\]):[0-9]+:[0-9]+(?:/tcp|/udp)?",
                port,
            ), (relative, port)
        if _directive(text, "PublishPort"):
            network_files = {
                network.name: network for network in (repo_root / MATERIA).glob("*/*.network")
            }
            for network in _directive(text, "Network"):
                base = network.split(":", 1)[0]
                network_file = network_files.get(base)
                if network_file is None:
                    continue
                assert "Internal=true" not in _lines(network_file.read_text(encoding="utf-8")), (
                    relative,
                    base,
                )
    build_cache = (repo_root / MATERIA / "build-cache/build-cache.container").read_text(
        encoding="utf-8"
    )
    assert "Image=ghcr.io/jdx/mbx-cache@sha256:" in build_cache
    assert "AutoUpdate=registry" not in _lines(build_cache)


def test_secrets_are_materia_prefixed_and_mount_a_tmpfs(repo_root: Path) -> None:
    for path in _component_files(repo_root):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Secret=" in text:
            for line in text.splitlines():
                if line.startswith("Secret="):
                    assert re.match(r"^Secret=materia-[A-Za-z0-9-]+(,|$)", line), path
            if "type=mount" in text:
                assert "Tmpfs=/run/secrets" in text or "--tmpfs /run/secrets" in text, path
        assert "quadlet-secrets.service" not in text, path
    for path in (repo_root / "units/hosts/server/state/systemd").rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if "type=mount" in text:
                assert "Tmpfs=/run/secrets" in text or "--tmpfs /run/secrets" in text, path


def test_component_manifests_declare_their_scripts_and_services(repo_root: Path) -> None:
    host_jobs = tomllib.loads(
        (repo_root / MATERIA / "host-jobs/MANIFEST.toml").read_text(encoding="utf-8")
    )
    assert host_jobs["Secrets"] == ["host-jobs-github-token"]
    assert host_jobs["Scripts"] == [
        "github-capture.sh",
        "state-snapshot.sh",
        "home-state-snapshot.sh",
        "tailscale-serve.sh",
        "tailscale-cli.sh",
    ]
    services = {entry["Service"] for entry in host_jobs["Services"]}
    for required in (
        "github-capture.service",
        "github-capture.timer",
        "state-snapshot.service",
        "state-snapshot.timer",
        "home-state-snapshot.service",
        "home-state-snapshot.timer",
        "tailscale-serve.service",
    ):
        assert required in services
    assert (
        'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]'
        in (repo_root / MATERIA / "host-jobs/MANIFEST.toml").read_text(encoding="utf-8")
    )


def test_networks_keep_bridge_shape_and_default_route_decisions(repo_root: Path) -> None:
    networks = sorted((repo_root / MATERIA).glob("*/*.network"))
    assert networks
    for network in networks:
        active = _lines(network.read_text(encoding="utf-8"))
        assert "NetworkDeleteOnStop=true" in active, network
    egress = _lines(
        (repo_root / MATERIA / "agent/agent-egress.network").read_text(encoding="utf-8")
    )
    assert not any(
        line == "Internal=true"
        or line.startswith("Subnet=")
        or (line.startswith("Options=") and "no_default_route" in line)
        for line in egress
    )
    local = _lines((repo_root / MATERIA / "agent/agent-local.network").read_text(encoding="utf-8"))
    assert "Options=no_default_route=true" in local
    assert "Internal=true" not in local
    ffs = _lines((repo_root / MATERIA / "agent/agent-ffs.network").read_text(encoding="utf-8"))
    assert "Internal=true" in ffs
    assert "Subnet=10.89.73.0/24" in ffs


def test_dataset_mount_findings_and_readiness_wiring(repo_root: Path, tooling_cli, layout) -> None:
    for component in sorted((repo_root / MATERIA).iterdir()):
        if not component.is_dir():
            continue
        completed = tooling_cli(
            "storage-layout", "dataset_mount_findings", component.relative_to(repo_root).as_posix()
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip() == "", completed.stdout

    aliases: dict[str, str] = {}
    for key in layout("array", "dataset_order").splitlines():
        instance = layout("readiness_instance", key)
        for alias in layout("mountpoint_aliases", key).splitlines():
            aliases[alias] = instance
    for container in _container_files(repo_root):
        text = container.read_text(encoding="utf-8")
        volumes = _directive(text, "Volume")
        requires = "\n".join(_directive(text, "Requires"))
        for volume in volumes:
            source = volume.split(":", 1)[0]
            instance = aliases.get(source)
            if instance is None:
                for alias, candidate in aliases.items():
                    if source.startswith(alias + "/"):
                        instance = candidate
                        break
            if instance:
                assert f"zfs-ready@{instance}.service" in requires, (container, source)
            if source == "/var/lib/cache" or source.startswith("/var/lib/cache/"):
                assert "zfs-ready@cache.service" in requires, (container, source)


def test_assistant_quadlets_and_config(repo_root: Path) -> None:
    local = (repo_root / MATERIA / "agent/agent-local.container").read_text(encoding="utf-8")
    assert "Image=ghcr.io/smores56/homelab/assistant:latest" in local
    assert "Exec=serve --service --hostname 0.0.0.0" in local
    assert "PublishPort=127.0.0.1:49376:49376" in local
    assert _directive(local, "Network") == [
        "agent-local.network",
        "agent-gateway.network:ip=10.89.75.3",
        "agent-proxy.network:ip=10.89.78.3",
    ]
    assert "Secret=materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY" in local
    assert "Environment=HTTPS_PROXY=http://10.89.78.2:18012" in local
    assert (
        "Environment=NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
        "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2" in local
    )
    assert "User=967:967" in local
    assert "NoNewPrivileges=true" in local
    assert "DropCapability=ALL" in local
    volumes = _directive(local, "Volume")
    assert "Volume=/srv/books:/srv/books:ro" in local
    assert "Volume=/var/lib/state/agent/local:/opt/data:z" in local
    writable_srv = [
        volume
        for volume in volumes
        if re.match(r"^/srv/(files|photos|music|books)", volume)
        and not volume.endswith(":ro")
        and not reference_ro(volume)
    ]
    assert len(writable_srv) == 2
    assert all(
        volume.endswith(":ro")
        for volume in volumes
        if volume.startswith(
            ("/srv/photos", "/srv/music", "/srv/books", "/srv/email", "/srv/calendar")
        )
    )
    assert "18008" not in local

    model = (repo_root / MATERIA / "agent/agent-model.container").read_text(encoding="utf-8")
    assert "ReadOnly=true" in model
    assert "Requires=" in model and "nvidia-cdi.service" in model
    assert "After=" in model and "nvidia-cdi.service" in model
    assert "-fa on" in model and "-ctk q8_0" in model and "-ctv q8_0" in model
    assert "Qwen4" in model

    config = json.loads(
        (
            repo_root / "units/hosts/server/state/rootfs/usr/share/homelab/agent/opencode.json"
        ).read_text(encoding="utf-8")
    )
    assert config["model"] == "local/local-agent"
    assert config["providers"]["local"]["settings"]["baseURL"] == "http://agent-model:8080/v1"
    assert config["providers"]["local"]["models"]["local-agent"]["limit"]["context"] == 196608
    assert config["websearch"] == {"provider": "tinyfish"}
    mcp = config["mcp"]["servers"]
    assert list(mcp) == ["gateway"]
    assert mcp["gateway"] == {
        "type": "remote",
        "url": "http://10.89.75.2:18011/mcp",
        "oauth": False,
        "codemode": False,
    }
    policies = config["policies"]
    required_policies = [
        {"action": "provider.use", "resource": "*", "effect": "deny"},
        {"action": "provider.use", "resource": "local", "effect": "allow"},
        {"action": "mcp.use", "resource": "*", "effect": "deny"},
        {"action": "mcp.use", "resource": "gateway", "effect": "allow"},
        {"action": "skill.use", "resource": "*", "effect": "deny"},
        {"action": "tool.use", "resource": "browser:*", "effect": "deny"},
        {"action": "tool.use", "resource": "rune:*", "effect": "deny"},
        {"action": "tool.use", "resource": "subagent:*", "effect": "deny"},
        {"action": "tool.use", "resource": "webfetch:*", "effect": "deny"},
    ]
    for policy in required_policies:
        assert policy in policies
    for removed in (
        {"action": "mcp.use", "resource": "tinyfish", "effect": "allow"},
        {"action": "tool.use", "resource": "tinyfish_fetch_content", "effect": "deny"},
        {"action": "tool.use", "resource": "websearch:*", "effect": "deny"},
    ):
        assert removed not in policies
    for name in ("build", "plan", "general", "explore"):
        assert config["agents"][name]["disabled"] is True
    config_text = json.dumps(config)
    assert "apiKey" not in config_text
    assert not any(
        entry.get("action") == "external_directory" and entry.get("effect") != "allow"
        for entry in config.get("permissions", [])
    )

    mentions = [
        path.relative_to(repo_root).as_posix()
        for path in [
            *_container_files(repo_root),
            *(repo_root / "units/hosts/server/state/rootfs/usr/share/homelab/agent").glob("*.json"),
        ]
        if "agent-tinyfish-api-key" in path.read_text(encoding="utf-8")
    ]
    assert mentions == [
        f"{MATERIA}/agent/agent-local.container",
        f"{MATERIA}/agent/agentgateway-agents.container",
    ]


def reference_ro(volume: str) -> bool:
    return ":ro" in volume.split(":")


def test_egress_proxy_policy_and_firefox_sync_allowlist(repo_root: Path) -> None:
    proxy = (repo_root / MATERIA / "agent/agent-egress-proxy.container").read_text(encoding="utf-8")
    proxy_networks = _directive(proxy, "Network")
    assert len(proxy_networks) == 2
    assert any(re.fullmatch(r"agent-ffs\.network:ip=[0-9.]+", value) for value in proxy_networks)
    assert "agent-collect.network" in proxy_networks
    assert any(
        "egress-policy.json:/etc/homelab/agent/egress-policy.json:ro" in volume
        for volume in _directive(proxy, "Volume")
    )
    data = json.loads(
        (
            repo_root / "units/hosts/server/state/rootfs/usr/share/homelab/agent/egress-policy.json"
        ).read_text(encoding="utf-8")
    )
    assert list(data["sources"]) == ["ffs"]
    assert data["sources"]["ffs"]["allow"] == [
        "accounts.firefox.com:443",
        "api.accounts.firefox.com:443",
        "token.services.mozilla.com:443",
        "*.sync.services.mozilla.com:443",
    ]
    assert (repo_root / MATERIA / "agent/agent-egress-proxy.container").is_file()
    assert (repo_root / MATERIA / "agent/agent-collect.network").is_file()
    manifest = (repo_root / MATERIA / "agent/MANIFEST.toml").read_text(encoding="utf-8")
    assert 'Service = "agent-collect-network.service"' in manifest


def test_collector_services_are_standalone_materia_units(repo_root: Path, tooling_cli) -> None:
    assert not list((repo_root / MATERIA / "agent").glob("agent-collect@*"))
    for name in (
        "agent-collect-sync.service",
        "agent-collect-calendar.service",
        "agent-collect-finance.service",
        "agent-mail-stream.service",
    ):
        path = repo_root / MATERIA / "agent" / name
        assert path.is_file(), name
        text = path.read_text(encoding="utf-8")
        assert "ghcr.io/smores56/homelab/agent-runtime:latest" in text
        assert "pyproject" not in text
        for line in _lines(text):
            if "ghcr.io/" in line and "Image=" in line:
                ref = line.removeprefix("Image=")
                assert tooling_cli("quadlet-images", "app-image-matches", ref).returncode == 0
    sync = (repo_root / MATERIA / "agent/agent-collect-sync.service").read_text(encoding="utf-8")
    assert "agent-ffs.network" in sync
    mail = (repo_root / MATERIA / "agent/agent-mail-stream.service").read_text(encoding="utf-8")
    assert "Restart=on-failure" in mail or "[Service]" in mail
    manifest = (repo_root / MATERIA / "agent/MANIFEST.toml").read_text(encoding="utf-8")
    for name in (
        "agent-collect-sync.service",
        "agent-collect-calendar.service",
        "agent-collect-finance.service",
        "agent-mail-stream.service",
    ):
        assert f'Service = "{name}"' in manifest


def test_zot_config_mirror_and_policy(repo_root: Path, tooling_cli, layout) -> None:
    zot_config = json.loads((repo_root / MATERIA / "zot/config.json").read_text(encoding="utf-8"))
    assert "docker2s2" in zot_config["http"]["compat"]
    assert "preserveDigest" not in (repo_root / MATERIA / "zot/config.json").read_text(
        encoding="utf-8"
    )
    sync = zot_config["extensions"]["sync"]["registries"]
    assert sync and all(entry["manifestCheckInterval"] == "15m" for entry in sync)
    policies = zot_config["storage"]["retention"]["policies"]
    assert any(
        "168h" in keep.get("pulledWithin", [])
        for policy in policies
        for keep in policy.get("keepTags", [])
    )
    assert any(
        "168h" in policy.get("keepUntagged", {}).get("pulledWithin", []) for policy in policies
    )
    assert zot_config["storage"]["gc"] is True
    prefixes = {content["prefix"] for registry in sync for content in registry.get("content", [])}
    for expected in (
        "/valkey/valkey",
        "/koalilla/opds-server",
        "/henrygd/beszel",
        "/henrygd/beszel-agent",
        "/syncthing/syncthing",
        "/navidrome/navidrome",
        "/creativeprojects/resticprofile",
        "/chromedp/headless-shell",
        "/library/postgres",
        "/immich-app/immich-server",
        "/immich-app/immich-machine-learning",
        "/immich-app/postgres",
        "/ggml-org/llama.cpp",
    ):
        assert expected in prefixes
    quadlet = (repo_root / MATERIA / "zot/zot.container").read_text(encoding="utf-8")
    zot_ref = tooling_cli("quadlet-images", "app-image-ref", "zot", check=True).stdout.strip()
    assert f"Image={zot_ref}" in quadlet
    assert "AutoUpdate=registry" in quadlet
    assert "PublishPort=127.0.0.1:5000:5000" in quadlet
    assert "Volume=/var/lib/cache/zot:/var/lib/zot:Z" in quadlet
    assert "Requires=" in quadlet and "zfs-ready@cache.service" in quadlet
    assert "After=" in quadlet and "zfs-ready@cache.service" in quadlet
    assert "d /var/lib/cache/zot 0750 root root -" in (
        repo_root / "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf"
    ).read_text(encoding="utf-8")

    registries = tomllib.loads(
        (
            repo_root
            / "units/hosts/server/state/rootfs/etc/containers/registries.conf.d/50-zot.conf"
        ).read_text(encoding="utf-8")
    )["registry"]
    assert len(registries) == 3
    by_prefix = {entry["prefix"]: entry for entry in registries}
    for prefix, mirror in (
        ("docker.io", "127.0.0.1:5000/docker-images"),
        ("ghcr.io/immich-app", "127.0.0.1:5000/ghcr-images/immich-app"),
        ("ghcr.io/ggml-org", "127.0.0.1:5000/ghcr-images/ggml-org"),
    ):
        entry = by_prefix[prefix]
        assert entry["location"] == prefix
        assert entry["mirror"] == [{"location": mirror, "insecure": True}]
    for entry in registries:
        locations = [entry["prefix"], entry["location"], *(m["location"] for m in entry["mirror"])]
        for location in locations:
            assert "smores56" not in location
            assert "project-zot" not in location
            assert location != "ghcr.io"

    rendered = subprocess.run(
        ["bash", "units/platform/state/containers/render-policy.sh", "server"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    docker = json.loads(rendered.stdout)["transports"]["docker"]
    assert docker["ghcr.io/project-zot/zot"][0]["type"] == "insecureAcceptAnything"
    for repo in (
        "docker.io/valkey/valkey",
        "docker.io/koalilla/opds-server",
        "docker.io/henrygd/beszel",
        "docker.io/henrygd/beszel-agent",
        "docker.io/syncthing/syncthing",
        "docker.io/navidrome/navidrome",
        "docker.io/creativeprojects/resticprofile",
        "docker.io/chromedp/headless-shell",
        "docker.io/library/postgres",
        "ghcr.io/immich-app/immich-server",
        "ghcr.io/immich-app/immich-machine-learning",
        "ghcr.io/immich-app/postgres",
        "ghcr.io/ggml-org/llama.cpp",
        "ghcr.io/jdx/mbx-cache",
        "cr.agentgateway.dev/agentgateway",
        "ghcr.io/warp-tech/warpgate",
    ):
        assert docker[repo][0]["type"] == "insecureAcceptAnything"
    assert "docker.io" not in docker
    assert "ghcr.io" not in docker
    assert not any(key.startswith("127.0.0.1:5000") for key in docker)
    assert docker["ghcr.io/smores56/homelab"][0]["type"] == "sigstoreSigned"


def test_warpgate_catalog_policy_and_storage_row(repo_root: Path, tooling_cli) -> None:
    assert app_image_ref("warpgate") == WARPGATE_IMAGE
    assert f"warpgate|{WARPGATE_IMAGE}" in APP_IMAGES
    assert not any(row.startswith("warpgate|ghcr.io/warp-tech/warpgate:") for row in APP_IMAGES)
    policy = json.loads(
        (repo_root / "units/platform/state/containers/policy.d/server.json").read_text(
            encoding="utf-8"
        )
    )
    assert policy["ghcr.io/warp-tech/warpgate"] == [{"type": "insecureAcceptAnything"}]
    assert "ghcr.io/warp-tech" not in policy
    assert "ghcr.io" not in policy
    assert (
        tooling_cli("storage-layout", "mountpoint_for", "state/warpgate").stdout.strip()
        == "/var/lib/state/warpgate"
    )
    assert tooling_cli("storage-layout", "dataset_owner_for", "state/warpgate").stdout.strip() == (
        "1000:1000"
    )
    assert tooling_cli("storage-layout", "dataset_mode_for", "state/warpgate").stdout.strip() == (
        "0750"
    )
    assert tooling_cli("storage-layout", "readiness_instance", "state/warpgate").stdout.strip() == (
        "state"
    )


def test_no_retired_general_or_static_quadlets(repo_root: Path) -> None:
    retired = [
        "units/hosts/server/state/quadlet",
        "units/hosts/server/units/quadlet",
    ]
    for relative in retired:
        assert not (repo_root / relative).exists()
    for path in (
        MATERIA + "/agent/agent-general.container",
        MATERIA + "/agent/agent-general.network",
        MATERIA + "/agent/agent-proxy.container",
        "units/hosts/server/state/rootfs/usr/share/homelab/agent/general-config.json",
    ):
        assert not (repo_root / path).exists(), path
    for path in (repo_root / MATERIA / "agent").glob("agent-*.container"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"Volume=/(var/)?srv/git|Volume=/var/lib/state/agent/general", text)


def test_server_storage_units_and_cache_quota(repo_root: Path) -> None:
    systemd = repo_root / "units/hosts/server/state/systemd"
    assert "ExecStart=/usr/libexec/zfs-ready %i" in (systemd / "zfs-ready@.service").read_text(
        encoding="utf-8"
    )
    assert "ExecStart=-/usr/libexec/open-hdd" in (systemd / "cryptsetup-hdd.service").read_text(
        encoding="utf-8"
    )
    quota = (systemd / "cache-quota.service").read_text(encoding="utf-8")
    assert re.search(r"^Before=.*systemd-logind\.service", quota, re.MULTILINE)
    assert "ExecStart=/usr/libexec/apply-cache-quota" in quota
    for mount in ("var-lib-restic-ssd.mount", "var-lib-restic-hdd.mount"):
        text = (systemd / mount).read_text(encoding="utf-8")
        assert "nofail" in text
    hdd = (systemd / "var-lib-restic-hdd.mount").read_text(encoding="utf-8")
    assert "noexec,nofail" in hdd
    assert "JobTimeoutSec=45" in hdd and "TimeoutSec=30" in hdd
    containerfile = (repo_root / "units/hosts/server/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert "zfs-ready@raw-files.service" in containerfile
    assert "cache-quota.service" in containerfile
    assert "-noexec" not in containerfile


def test_no_application_unit_is_enabled_at_build_time(repo_root: Path) -> None:
    containerfile = (repo_root / "units/hosts/server/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert not re.search(r"systemctl enable (?:immich|opdshelf|syncthing)", containerfile)
    policy = json.loads(
        subprocess.run(
            ["bash", "units/platform/state/containers/render-policy.sh", "server"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )["transports"]["docker"]
    assert "docker.io" not in policy
    assert "ghcr.io" not in policy
    assert policy["ghcr.io/smores56/homelab"][0]["type"] == "sigstoreSigned"
