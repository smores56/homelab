"""Agent, collector, collection, dataset and network Quadlet invariants."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

MATERIA = "units/materia/state/components"
AGENT = f"{MATERIA}/agent"
HOST_JOBS = f"{MATERIA}/host-jobs"
IMMICH = f"{MATERIA}/immich"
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
    assert _directive(local, "Network") == [
        "agent-local.network",
        "agent-gateway.network:ip=10.89.75.3",
        "agent-proxy.network:ip=10.89.78.3",
    ]
    assert _directive(local, "Secret") == [
        "materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY"
    ]
    environments = _directive(local, "Environment")
    assert "HTTPS_PROXY=http://10.89.78.2:18012" in environments
    assert (
        "NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
        "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2" in environments
    )
    assert _directive(local, "User") == ["967:967"]
    assert _directive(local, "PublishPort") == ["127.0.0.1:49376:49376"]
    assert _directive(local, "SuccessExitStatus") == ["143"]

    assert not (
        repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d/assistant.conf"
    ).exists()
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "d /var/home/assistant" not in tmpfiles
    assert not (repo_root / "units/materia/state/components/principals").exists()
    assert not (repo_root / "units/dotfiles/engine/state/scripts/install-agent-account.sh").exists()
    assert not list(
        (repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d").glob("assistant*")
    )
    assert _directive(local, "Tmpfs") == [
        "/tmp:rw,size=64m",
    ]

    # The assistant writes only todos and notes beside its own home.
    volumes = _directive(local, "Volume")
    for expected in (
        "Volume=/srv/files:/srv/files:ro",
        "Volume=/srv/files/todos:/srv/files/todos:rw",
        "Volume=/srv/files/notes:/srv/files/notes:rw",
        "Volume=/srv/files/vault:/srv/files/vault:ro",
        "Volume=/srv/photos:/srv/photos:ro",
        "Volume=/srv/music:/srv/music:ro",
        "Volume=/srv/books:/srv/books:ro",
        "Volume=/var/lib/state/agent/local:/opt/data:z",
        "Volume=/var/lib/state/agent/feeds:/opt/data/feeds:ro",
    ):
        assert expected in local
    for volume in volumes:
        if volume.startswith(("/srv/files/todos:", "/srv/files/notes:")):
            continue
        if volume.startswith(
            ("/srv/files", "/srv/photos", "/srv/music", "/srv/books", "/var/lib/state/agent/feeds")
        ):
            assert volume.endswith(":ro"), volume
    assert "agent-model.service" in "\n".join(_directive(local, "After"))
    for instance in ("raw-files", "raw-photos", "raw-music", "raw-books", "state"):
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
            *(repo_root / MATERIA).glob("*/*.container"),
            *(repo_root / MATERIA).glob("*/*.service"),
            *(repo_root / "units/materia/state/components/agent/templates").glob("*"),
        ]
        if path.is_file() and "agent-tinyfish-api-key" in path.read_text(encoding="utf-8")
    )
    assert key_mentions == [
        f"{AGENT}/agent-local.container",
        f"{AGENT}/agentgateway-agents.container",
    ]


def test_assistant_config_seed_and_updater(repo_root: Path) -> None:
    config_text = _text(repo_root, "units/materia/state/components/agent/templates/opencode.json")
    config = json.loads(config_text)
    for key in ("title", "summary", "compaction"):
        assert config["agents"][key]["model"] == "local/local-agent"
    assert "apiKey" not in json.dumps(config)
    assert config["websearch"] == {"provider": "tinyfish"}
    assert config["mcp"]["servers"] == {
        "gateway": {
            "type": "remote",
            "url": "http://10.89.75.2:18011/mcp",
            "oauth": False,
            "codemode": False,
        }
    }
    assert config_text.count('"type": "remote"') == 1
    policies = config["policies"]
    assert {"action": "mcp.use", "resource": "tinyfish", "effect": "allow"} not in policies
    assert {"action": "tool.use", "resource": "websearch:*", "effect": "deny"} not in policies
    assert {
        "action": "tool.use",
        "resource": "tinyfish_fetch_content",
        "effect": "deny",
    } not in policies
    assert (repo_root / "units/materia/state/components/agent/templates/AGENTS.md").is_file()

    seed_quadlet = _text(repo_root, f"{AGENT}/agent-config.container")
    assert "Entrypoint=/usr/libexec/agent-config-seed" in _lines(seed_quadlet)
    assert "Before=agent-local.service" in _lines(seed_quadlet)
    assert "Volume=/var/lib/state/agent/local:/var/lib/state/agent/local:rw" in _lines(seed_quadlet)
    assert (
        "Volume=/var/lib/materia/components/agent/templates:"
        "/var/lib/materia/components/agent/templates:ro" in _lines(seed_quadlet)
    )
    assert (
        "Secret=materia-agent-assistant-password,type=mount,target=/run/secrets/agent-assistant-password,uid=0,gid=0,mode=0400"
        in seed_quadlet
    )
    assert "ReadOnly=true" in _lines(seed_quadlet)
    assert "NoNewPrivileges=true" in _lines(seed_quadlet)
    assert "DropCapability=ALL" in _lines(seed_quadlet)
    assert sorted(line for line in _lines(seed_quadlet) if line.startswith("AddCapability=")) == [
        "AddCapability=CHOWN",
        "AddCapability=DAC_OVERRIDE",
        "AddCapability=FOWNER",
    ]
    assert "PodmanArgs=--umask 0077" in _lines(seed_quadlet)

    seed_source = _text(repo_root, "units/boot-helper/src/homelab/boot_helper/server_services.py")
    for needle in (
        'state = "local"',
        "_render_service(service, password)",
        "agent-assistant-password",
        'os.path.join(secrets_dir, "agent-assistant-password")',
        'os.path.join(template_dir, "opencode.json")',
        'os.path.join(template_dir, "AGENTS.md")',
        "os.chmod(service, 0o600)",
        'os.path.join(home, ".local", "state", "opencode")',
        'os.path.join(home, "workspace")',
        'os.path.join(home, "index", "hledger")',
        'os.path.join(home, "quarantine", "firefox-sync")',
    ):
        assert needle in seed_source, needle
    assert "0o444" not in seed_source
    assert "general" not in seed_source
    # Shared opencode.json and AGENTS.md are mounted read-only; the seed only
    # writes the minimal runtime service.json and the hledger account mapping.
    assert "Path(accounts_destination).write_bytes" in seed_source
    assert not any(
        needle in seed_source
        for needle in (
            "copytree",
            "shutil.copy",
            '_install_file(os.path.join(template_dir, "opencode.json"',
            '_install_file(os.path.join(template_dir, "AGENTS.md"',
        )
    )

    updater = _text(repo_root, f"{AGENT}/assistant-opencode-update.sh")
    for needle in (
        "sha256sum -c -",
        "last_good",
        "podman exec agent-local",
        "work=/var/lib/homelab/assistant-update",
        "flock -n 9",
        "systemctl restart agent-local.service",
        "http://127.0.0.1:49376/",
    ):
        assert needle in updater, needle
    assert '"$current/opencode"' not in updater
    updater_unit = _text(repo_root, f"{AGENT}/assistant-opencode-update.service")
    assert "ExecStart=/var/lib/materia/scripts/assistant-opencode-update.sh" in updater_unit
    assert "OnFailure=deploy-page@%n.service" in updater_unit
    manifest = _text(repo_root, f"{AGENT}/MANIFEST.toml")
    assert 'Service = "assistant-opencode-update.timer"' in manifest
    assert 'Service = "assistant-opencode-update.service"' in manifest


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


def test_finance_collection_and_projection(repo_root: Path) -> None:
    finance = _text(repo_root, f"{AGENT}/agent-collect-finance.service")
    starts = [line for line in _lines(finance) if line.startswith(("ExecStart=", "ExecStartPre="))]
    assert len(starts) == 2
    modules = re.findall(r"-m (homelab\.data_plane\.[a-z._]+)", finance)
    assert modules == ["homelab.data_plane.collectors.raw", "homelab.data_plane.derived.hledger"]
    assert finance.count("--secret") == 1
    assert (
        "--secret materia-agent-simplefin-access-url,type=mount,target=/run/secrets/agent-simplefin-access-url,uid=1000,gid=1000,mode=0400"
        in finance
    )
    assert "--feed /feeds/finance" in finance
    assert "--volume /var/lib/state/agent/feeds:/feeds:z" in finance
    assert "--volume /var/lib/state/agent/local/index:/index:z" in finance
    assert "--accounts /index/hledger/accounts.json --out /index/hledger/finance.journal" in finance
    assert (
        _text(repo_root, f"{AGENT}/agent-collect-finance.timer").count(
            "Unit=agent-collect-finance.service"
        )
        == 1
    )


def test_calendar_pass_is_single_stage_with_mounted_secret(repo_root: Path) -> None:
    calendar = _text(repo_root, f"{AGENT}/agent-collect-calendar.service")
    starts = [line for line in _lines(calendar) if line.startswith(("ExecStart=", "ExecStartPre="))]
    assert len(starts) == 1
    assert (
        'Environment="AGENT_COLLECT_ARGS=calendar --url https://caldav.fastmail.com/dav/ '
        "--user sam.mohr@fastmail.com --key-file /run/secrets/agent-fastmail-calendar-password "
        '--feed /feeds/calendar --pages /pages"'
    ) in calendar
    assert "Environment=AGENT_COLLECT_NETWORK=systemd-agent-collect" in _lines(calendar)
    assert calendar.count("--network $AGENT_COLLECT_NETWORK") == 1
    assert "--network systemd-agent-ffs" not in calendar
    assert "--volume /srv/calendar:/pages:z" in calendar
    assert "/replica" not in calendar
    assert "sources/calendar" not in calendar
    assert "--key-file /run/secrets/agent-fastmail-calendar-password" in calendar
    assert "Description=Collect the Fastmail calendars into the calendar feed" in calendar
    assert (
        "materia-agent-fastmail-calendar-password,type=mount,"
        "target=/run/secrets/agent-fastmail-calendar-password,uid=1000,gid=1000,mode=0400"
        in calendar
    )
    assert "--tmpfs /run/secrets:rw,nosuid,nodev,mode=0755" in calendar
    assert "ConditionPathExists=" not in calendar
    assert not re.search(r"session\.gpg|/entities|quarantine", calendar, re.IGNORECASE)
    timer = _text(repo_root, f"{AGENT}/agent-collect-calendar.timer")
    assert "Unit=agent-collect-calendar.service" in _lines(timer)
    assert "Persistent=true" in _lines(timer)
    assert "OnCalendar=*-*-* 00/2:40:00" in _lines(timer)
    assert "Description=Every two hours, collect the Fastmail calendars" in timer


def test_mail_stream_and_sync_stage(repo_root: Path) -> None:
    mail = _text(repo_root, f"{AGENT}/agent-mail-stream.service")
    starts = [line for line in _lines(mail) if line.startswith("ExecStart=")]
    assert len(starts) == 1
    assert mail.count("--network ") == 1
    assert "--network systemd-agent-collect" in mail
    assert "--volume /var/lib/state/agent/feeds:/feeds:z" in mail
    assert "--volume /srv/email:/pages:z" in mail
    assert "-m homelab.data_plane.collectors.stream --root /feeds/mail --pages-root /pages" in mail
    assert "--host imap.fastmail.com --port 993 --user sam.mohr@fastmail.com" in mail
    assert "Description=Stream mail from Fastmail into the mail feed" in mail
    assert "sources/mail" not in mail
    assert "Requires=" in mail and "zfs-ready@state.service" in mail
    assert "After=" in mail and "zfs-ready@state.service" in mail
    assert "--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane" in mail
    assert "--user 1000:1000" in mail
    assert "--cap-drop=all" in mail
    assert (
        "--secret materia-agent-fastmail-mail-password,type=mount,"
        "target=/run/secrets/agent-fastmail-mail-password,uid=1000,gid=1000,mode=0400" in mail
    )
    assert "--password-file /run/secrets/agent-fastmail-mail-password" in mail
    assert "ConditionPathExists=" not in mail
    assert not re.search(r"cert\.pem|--ca-file", mail)
    assert not re.search(r"--volume [^ ]*quarantine", mail)
    assert "Restart=on-failure" in _lines(mail)
    assert "Type=simple" in _lines(mail)
    assert "WantedBy=multi-user.target" in _lines(mail)
    manifest = _text(repo_root, f"{AGENT}/MANIFEST.toml")
    assert 'Service = "agent-mail-stream.service"' in manifest
    assert 'Service = "agent-collect-sync.timer"' in manifest
    sync_timer = _text(repo_root, f"{AGENT}/agent-collect-sync.timer")
    assert "WantedBy=timers.target" in _lines(sync_timer)
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "agent-collect-sync.timer" not in tmpfiles
    assert "agent-mail-stream.service" not in _text(
        repo_root, "units/hosts/server/image/Containerfile"
    )
    assert "publish_mail" not in _text(
        repo_root, "units/agents/data-plane/src/homelab/data_plane/__init__.py"
    )
    for path in (repo_root / "units/agents/data-plane/src/homelab/data_plane/collectors").rglob(
        "*.py"
    ):
        assert "publish_mail" not in path.read_text(encoding="utf-8"), path


def test_retired_fastmail_jmap_token_and_adapter_are_absent(repo_root: Path) -> None:
    component = repo_root / AGENT
    for path in sorted(component.iterdir()):
        if path.is_file() and path.suffix in {".container", ".service", ".yaml"}:
            text = path.read_text(encoding="utf-8")
            assert "materia-agent-fastmail-api-token" not in text, path
            assert "agent-fastmail-app-password" not in text, path
    assert not (repo_root / f"{AGENT}/gateway/fastmail.openapi.json").exists()
    assert not (repo_root / f"{AGENT}/agent-jmap.container").exists()
    assert not (repo_root / f"{AGENT}/agent-jmap.network").exists()
    assert not (repo_root / "units/agents/agent-jmap").exists()
    assert "fastmail" not in _text(repo_root, f"{AGENT}/gateway/config.yaml").lower()


def test_fastmail_app_passwords_mount_only_in_their_collectors(repo_root: Path) -> None:
    component = repo_root / AGENT
    mail = sorted(
        path.name
        for path in component.iterdir()
        if path.is_file()
        and path.suffix in {".container", ".service"}
        and "materia-agent-fastmail-mail-password" in path.read_text(encoding="utf-8")
    )
    calendar = sorted(
        path.name
        for path in component.iterdir()
        if path.is_file()
        and path.suffix in {".container", ".service"}
        and "materia-agent-fastmail-calendar-password" in path.read_text(encoding="utf-8")
    )
    assert mail == ["agent-mail-stream.service"]
    assert calendar == ["agent-collect-calendar.service"]


def test_fastmail_collectors_are_gated_on_the_owner_migration(repo_root: Path) -> None:
    manifest = tomllib.loads(_text(repo_root, f"{AGENT}/MANIFEST.toml"))
    assert manifest["Secrets"] == [
        "agent-assistant-password",
        "agent-coding-github-token",
        "agent-coding-password",
        "agent-immich-api-key",
        "agent-simplefin-access-url",
        "agent-tinyfish-api-key",
    ]
    assert "agent-fastmail-mail-password" not in manifest["Secrets"]
    assert "agent-fastmail-calendar-password" not in manifest["Secrets"]
    rows = {row["Service"]: row for row in manifest["Services"]}
    assert rows["agent-collect-calendar.service"]["State"] == "lazy"
    assert rows["agent-collect-calendar.service"]["Disabled"] is True
    assert rows["agent-collect-calendar.service"]["Oneshot"] is True
    assert rows["agent-collect-calendar.timer"]["Disabled"] is True
    assert rows["agent-mail-stream.service"]["Disabled"] is True
    docs = _text(repo_root, "docs/secrets.md")
    for needle in (
        "owner-migration gated",
        "components.agent.agent-fastmail-mail-password",
        "components.agent.agent-fastmail-calendar-password",
    ):
        assert needle in docs, needle


def test_collector_services_have_standalone_shapes(repo_root: Path) -> None:
    component = repo_root / AGENT
    expected = {
        "sync": ("*-*-* *:00/15:00", "600"),
        "calendar": ("*-*-* 00/2:40:00", "900"),
        "finance": ("*-*-* 06:30:00", "300"),
    }
    assert sorted(path.name for path in component.glob("agent-collect-*.service")) == sorted(
        f"agent-collect-{name}.service" for name in expected
    )
    assert sorted(path.name for path in component.glob("agent-collect-*.timer")) == sorted(
        f"agent-collect-{name}.timer" for name in expected
    )
    assert not list((repo_root / "units/hosts/server/state/systemd").glob("agent-collect*"))
    for name, (schedule, timeout) in expected.items():
        service = component / f"agent-collect-{name}.service"
        timer = component / f"agent-collect-{name}.timer"
        text = service.read_text(encoding="utf-8")
        timer_text = timer.read_text(encoding="utf-8")
        assert "Type=oneshot" in text
        assert f"TimeoutStartSec={timeout}" in text
        assert f"Unit=agent-collect-{name}.service" in timer_text
        assert f"OnCalendar={schedule}" in timer_text
        assert "Persistent=true" in timer_text
        assert "WantedBy=timers.target" in timer_text
        assert f'Service = "agent-collect-{name}.service"' in _text(
            repo_root, f"{AGENT}/MANIFEST.toml"
        )
        assert f'Service = "agent-collect-{name}.timer"' in _text(
            repo_root, f"{AGENT}/MANIFEST.toml"
        )
        assert "ghcr.io/smores56/homelab/agent-runtime:latest" in text
        assert "agent-runtime@sha256" not in text
        assert (
            'Environment="AGENT_COLLECT_ENV=--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane --env PYTHONDONTWRITEBYTECODE=1"'
            in text
        )
        hardening = next(
            line
            for line in _lines(text)
            if line.startswith('Environment="AGENT_COLLECT_HARDENING=')
        )
        for flag in (
            "--read-only",
            "--cap-drop=all",
            "--security-opt no-new-privileges",
            "--user 1000:1000",
        ):
            assert flag in hardening
        assert "${AGENT_COLLECT_" not in text and "$AGENT_COLLECT_" in text
        assert text.count("--volume /var/lib/state/agent/feeds:/feeds:z") == 1
        assert "/replica" not in text
        assert "Requires=" in text and "zfs-ready@state.service" in text
        assert "agent-config.service" in text
        assert "After=" in text and "zfs-ready@state.service" in text
        assert "agent-config.service" in text
        stages = re.findall(r"^ExecStart(?:Pre)?=.*$", text, re.MULTILINE)
        for stage in stages:
            assert "--rm --replace --name " in stage
        assert (
            text.count("--entrypoint python3")
            == sum(1 for line in _lines(text) if line.startswith("ExecStart") and line.strip())
            or name == "sync"
        )
        assert text.count("$AGENT_COLLECT_ENV") >= 1

    sync = _text(repo_root, f"{AGENT}/agent-collect-sync.service")
    assert sync.count("--network systemd-agent-ffs") == 1
    assert sync.count("--network $AGENT_COLLECT_NETWORK") == 1
    assert "HTTPS_PROXY=http://10.89.73.2:3128" in sync
    assert "https_proxy=http://10.89.73.2:3128" in sync
    assert "--entrypoint /usr/local/bin/ffsclient" in sync
    assert "list history --decoded --format json --minimized-json" in sync
    assert "--volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:z" in sync
    assert "--sessionfile /sync/session.secret" in sync
    assert (
        "AGENT_COLLECT_SOURCE=--volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:ro"
        in sync
    )
    for name in ("notes", "tasks", "photos", "music", "media", "mail"):
        assert not list(component.glob(f"agent-collect*{name}*"))


def test_collector_manifest_entries_and_timers(repo_root: Path) -> None:
    manifest_text = _text(repo_root, f"{AGENT}/MANIFEST.toml")
    data = tomllib.loads(manifest_text)
    services = {row["Service"]: row for row in data["Services"]}
    for name in ("sync", "calendar", "finance"):
        service_row = services[f"agent-collect-{name}.service"]
        assert service_row["Type"] == "unit"
        assert service_row["State"] == "lazy"
        assert service_row["Disabled"] is True
        assert service_row["Oneshot"] is True
        timer_row = services[f"agent-collect-{name}.timer"]
        assert timer_row["Type"] == "unit"
    assert 'Service = "agent-collect@' not in manifest_text
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert not re.search(r"agent-collect@|agent-collect-[a-z]+\.(timer|service) -", tmpfiles)


def test_dataset_host_invariants_and_backup_hooks(repo_root: Path) -> None:
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    for directory in (
        "/var/lib/cache/agent/model",
        "/var/lib/cache/immich/media",
        "/var/lib/cache/immich/ml-cache",
        "/var/lib/cache/immich/valkey",
        "/var/lib/state/syncthing/versions",
    ):
        line = next(line for line in tmpfiles.splitlines() if line.startswith(f"d {directory} "))
        assert line.split()[2:5] == ["0750", "1000", "1000"], line
    for directory in ("/var/lib/cache/mbx-cache", "/var/lib/cache/mbx-cache/blobs"):
        line = next(line for line in tmpfiles.splitlines() if line.startswith(f"d {directory} "))
        assert line.split()[2:5] == ["0750", "65532", "65532"], line
    known_owners = {"root", "0", "1000", "65532"}
    for conf in (repo_root / "units/hosts/server/state/rootfs/etc/sysusers.d").glob("*.conf"):
        known_owners.update(
            re.findall(r"^[ug] ([^ ]+)", conf.read_text(encoding="utf-8"), re.MULTILINE)
        )
    for line in tmpfiles.splitlines():
        fields = line.split()
        if fields and fields[0] == "d":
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
    syncthing = _text(repo_root, f"{MATERIA}/syncthing/syncthing.container")
    assert "Network=host" in _lines(syncthing)
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in _lines(syncthing)
    assert (
        "Requires=zfs-ready@raw-files.service zfs-ready@state.service syncthing-config.service"
        in _lines(syncthing)
    )
    assert not any(line.startswith("PublishPort=") for line in _lines(syncthing))
    assert not any(line.startswith("User=") for line in _lines(syncthing))
    syncthing_laptop = _text(repo_root, f"{MATERIA}/syncthing-laptop/syncthing-laptop.container")
    assert "Network=host" in _lines(syncthing_laptop)
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in _lines(syncthing_laptop)
    assert not any(line.startswith("PublishPort=") for line in _lines(syncthing_laptop))

    backups = f"{MATERIA}/backups"
    for target in ("ssd", "hdd", "r2"):
        service = _text(repo_root, f"{backups}/photos-backup-{target}.service")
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
    backup_timer = _text(repo_root, f"{backups}/backups-backup@.timer")
    for line in (
        "OnCalendar=daily",
        "Persistent=true",
        "RandomizedDelaySec=900",
        "Unit=%i.service",
    ):
        assert line in _lines(backup_timer)
    manifest = _text(repo_root, f"{backups}/MANIFEST.toml")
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
    for container in sorted((repo_root / MATERIA).glob("*/*.container")):
        text = container.read_text(encoding="utf-8")
        lines = _lines(text)
        assert "[Install]" in lines, container
        assert "WantedBy=multi-user.target" in lines, container
    secrets = set()
    for path in sorted((repo_root / MATERIA).glob("*/*")):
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
    for manifest_path in (repo_root / MATERIA).glob("*/MANIFEST.toml"):
        component = manifest_path.parent
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        for declared in data.get("Secrets", []):
            found = False
            for file in component.iterdir():
                if file.is_file() and file.name != "MANIFEST.toml" and not file.suffix == ".toml":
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
    agent = tomllib.loads(_text(repo_root, f"{AGENT}/MANIFEST.toml"))
    immich = tomllib.loads(_text(repo_root, f"{IMMICH}/MANIFEST.toml"))
    agent_services = {row["Service"]: row for row in agent["Services"]}
    immich_services = {row["Service"]: row for row in immich["Services"]}
    for netfile, services, wanted in (
        ("agent-local.network", agent_services, "agent-local-network.service"),
        ("agent-gateway.network", agent_services, "agent-gateway-network.service"),
        ("agent-proxy.network", agent_services, "agent-proxy-network.service"),
        ("agent-tools.network", agent_services, "agent-tools-network.service"),
        ("agent-tools-egress.network", agent_services, "agent-tools-egress-network.service"),
        ("agent-immich.network", agent_services, "agent-immich-network.service"),
        ("agent-egress.network", agent_services, "agent-egress-network.service"),
        ("agent-collect.network", agent_services, "agent-collect-network.service"),
        ("agent-ffs.network", agent_services, "agent-ffs-network.service"),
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
        },
        "agent-proxy.network": {"agent-local.service", "agentgateway-egress.service"},
        "agent-tools.network": {
            "agentgateway-agents.service",
        },
        "agent-tools-egress.network": {
            "agentgateway-agents.service",
            "agentgateway-agents-egress.service",
        },
        "agent-immich.network": {"agentgateway.service", "immich-server.service"},
        "agent-egress.network": {
            "agentgateway-egress.service",
            "agentgateway-agents-egress.service",
        },
        "agent-collect.network": {
            "agent-egress-proxy.service",
            "agent-collect-calendar.service",
            "agent-collect-finance.service",
            "agent-mail-stream.service",
        },
        "agent-ffs.network": {
            "agent-egress-proxy.service",
            "agent-collect-sync.service",
            "agent-collect-calendar.service",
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
            for services in (agent_services, immich_services)
            for name, row in services.items()
            if not name.endswith("-network.service") and netfile in row.get("RestartedBy", [])
        }
        assert got == want, (netfile, got)
    for netfile in (
        "agent-local.network",
        "agent-gateway.network",
        "agent-proxy.network",
        "agent-tools.network",
        "agent-tools-egress.network",
        "agent-immich.network",
        "agent-collect.network",
        "agent-egress.network",
        "agent-ffs.network",
    ):
        text = _text(repo_root, f"{AGENT}/{netfile}")
        lines = _lines(text)
        assert "NetworkDeleteOnStop=true" in lines, netfile
        assert not any(line.startswith("NetworkName=") for line in lines), netfile
    local = _lines(_text(repo_root, f"{AGENT}/agent-local.network"))
    assert "Options=no_default_route=true" in local
    assert "Internal=true" not in local
    for netfile, subnet in (
        ("agent-gateway.network", "10.89.75.0/24"),
        ("agent-proxy.network", "10.89.78.0/24"),
        ("agent-tools.network", "10.89.79.0/24"),
        ("agent-tools-egress.network", "10.89.80.0/24"),
        ("agent-immich.network", "10.89.76.0/24"),
    ):
        lines = _lines(_text(repo_root, f"{AGENT}/{netfile}"))
        assert f"Subnet={subnet}" in lines, netfile
        assert "Options=no_default_route=true" in lines, netfile
        assert "IPv6=false" in lines, netfile
        assert "Internal=true" not in lines, netfile
    ffs = _lines(_text(repo_root, f"{AGENT}/agent-ffs.network"))
    assert "Subnet=10.89.73.0/24" in ffs and "Internal=true" in ffs
    for netfile in ("agent-collect.network", "agent-egress.network"):
        lines = _lines(_text(repo_root, f"{AGENT}/{netfile}"))
        assert not any(line.startswith(("Subnet=", "Options=")) for line in lines), netfile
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
        "          agent-collect-network.service) bridge=systemd-agent-collect ;;\n"
        "          agent-ffs-network.service) bridge=systemd-agent-ffs ;;\n"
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
        "          agent-egress-proxy.service | agent-mail-stream.service | \\\n"
        "            agent-collect-calendar.service | agent-collect-finance.service | agent-collect-sync.service)\n"
        "            need=systemd-agent-collect ;;\n"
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
        "agent-proxy",
        "agent-immich",
        "agent-collect",
        "agent-egress",
        "agent-ffs",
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
    assert not re.search(r"immich|collect|browser|egress", started)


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
    build_cache = _text(repo_root, f"{MATERIA}/build-cache/build-cache.container")
    assert "Image=ghcr.io/jdx/mbx-cache@sha256:" in build_cache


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
    quadlets = sorted([*component.glob("*/*.container"), *component.glob("*/*.network")])
    networks = sorted(component.glob("*/*.network"))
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
        "immich/immich-server.container",
        "immich/immich-postgres.container",
        "immich/immich-valkey.container",
        "immich/immich-machine-learning.container",
        "syncthing/syncthing.container",
        "agent/agent-model.container",
        "agent/agent-local.container",
        "agent/browser.container",
    ):
        lines = _lines(_text(repo_root, f"{MATERIA}/{relative}"))
        assert "SuccessExitStatus=143" in lines, relative


def test_components_own_quadlets_and_no_static_copies_remain(repo_root: Path) -> None:
    assert (repo_root / MATERIA / "opdshelf/opdshelf.container").is_file()
    assert (repo_root / MATERIA / "immich/immich-server.container").is_file()
    assert (repo_root / MATERIA / "syncthing/syncthing.container").is_file()
    assert (repo_root / MATERIA / "syncthing-laptop/syncthing-laptop.container").is_file()
    assert (repo_root / MATERIA / "stremio/stremio.container").is_file()
    assert not (repo_root / MATERIA / "syncthing/Caddyfile").exists()
    assert not (repo_root / MATERIA / "syncthing/syncthing-gui-proxy.container").exists()
    for relative in (
        "units/hosts/server/state/quadlet/opdshelf.container",
        "units/hosts/server/state/quadlet/opdshelf.network",
        "units/hosts/server/state/quadlet/immich-server.container",
        "units/hosts/server/state/quadlet/syncthing.container",
    ):
        assert not (repo_root / relative).exists(), relative
