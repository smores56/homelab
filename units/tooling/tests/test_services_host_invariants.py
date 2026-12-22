"""Static delivery invariants for the migrated server and Tang service scripts."""

from __future__ import annotations

import json
from pathlib import Path

from homelab.tooling.cli import load_commands

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def text(relative: str) -> str:
    parts = Path(relative).parts
    if (
        len(parts) == 5
        and parts[:2] == ("units", "hosts")
        and parts[2] in {"server", "edge", "laptop", "tang"}
        and parts[3:] == ("image", "Containerfile")
    ):
        from homelab.tooling.modules import render_host_text

        return render_host_text(REPO, parts[2])
    return (REPO / relative).read_text(encoding="utf-8")


def test_tooling_exposes_every_service_and_tang_command() -> None:
    commands = load_commands()
    expected = {
        "access-lockdown",
        "agent-config-seed",
        "sops-decrypt",
        "selinux-policy-converge",
        "syncthing-hostcheck",
        "user-password",
        "source-watch",
        "github-backup-git",
        "github-backup-askpass",
        "provision-sd",
        "boot-secrets",
        "tang-render-ignition",
    }
    assert expected <= set(commands)
    assert "secrets-seed" not in commands


def test_server_and_runtime_images_install_tooling_shims() -> None:
    server = text("units/hosts/server/image/Containerfile")
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv" in server
    )
    assert (
        "for command in access-lockdown sops-decrypt "
        "selinux-policy-converge user-password data-health; do" in server
    )
    assert "secrets-seed" not in server
    assert "exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli" in server
    assert "homelab.tooling.cli" not in server
    assert (
        "COPY units/platform/state/modules/boot-helper-runtime/scripts/deploy-page "
        "/usr/libexec/deploy-page" in server
    )
    assert "secrets-index" not in server
    assert "units/materia/state/secrets/vault.yml" not in server
    assert "secrets.index.json" not in server
    runtime = text("units/agents/agent-runtime/image/Containerfile")
    assert (
        "COPY units/tooling/src/homelab/tooling/ /usr/lib/homelab/tooling-src/homelab/tooling/"
        in runtime
    )
    assert (
        "COPY units/boot-helper/src/homelab/boot_helper/ "
        "/usr/lib/homelab/tooling-src/homelab/boot_helper/" in runtime
    )
    assert "for command in source-watch syncthing-hostcheck agent-config-seed; do" in runtime
    assert "github-backup-git" in runtime and "github-backup-askpass" in runtime
    assert "/usr/libexec/github-backup/git" in runtime
    assert "/usr/libexec/github-backup/askpass" in runtime


def test_systemd_units_keep_the_usr_libexec_contract() -> None:
    assert "ExecStart=/usr/libexec/selinux-policy-converge module" in text(
        "units/hosts/server/state/systemd/selinux-nvidia-map.service"
    )
    assert not (REPO / "units/hosts/server/state/systemd/selinux-caddy-proxy.service").exists()
    sops = text("units/hosts/server/state/systemd/sops-decrypt.service")
    assert "ExecStartPre=" not in sops
    assert "secrets-seed" not in sops
    assert "ExecStart=/usr/libexec/sops-decrypt" in sops
    assert "ExecStart=/usr/libexec/user-password" in text(
        "units/hosts/server/state/systemd/user-password.service"
    )


def test_source_watch_roots_config_and_quadlet_contract() -> None:
    config = json.loads(text("units/materia/state/components/agent/templates/watch-roots.json"))
    assert config["roots"] == [{"source": "files", "path": "/srv/files"}]
    quadlet = text("units/materia/state/components/agent/source-watch.container")
    assert "WantedBy=multi-user.target" in quadlet
    assert "Restart=always" in quadlet
    assert "User=1000:1000" in quadlet
    assert "ConditionPathIsDirectory=/srv/files" in quadlet
    assert "zfs-ready@state.service" in quadlet
    assert "agent-config.service" in quadlet
    assert "Volume=/var/lib/state/agent/local/watch:/var/lib/state/agent/local/watch:rw" in quadlet
    assert "Volume=/srv/files:/srv/files:ro" in quadlet
    assert (
        "Volume=/var/lib/materia/components/agent/templates/watch-roots.json:"
        "/var/lib/materia/components/agent/templates/watch-roots.json:ro"
    ) in quadlet
    assert "Exec=--roots /var/lib/materia/components/agent/templates/watch-roots.json" in quadlet
    assert "ReadOnly=true" in quadlet
    assert "DropCapability=ALL" in quadlet
    assert "SecurityLabelDisable=true" in quadlet
    assert 'os.path.join(home, "watch")' in text(
        "units/boot-helper/src/homelab/boot_helper/server_services.py"
    )
    assert "Entrypoint=/usr/libexec/source-watch" in quadlet
    manifest = text("units/materia/state/components/agent/MANIFEST.toml")
    assert 'Service = "source-watch.service"' in manifest


def test_syncthing_hostcheck_quadlet_and_proxy_contract() -> None:
    quadlet = text("units/materia/state/components/syncthing/syncthing-hostcheck.container")
    assert "Type=oneshot" in quadlet
    assert "RemainAfterExit=yes" in quadlet
    assert "Entrypoint=/usr/libexec/syncthing-hostcheck" in quadlet
    assert "syncthing.service" in quadlet
    assert "zfs-ready@state.service" in quadlet
    assert "Network=host" in quadlet
    assert "User=1000:1000" in quadlet
    assert "DropCapability=ALL" in quadlet
    assert "ReadOnly=true" in quadlet
    assert "Volume=/var/lib/state/syncthing/config:/var/lib/state/syncthing/config:ro" in quadlet
    assert "AddCapability=" not in quadlet
    assert "TimeoutStartSec=360" in quadlet
    proxy = text("units/materia/state/components/syncthing/syncthing-gui-proxy.container")
    assert "Image=docker.io/library/caddy:2" in proxy
    assert "Network=host" in proxy
    assert "Requires=syncthing-hostcheck.service" in proxy
    assert "After=" in proxy and "syncthing-hostcheck.service" in proxy
    assert "SecurityLabelDisable=true" in proxy
    assert "selinux-caddy-proxy" not in proxy
    assert "Volume=/var/lib/materia/components/syncthing/Caddyfile:/etc/caddy/Caddyfile:ro" in proxy


def test_tang_image_installs_the_expected_thumbprint_helper() -> None:
    containerfile = text("units/hosts/tang/image/Containerfile")
    assert "python-runtime" not in containerfile
    assert "PYTHON_BASE_IMAGE" not in containerfile
    assert "uv sync" not in containerfile
    assert "/usr/libexec/homelab/venv" not in containerfile
    assert "test -x /usr/libexec/expected-thumbprint" in containerfile
    helper = text("units/hosts/tang/state/rootfs/usr/libexec/expected-thumbprint")
    assert helper.startswith("#!/bin/sh\n")
    assert "python" not in helper
    assert "homelab.tooling" not in helper
    runbook = text("units/hosts/tang/runbook.md")
    assert "sudo /usr/libexec/expected-thumbprint" in runbook
    assert "units/hosts/tang/state/rootfs/usr/libexec/expected-thumbprint" in runbook
    assert "homelab-tooling expected-thumbprint" not in runbook
    assert "homelab-tooling tang-render-ignition --check" in runbook
    assert "homelab-tooling provision-sd" in runbook
    assert "units/hosts/tang/state/scripts/" not in runbook


def test_shared_python_runtime_and_consumers_stay_under_usr() -> None:
    images = sorted(
        {
            *(REPO / "units").glob("*/image/Containerfile"),
            *(REPO / "units").glob("*/*/image/Containerfile"),
        }
    )
    assert images
    for containerfile in images:
        assert "/opt/homelab-python" not in containerfile.read_text(encoding="utf-8"), containerfile
    base = text("units/python-base/image/Containerfile")
    assert "install -d -m 0755 /usr/libexec/homelab/python" in base
    assert "UV_PYTHON_INSTALL_DIR=/usr/libexec/homelab/python" in base
    for host in ("server", "edge", "laptop"):
        containerfile = text(f"units/hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/python "
            "/usr/libexec/homelab/python" in containerfile
        ), host
        assert "site-packages/homelab/boot_helper" in containerfile, host
        assert "find /usr/libexec/homelab/venv -name 'check*.py'" in containerfile, host
        assert "site-packages/homelab/tooling" in containerfile, host
    tang = text("units/hosts/tang/image/Containerfile")
    assert "python-runtime" not in tang
    assert "/usr/libexec/homelab/venv" not in tang
    assert "homelab.tooling" not in tang


def test_server_boot_inputs_exclude_runtime_vault_and_secrets_index() -> None:
    from homelab.tooling.modules import boot_input_files

    inputs = boot_input_files(REPO, "server")
    assert "units/materia/state/secrets/vault.yml" not in inputs
    assert not any(path.startswith("units/materia/state/secrets/") for path in inputs)
    assert "units/secrets/state/index.json" not in inputs
    assert "units/platform/state/modules/boot-secrets/module.toml" in inputs
    assert "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest" in inputs
