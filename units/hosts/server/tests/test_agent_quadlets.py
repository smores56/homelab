"""Agent, collector, collection, dataset and network Quadlet invariants."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path

import pytest
from homelab.tooling import state as state_render

MATERIA = "components"
_REPO = Path(__file__).resolve().parents[4]
_STATE_TMP = tempfile.TemporaryDirectory(prefix="homelab-state-")
_STATE = Path(_STATE_TMP.name)
state_render.write_output(_STATE, state_render.render(_REPO))
RENDERED_BACKUPS = _STATE / "components/backups"
AGENT = f"{MATERIA}/agent/resources"
HOST_JOBS = f"{MATERIA}/host-jobs/resources"
IMMICH = f"{MATERIA}/immich/resources"
SERVER_STATE = "units/hosts/server/state"


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def _lines(text: str) -> list[str]:
    return [
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]


def _directive(text: str, name: str) -> list[str]:
    prefix = f"{name}="
    return [line[len(prefix) :] for line in _lines(text) if line.startswith(prefix)]


def test_personal_network_and_assistant_principal(repo_root: Path) -> None:
    network = _text(repo_root, f"{AGENT}/agent-local.network")
    assert "Options=no_default_route=true" in _lines(network)
    assert "NetworkDeleteOnStop=true" in _lines(network)
    assert "Internal=true" not in _lines(network)
    local = _text(repo_root, f"{AGENT}/agent-local.container")
    assert _directive(local, "Image") == ["cgr.dev/chainguard/wolfi-base:latest"]
    assert _directive(local, "AutoUpdate") == ["registry"]
    assert _directive(local, "Network") == [
        "agent-local.network",
        "agent-gateway.network:ip=10.89.75.3",
    ]
    assert _directive(local, "Secret") == [
        "materia-agent-assistant-password,type=env,target=OPENCODE_SERVER_PASSWORD"
    ]
    environments = _directive(local, "Environment")
    assert "HTTPS_PROXY=http://10.89.75.4:18012" in environments
    assert "HTTP_PROXY=http://10.89.75.4:18012" in environments
    assert (
        "NO_PROXY=agent-model,agentgateway,agentgateway-egress,localhost,127.0.0.1,::1,10.89.75.2,10.89.75.4"
        in environments
    )
    assert "Environment=HOME=/opt/data" in local
    assert "Environment=AGENT_CONFIG_DIR=/opt/agent-config" in local
    assert "Entrypoint=/opt/agent-entrypoint.sh" in local
    assert "Exec=serve --hostname 0.0.0.0 --port 49376" in local
    assert (
        "Volume=/var/lib/materia/components/agent-config/agent-entrypoint.sh:/opt/agent-entrypoint.sh:ro,z"
        in local
    )
    assert "Volume=/var/lib/materia/components/agent/templates:/opt/agent-config:ro,z" in local
    assert "ReadOnly=true" in _lines(local)
    assert _directive(local, "User") == ["967:967"]
    assert _directive(local, "PublishPort") == ["127.0.0.1:49376:49376"]
    assert _directive(local, "SuccessExitStatus") == ["143"]
    assert "Secret=materia-agent-tinyfish-api-key" not in local
    assert "TINYFISH_API_KEY" not in local

    assert not (
        repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d/assistant.conf"
    ).exists()
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "d /var/home/assistant" not in tmpfiles
    assert (
        "a+ /var/home/smores/Documents - - - - u:1000:rwx,d:u:1000:rwx,d:u:smores:rwx"
        in tmpfiles.splitlines()
    )
    assert not (repo_root / "components/principals").exists()
    assert not (repo_root / "units/dotfiles/engine/state/scripts/install-agent-account.sh").exists()
    assert not list(
        (repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d").glob("assistant*")
    )
    assert _directive(local, "Tmpfs") == [
        "/tmp:rw,size=64m",
    ]

    volumes = _directive(local, "Volume")
    for expected in (
        "Volume=/srv/files:/srv/files:ro",
        "Volume=/srv/files/todos:/srv/files/todos:rw",
        "Volume=/srv/files/notes:/srv/files/notes:rw",
        "Volume=/srv/files/vault:/srv/files/vault:ro",
        "Volume=/srv/photos:/srv/photos:ro",
        "Volume=/srv/music:/srv/music:ro",
        "Volume=/srv/books:/srv/books:ro",
        "Volume=/srv/email:/opt/data/email:ro",
        "Volume=/srv/calendar:/opt/data/calendar:ro",
        "Volume=/srv/finance:/srv/finance:ro",
        "Volume=/srv/history:/srv/history:ro",
        "Volume=/srv/sdlc:/srv/sdlc:ro",
        "Volume=/var/lib/state/agent/local:/opt/data:z",
    ):
        assert expected in local
    for volume in volumes:
        if volume.startswith(
            ("/srv/files/todos:", "/srv/files/notes:", "/var/lib/state/agent/local:")
        ):
            continue
        if volume.startswith(
            (
                "/srv/files",
                "/srv/photos",
                "/srv/music",
                "/srv/books",
                "/srv/email",
                "/srv/calendar",
                "/srv/finance",
                "/srv/history",
                "/srv/sdlc",
            )
        ):
            assert volume.endswith(":ro"), volume
    assert "/var/home/smores/Documents" not in local
    assert "agent-model.service" in "\n".join(_directive(local, "After"))
    for instance in (
        "raw-files",
        "raw-photos",
        "raw-music",
        "raw-books",
        "raw-email",
        "raw-calendar",
        "raw-finance",
        "raw-history",
        "raw-sdlc",
        "state",
    ):
        assert f"zfs-ready@{instance}.service" in "\n".join(_directive(local, "Requires"))


def test_assistant_model_and_search_proxy(repo_root: Path) -> None:
    model = _text(repo_root, f"{AGENT}/agent-model.container")
    assert _directive(model, "Network") == ["agent-local.network"]
    assert "ReadOnly=true" in _lines(model)
    assert "AddDevice=nvidia.com/gpu=all" in _lines(model)
    assert "SecurityLabelType=nvidia_container_t" in _lines(model)
    requires = "\n".join(_directive(model, "Requires"))
    after = "\n".join(_directive(model, "After"))
    assert "nvidia-cdi.service" in requires
    assert "nvidia-cdi.service" in after
    assert "selinux-nvidia-map.service" in after
    exec_line = "\n".join(_directive(model, "Exec"))
    assert "-fa on -ctk q8_0 -ctv q8_0" in exec_line
    assert "--alias local-agent" in exec_line
    assert "-c 196608 --parallel 3 --kv-unified" in exec_line
    assert "--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU" in exec_line
    assert "/models/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf" in exec_line

    key_mentions = sorted(
        path.relative_to(repo_root).as_posix()
        for path in [
            *(repo_root / MATERIA).glob("*/resources/*.container"),
            *(repo_root / MATERIA).glob("*/resources/*.service"),
            *(repo_root / "components/agent/resources/templates").glob("*"),
        ]
        if path.is_file() and "agent-tinyfish-api-key" in path.read_text(encoding="utf-8")
    )
    assert key_mentions == [f"{AGENT}/agentgateway.container"]


def test_assistant_template_automation_and_removed_seed_and_updater(repo_root: Path) -> None:
    config_text = _text(repo_root, "components/agent/resources/templates/opencode.json")
    config = json.loads(config_text)
    for key in ("title", "summary", "compaction"):
        assert config["agents"][key]["model"] == "local/local-agent"
    assert "apiKey" not in json.dumps(config)
    assert "websearch" not in config
    assert config["mcp"]["servers"] == {
        "gateway": {
            "type": "remote",
            "url": "http://10.89.75.2:18011/assistant/mcp",
            "oauth": False,
        }
    }
    assert config_text.count('"type": "remote"') == 1
    assert "TINYFISH" not in config_text.upper()
    policies = config["policies"]
    assert {"action": "mcp.use", "resource": "tinyfish", "effect": "allow"} not in policies
    assert {"action": "tool.use", "resource": "websearch:*", "effect": "deny"} not in policies
    assert {
        "action": "tool.use",
        "resource": "tinyfish_fetch_content",
        "effect": "deny",
    } not in policies
    assert (repo_root / "components/agent/resources/templates/AGENTS.md").is_file()
    agents_md = _text(repo_root, "components/agent/resources/templates/AGENTS.md")
    assert "TinyFish `search`" in agents_md
    assert "Built-in `websearch`" not in agents_md

    for removed in (
        f"{AGENT}/agent-config.container",
        f"{AGENT}/assistant-opencode-update.sh",
        f"{AGENT}/assistant-opencode-update.service",
        f"{AGENT}/assistant-opencode-update.timer",
    ):
        assert not (repo_root / removed).exists(), removed
    manifest = _text(repo_root, "components/agent/component.toml")
    for removed in (
        "agent-config.service",
        "assistant-opencode-update.service",
        "assistant-opencode-update.timer",
    ):
        assert removed not in manifest
    seed_source = _text(repo_root, "units/boot-helper/src/homelab/boot_helper/server_services.py")
    for removed in ("agent-config-seed", "agent_config_seed", "_render_service"):
        assert removed not in seed_source
    boot_cli = _text(repo_root, "units/boot-helper/src/homelab/boot_helper/cli.py")
    assert "agent-config-seed" not in boot_cli

    automation = _text(repo_root, f"{AGENT}/assistant-automation.sh")
    for needle in (
        "http://127.0.0.1:49376",
        "/api/info",
        "/api/session",
        "/api/experimental/automation",
        "ses_weekly_briefing",
        '"cron": "0 8 * * 1"',
        '"tz": "America/New_York"',
        "/srv/files/notes/",
        "materia-agent-assistant-password",
        '"secret"',
        '"inspect"',
        "--showsecret",
        "opencode:",
    ):
        assert needle in automation, needle
    assert "set -x" not in automation
    assert "TINYFISH" not in automation
    assert "/usr/libexec/homelab/venv/bin/python" in automation
    service = _text(repo_root, f"{AGENT}/assistant-automation.service")
    assert "ExecStart=/var/lib/materia/scripts/assistant-automation.sh" in service
    assert "Requires=agent-local.service" in service
    assert "RemainAfterExit" not in service
    timer = _text(repo_root, f"{AGENT}/assistant-automation.timer")
    assert "OnBootSec=3min" in timer
    assert "OnCalendar=Mon *-*-* 07:30:00 America/New_York" in timer
    assert "WantedBy=timers.target" in timer


def test_retired_general_agent_plane_is_gone(repo_root: Path) -> None:
    for path in (
        f"{AGENT}/agent-general.container",
        f"{AGENT}/agent-general.network",
        f"{AGENT}/agent-proxy.container",
        "units/hosts/server/state/rootfs/usr/share/homelab/agent/general-config.json",
        "units/hosts/server/state/systemd/agent-general.container",
    ):
        assert not (repo_root / path).exists(), path
    manifest = _text(
        repo_root, "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    )
    for name in (
        "agent-hosted-key.yaml",
        "agent-machine-github-token.yaml",
        "agent-1password-service-account.yaml",
        "agent-ui-general-password.yaml",
    ):
        assert name not in manifest


def test_dataset_host_invariants_and_backup_hooks(repo_root: Path) -> None:
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    for directory in (
        "/var/lib/cache/agent/model",
        "/var/lib/cache/immich/media",
        "/var/lib/cache/immich/ml-cache",
        "/var/lib/cache/immich/valkey",
        "/var/lib/state/syncthing/versions",
    ):
        assert not any(line.startswith(f"d {directory} ") for line in tmpfiles.splitlines()), (
            directory
        )
    known_owners = {"root", "0", "1000", "65532"}
    for conf in (repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d").glob("*.conf"):
        known_owners.update(
            re.findall(r"^[ug] ([^ ]+)", conf.read_text(encoding="utf-8"), re.MULTILINE)
        )
    for line in tmpfiles.splitlines():
        fields = line.split()
        if fields and fields[0] in {"d", "Z"}:
            if fields[0] == "d":
                assert fields[3] in known_owners, line

    ml = _text(repo_root, f"{IMMICH}/immich-machine-learning.container")
    for env in (
        "HF_HOME=/cache/huggingface",
        "HF_HUB_CACHE=/cache/huggingface/hub",
        "HF_XET_CACHE=/cache/huggingface/xet",
    ):
        assert f"Environment={env}" in _lines(ml)
    valkey = _text(repo_root, f"{IMMICH}/immich-valkey.container")
    assert "Exec=/bin/sh -c 'exec valkey-server" in valkey
    assert '--save ""' in valkey
    assert "--dir /data --appendonly yes" in valkey
    syncthing = _text(repo_root, f"{MATERIA}/syncthing/resources/syncthing.container")
    assert "Network=host" in _lines(syncthing)
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in _lines(syncthing)
    assert (
        "Requires=zfs-ready@raw-files.service zfs-ready@state.service syncthing-config.service"
        in _lines(syncthing)
    )
    assert not any(line.startswith("PublishPort=") for line in _lines(syncthing))
    assert not any(line.startswith("User=") for line in _lines(syncthing))
    syncthing_laptop = _text(
        repo_root, f"{MATERIA}/syncthing-laptop/resources/syncthing-laptop.container"
    )
    assert "Network=host" in _lines(syncthing_laptop)
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in _lines(syncthing_laptop)
    assert not any(line.startswith("PublishPort=") for line in _lines(syncthing_laptop))

    for target in ("ssd", "hdd", "r2"):
        service = (RENDERED_BACKUPS / f"photos-backup-{target}.service").read_text(encoding="utf-8")
        hook_line = next(
            index
            for index, line in enumerate(service.splitlines())
            if line.startswith("ExecStartPre=/usr/bin/env /var/lib/materia/scripts/immich-dump.sh")
        )
        snap_line = next(
            index
            for index, line in enumerate(service.splitlines())
            if line.startswith("ExecStartPre=/usr/sbin/zfs snapshot tank/raw@resticprofile-photos-")
        )
        assert hook_line < snap_line
        assert "immich-postgres.service" in "\n".join(_directive(service, "Requires"))
    dump_unit = _text(repo_root, f"{IMMICH}/immich-dump.service")
    assert "UMask=0077" in _lines(dump_unit)
    assert "zfs-ready@raw-photos.service" in "\n".join(_directive(dump_unit, "Requires"))
    assert "ExecStart=/var/lib/materia/scripts/immich-dump.sh" in dump_unit
    dump_timer = _text(repo_root, f"{IMMICH}/immich-dump.timer")
    assert "OnCalendar=*-*-* 21:00:00" in _lines(dump_timer)
    backup_timer = (RENDERED_BACKUPS / "backups-backup@.timer").read_text(encoding="utf-8")
    for line in (
        "OnCalendar=daily",
        "Persistent=true",
        "RandomizedDelaySec=900",
        "Unit=%i.service",
    ):
        assert line in _lines(backup_timer)
    manifest = (RENDERED_BACKUPS / "MANIFEST.toml").read_text(encoding="utf-8")
    for target in ("ssd", "hdd", "r2"):
        assert f'Service = "backups-backup@photos-backup-{target}.timer"' in manifest

    server = _text(repo_root, f"{IMMICH}/immich-server.container")
    assert "Environment=IMMICH_MEDIA_LOCATION=/data" in _lines(server)
    assert "Volume=/var/lib/cache/immich/media:/data:z" in _lines(server)
    assert "Volume=/srv/photos:/data/library:z" in _lines(server)
    assert "zfs-ready@cache.service" in "\n".join(_directive(server, "Requires"))
    zfs = _text(repo_root, "units/boot-helper/src/homelab/boot_helper/storage_zfs.py")
    assert "StorageTable.from_env()" in zfs
    assert "from .storage import" in zfs
    assert "table.dataset_owner_for(key)" in zfs
    containerfile = _text(repo_root, "units/hosts/server/image/Containerfile")
    assert "/usr/lib/homelab/tooling-src" not in containerfile


def test_component_quadlets_have_install_and_secret_hygiene(repo_root: Path) -> None:
    for container in sorted((repo_root / MATERIA).glob("*/resources/*.container")):
        text = container.read_text(encoding="utf-8")
        lines = _lines(text)
        assert "[Install]" in lines, container
        assert "WantedBy=multi-user.target" in lines, container
    secrets = set()
    for path in sorted((repo_root / MATERIA).glob("*/resources/*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Secret=" in text:
            for line in text.splitlines():
                if line.startswith("Secret="):
                    secret = line.split("=", 1)[1].split(",", 1)[0]
                    assert secret.startswith("materia-"), (path, line)
                    secrets.add(secret)
            if "type=mount" in text:
                assert "Tmpfs=/run/secrets" in text or "--tmpfs /run/secrets" in text, path
    assert secrets
    manifest = _text(
        repo_root, "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    )
    for secret in secrets:
        name = secret.removeprefix("materia-")
        assert not re.search(rf"^{re.escape(name)}\.yaml\s", manifest, re.MULTILINE), name
    for manifest_path in (repo_root / MATERIA).glob("*/component.toml"):
        component = manifest_path.parent
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        for declared in data.get("Secrets", []):
            found = False
            for file in (component / "resources").rglob("*"):
                if file.is_file() and file.suffix != ".toml":
                    if f"materia-{declared}" in file.read_text(encoding="utf-8"):
                        found = True
                        break
            assert found, (component.name, declared)
            assert not re.search(rf"^{re.escape(declared)}\.yaml\s", manifest, re.MULTILINE), (
                declared
            )
    for retired in (
        "units/hosts/server/state/scripts/quadlet-secrets.sh",
        "units/hosts/server/state/systemd/quadlet-secrets.service",
        "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf.old",
    ):
        assert not (repo_root / retired).exists(), retired


def test_component_manifests_declare_network_consumers(repo_root: Path) -> None:
    agent = tomllib.loads(_text(repo_root, "components/agent/component.toml"))
    immich = tomllib.loads(_text(repo_root, "components/immich/component.toml"))
    collectors = tomllib.loads(_text(repo_root, "components/collectors/component.toml"))
    agent_services = {row["Service"]: row for row in agent["Services"]}
    immich_services = {row["Service"]: row for row in immich["Services"]}
    collectors_services = {row["Service"]: row for row in collectors["Services"]}
    for netfile, services, wanted in (
        ("agent-local.network", agent_services, "agent-local-network.service"),
        ("agent-gateway.network", agent_services, "agent-gateway-network.service"),
        ("agent-immich.network", agent_services, "agent-immich-network.service"),
        ("agent-egress.network", agent_services, "agent-egress-network.service"),
        ("collectors.network", collectors_services, "collectors-network.service"),
        ("immich.network", immich_services, "immich-network.service"),
    ):
        assert wanted in services, wanted
        assert netfile in services[wanted].get("RestartedBy", []), wanted
    expected = {
        "agent-local.network": {
            "agent-local.service",
            "agent-model.service",
        },
        "agent-gateway.network": {
            "agent-local.service",
            "agentgateway.service",
            "agentgateway-egress.service",
            "ffsclient-history.service",
        },
        "agent-immich.network": {"agentgateway.service", "immich-server.service"},
        "agent-egress.network": {"agentgateway-egress.service"},
        "collectors.network": {
            "mbsync.service",
            "vdirsyncer.service",
            "finance.service",
        },
        "immich.network": {
            "immich-postgres.service",
            "immich-valkey.service",
            "immich-machine-learning.service",
            "immich-server.service",
        },
    }
    for netfile, want in expected.items():
        got = {
            name
            for services in (agent_services, immich_services, collectors_services)
            for name, row in services.items()
            if not name.endswith("-network.service") and netfile in row.get("RestartedBy", [])
        }
        assert got == want, (netfile, got)
    for netfile in (
        "agent-local.network",
        "agent-gateway.network",
        "agent-immich.network",
        "agent-egress.network",
        "collectors.network",
    ):
        text = _text(
            repo_root,
            f"{AGENT}/{netfile}"
            if netfile.startswith("agent-")
            else f"{MATERIA}/collectors/resources/{netfile}",
        )
        lines = _lines(text)
        assert "NetworkDeleteOnStop=true" in lines, netfile
        if netfile != "collectors.network":
            assert not any(line.startswith("NetworkName=") for line in lines), netfile
    local = _lines(_text(repo_root, f"{AGENT}/agent-local.network"))
    assert "Options=no_default_route=true" in local
    assert "Internal=true" not in local
    for netfile, subnet in (
        ("agent-gateway.network", "10.89.75.0/24"),
        ("agent-immich.network", "10.89.76.0/24"),
    ):
        lines = _lines(_text(repo_root, f"{AGENT}/{netfile}"))
        assert f"Subnet={subnet}" in lines, netfile
        assert "Options=no_default_route=true" in lines, netfile
        assert "IPv6=false" in lines, netfile
        assert "Internal=true" not in lines, netfile
    collectors_net = _lines(_text(repo_root, f"{MATERIA}/collectors/resources/collectors.network"))
    assert "NetworkName=collectors" in collectors_net
    assert not any(line.startswith(("Subnet=", "Options=")) for line in collectors_net)
    egress_net = _lines(_text(repo_root, f"{AGENT}/agent-egress.network"))
    assert not any(line.startswith(("Subnet=", "Options=")) for line in egress_net)
    immich_net = _lines(_text(repo_root, f"{IMMICH}/immich.network"))
    assert "NetworkDeleteOnStop=true" in immich_net
    assert not any(line.startswith(("NetworkName=", "Options=")) for line in immich_net)


def _runbook_block(runbook: str, marker: str) -> str:
    lines = runbook.splitlines()
    found = False
    collecting = False
    output: list[str] = []
    for line in lines:
        if f"<!-- network-recovery:{marker} -->" in line:
            found = True
            continue
        if not found:
            continue
        if not collecting:
            if line == "```sh":
                collecting = True
            continue
        if line == "```":
            break
        output.append(line)
    assert output, marker
    return "\n".join(output)


def _network_simulation(tmp_path: Path) -> dict[str, Path]:
    sim = tmp_path / "sim"
    bin_dir = sim / "bin"
    state = sim / "state"
    for directory in (bin_dir, state / "bridges", state / "attachments"):
        directory.mkdir(parents=True, exist_ok=True)
    for name in ("events.log", "systemctl.log", "started.log", "stopped.log"):
        (state / name).write_text("", encoding="utf-8")
    _write_exe(bin_dir / "sudo", '#!/bin/sh\nexec "$@"\n')
    _write_exe(
        bin_dir / "systemctl",
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "state=${SIM_STATE:?}\n"
        'printf \'%s\\n\' "$*" >>"$state/systemctl.log"\n'
        "cmd=$1\nshift\n"
        "case $cmd in\n"
        "  start | stop)\n"
        '    for svc in "$@"; do\n'
        "      if [[ $cmd == start ]]; then\n"
        "        bridge=''\n"
        "        case $svc in\n"
        "          agent-local-network.service) bridge=systemd-agent-local ;;\n"
        "          agent-egress-network.service) bridge=systemd-agent-egress ;;\n"
        "          immich-network.service) bridge=systemd-immich ;;\n"
        "        esac\n"
        "        if [[ -n $bridge ]]; then\n"
        '          : >"$state/bridges/$bridge"\n'
        '          printf \'start-network %s\\n\' "$svc" >>"$state/events.log"\n'
        "          continue\n"
        "        fi\n"
        "        need=''\n"
        "        case $svc in\n"
        "          agent-local.service | agent-model.service)\n"
        "            need=systemd-agent-local ;;\n"
        "          immich-postgres.service | immich-valkey.service | immich-machine-learning.service | \\\n"
        "            immich-server.service)\n"
        "            need=systemd-immich ;;\n"
        "        esac\n"
        "        if [[ -n $need && ! -e $state/bridges/$need ]]; then\n"
        '          printf \'systemctl: %s requires missing bridge %s\\n\' "$svc" "$need" >&2\n'
        "          exit 1\n"
        "        fi\n"
        '        printf \'start %s\\n\' "$svc" >>"$state/events.log"\n'
        '        printf \'%s\\n\' "$svc" >>"$state/started.log"\n'
        "      else\n"
        '        printf \'stop %s\\n\' "$svc" >>"$state/events.log"\n'
        '        printf \'%s\\n\' "$svc" >>"$state/stopped.log"\n'
        "      fi\n"
        "    done\n"
        "    ;;\n"
        "  is-active) exit 0 ;;\n"
        "esac\n",
    )
    _write_exe(
        bin_dir / "podman",
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "state=${SIM_STATE:?}\n"
        "cmd=$1\nshift\n"
        "case $cmd in\n"
        "  network)\n"
        "    sub=$1\nshift\n"
        "    case $sub in\n"
        "      exists) [[ -e $state/bridges/${1:-} ]] ;;\n"
        "      inspect)\n"
        "        net=${1:-}\n"
        '        [[ -e $state/bridges/$net ]] || { echo "network $net not found" >&2; exit 125; }\n'
        '        echo "$net {} []" ;;\n'
        "      rm)\n"
        "        net=${1:-}\n"
        "        att=$state/attachments/$net\n"
        '        if [[ -s $att ]]; then echo "Error: network $net has attached containers" >&2; exit 125; fi\n'
        '        rm -f "$state/bridges/$net"\n'
        '        printf \'rm-network %s\\n\' "$net" >>"$state/events.log" ;;\n'
        "      disconnect)\n"
        "        net=$1\n        name=$2\n"
        "        att=$state/attachments/$net\n"
        "        if [[ -f $att ]]; then\n"
        '          grep -v -E "^${name//./\\\\.}([[:space:]]|$)" "$att" >"$att.tmp" || true\n'
        '          mv "$att.tmp" "$att"\n'
        "        fi\n"
        '        printf \'disconnect %s %s\\n\' "$net" "$name" >>"$state/events.log" ;;\n'
        "      *) exit 2 ;;\n"
        "    esac ;;\n"
        "  ps)\n"
        "    net=''\n"
        '    args=("$@")\n'
        "    for ((i = 0; i < ${#args[@]}; i++)); do\n"
        "      if [[ ${args[i]} == --filter && ${args[i + 1]} == network=* ]]; then\n"
        "        net=${args[i + 1]#network=}\n"
        "      fi\n"
        "    done\n"
        '    if [[ -f $state/attachments/$net ]]; then cat "$state/attachments/$net"; fi ;;\n'
        "  rm)\n"
        '    for arg in "$@"; do\n'
        "      case $arg in -*) continue ;; esac\n"
        '      printf \'rm %s\\n\' "$arg" >>"$state/events.log"\n'
        '      for att in "$state"/attachments/*; do\n'
        "        [[ -f $att ]] || continue\n"
        '        grep -v -E "^${arg//./\\\\.}([[:space:]]|$)" "$att" >"$att.tmp" || true\n'
        '        mv "$att.tmp" "$att"\n'
        "      done\n"
        "    done ;;\n"
        "  *) exit 2 ;;\n"
        "esac\n",
    )
    return {"bin": bin_dir, "state": state}


def test_runbook_recovers_missing_shared_network(repo_root: Path, tmp_path: Path) -> None:
    runbook = _text(repo_root, "units/hosts/server/runbook.md")
    section_match = re.search(
        r"^### 5\.28 Shared-network recovery.*?^## 6\. Recover",
        runbook,
        re.MULTILINE | re.DOTALL,
    )
    assert section_match
    section = section_match.group(0)
    for net in (
        "agent-local",
        "agent-gateway",
        "agent-immich",
        "agent-egress",
        "collectors",
        "immich",
    ):
        assert f"`{net}.network`" in section
    for needle in (
        "Recover a missing shared network",
        "Clear a refused network removal",
        "stopped container",
        "foreign container",
        "podman network disconnect",
        "podman ps -a --filter",
    ):
        assert needle in section
    script = _runbook_block(runbook, "missing")
    sim = _network_simulation(tmp_path)
    env = {
        **os.environ,
        "PATH": f"{sim['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
        "SIM_STATE": str(sim["state"]),
    }
    completed = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (sim["state"] / "bridges/systemd-agent-local").exists()
    assert (sim["state"] / "events.log").read_text(encoding="utf-8").splitlines() == [
        "start-network agent-local-network.service",
        "start agent-local.service",
        "start agent-model.service",
    ]
    assert (sim["state"] / "stopped.log").read_text(encoding="utf-8") == ""
    started = (sim["state"] / "started.log").read_text(encoding="utf-8")
    assert not re.search(r"immich|collectors|browser|egress", started)


def test_runbook_blocked_removal_disconnects_foreign_without_deleting(
    repo_root: Path, tmp_path: Path
) -> None:
    runbook = _text(repo_root, "units/hosts/server/runbook.md")
    script = _runbook_block(runbook, "blocked")
    sim = _network_simulation(tmp_path)
    (sim["state"] / "bridges/systemd-agent-local").write_text("", encoding="utf-8")
    (sim["state"] / "attachments/systemd-agent-local").write_text(
        "agent-local running\nagent-model running\nforeign-db Exited (0) 2 hours ago\n",
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "PATH": f"{sim['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
        "SIM_STATE": str(sim["state"]),
    }
    completed = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (sim["state"] / "bridges/systemd-agent-local").exists()
    assert (
        not (sim["state"] / "attachments/systemd-agent-local").read_text(encoding="utf-8").strip()
    )
    assert (
        " ".join(sorted((sim["state"] / "stopped.log").read_text(encoding="utf-8").split()))
        == "agent-local.service agent-model.service"
    )
    assert (
        " ".join(sorted((sim["state"] / "started.log").read_text(encoding="utf-8").split()))
        == "agent-local.service agent-model.service"
    )
    events = (sim["state"] / "events.log").read_text(encoding="utf-8").splitlines()
    assert "disconnect systemd-agent-local foreign-db" in events
    assert "rm-network systemd-agent-local" in events
    assert "rm foreign-db" not in events
    assert "start-network agent-local-network.service" in events
    all_state = (sim["state"] / "started.log").read_text(encoding="utf-8") + (
        sim["state"] / "stopped.log"
    ).read_text(encoding="utf-8")
    assert not re.search(r"immich|browser", all_state)


def test_image_catalog_rows_and_negatives(repo_root: Path, tooling_cli) -> None:
    rows = [
        line
        for line in tooling_cli("quadlet-images", "app-images", check=True).stdout.splitlines()
        if line
    ]
    assert rows
    for row in rows:
        fields = row.split("|")
        name, upstream = fields[0], fields[1]
        if upstream.startswith("built:"):
            built = tooling_cli(
                "quadlet-images", "app-image-built", name, check=True
            ).stdout.strip()
            assert (repo_root / built).is_file(), built
            ref = tooling_cli("quadlet-images", "app-image-ref", name, check=True).stdout.strip()
            assert ref == f"ghcr.io/smores56/homelab/{name}:latest"
        else:
            upstream_ref = tooling_cli(
                "quadlet-images", "app-image-upstream", name, check=True
            ).stdout.strip()
            assert not upstream_ref.startswith("ghcr.io/smores56/homelab/")
            ref = tooling_cli("quadlet-images", "app-image-ref", name, check=True).stdout.strip()
            assert ref == upstream_ref
    assert tooling_cli("quadlet-images", "app-image-ref", "no-such-image").returncode != 0
    assert tooling_cli("quadlet-images", "app-image-upstream", "no-such-image").returncode != 0
    assert (
        tooling_cli(
            "quadlet-images",
            "app-image-matches",
            "ghcr.io/smores56/homelab/immich-server@sha256:" + "a" * 64,
        ).returncode
        != 0
    )
    assert (
        tooling_cli(
            "quadlet-images", "app-image-matches", "ghcr.io/immich-app/immich-server:release"
        ).returncode
        == 0
    )
    assert (
        tooling_cli(
            "quadlet-images", "app-image-matches", "ghcr.io/project-zot/zot:latest"
        ).returncode
        == 0
    )
    assert (
        tooling_cli(
            "quadlet-images",
            "app-image-matches",
            "docker.io/creativeprojects/resticprofile:0.34.0",
        ).returncode
        != 0
    )


def _quadlet_generator() -> str | None:
    for candidate in (
        "/usr/libexec/podman/quadlet",
        "/usr/lib/systemd/system-generators/podman-system-generator",
    ):
        if os.access(candidate, os.X_OK):
            return candidate
    return None


@pytest.mark.skipif(_quadlet_generator() is None, reason="no podman quadlet generator on this host")
def test_podman_quadlet_generator_accepts_component_quadlets(
    repo_root: Path, tmp_path: Path
) -> None:
    generator = _quadlet_generator()
    assert generator is not None
    component = repo_root / MATERIA
    quadlets = sorted(
        [*component.glob("*/resources/*.container"), *component.glob("*/resources/*.network")]
    )
    networks = sorted(component.glob("*/resources/*.network"))
    assert quadlets
    for file in quadlets:
        source_dir = tmp_path / "units"
        out = tmp_path / "out"
        source_dir.mkdir(parents=True, exist_ok=True)
        out.mkdir(parents=True, exist_ok=True)
        (source_dir / file.name).write_bytes(file.read_bytes())
        if file.suffix != ".network":
            for network in networks:
                (source_dir / network.name).write_bytes(network.read_bytes())
        completed = subprocess.run(
            [generator, str(out)],
            env={**os.environ, "QUADLET_UNIT_DIRS": str(source_dir)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, (file, completed.stdout, completed.stderr)
        assert "unsupported key" not in completed.stdout + completed.stderr
        assert "processing encountered some errors" not in completed.stdout + completed.stderr
        assert list(out.iterdir()), file


def test_application_containers_treat_sigterm_stop_as_success(repo_root: Path) -> None:
    for relative in (
        "immich/resources/immich-server.container",
        "immich/resources/immich-postgres.container",
        "immich/resources/immich-valkey.container",
        "immich/resources/immich-machine-learning.container",
        "syncthing/resources/syncthing.container",
        "agent/resources/agent-model.container",
        "agent/resources/agent-local.container",
        "agent/resources/browser.container",
    ):
        lines = _lines(_text(repo_root, f"{MATERIA}/{relative}"))
        assert "SuccessExitStatus=143" in lines, relative


def test_components_own_quadlets_and_no_static_copies_remain(repo_root: Path) -> None:
    assert (repo_root / MATERIA / "opdshelf/resources/opdshelf.container").is_file()
    assert (repo_root / MATERIA / "immich/resources/immich-server.container").is_file()
    assert (repo_root / MATERIA / "syncthing/resources/syncthing.container").is_file()
    assert (repo_root / MATERIA / "syncthing-laptop/resources/syncthing-laptop.container").is_file()
    assert (repo_root / MATERIA / "stremio/resources/stremio.container").is_file()
    assert not (repo_root / MATERIA / "syncthing/resources/Caddyfile").exists()
    assert not (repo_root / MATERIA / "syncthing/resources/syncthing-gui-proxy.container").exists()
    for relative in (
        "units/hosts/server/state/quadlet/opdshelf.container",
        "units/hosts/server/state/quadlet/opdshelf.network",
        "units/hosts/server/state/quadlet/immich-server.container",
        "units/hosts/server/state/quadlet/syncthing.container",
    ):
        assert not (repo_root / relative).exists(), relative
