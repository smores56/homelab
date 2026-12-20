"""Static delivery invariants for the migrated server and Tang service scripts."""

from __future__ import annotations

import json
from pathlib import Path

from homelab.tooling.cli import load_commands

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def test_tooling_exposes_every_service_and_tang_command() -> None:
    commands = load_commands()
    expected = {
        "access-lockdown",
        "agent-config-seed",
        "secrets-seed",
        "sops-decrypt",
        "selinux-policy-converge",
        "syncthing-hostcheck",
        "user-password",
        "source-watch",
        "github-backup-git",
        "github-backup-askpass",
        "expected-thumbprint",
        "provision-sd",
        "tang-render-ignition",
    }
    assert expected <= set(commands)


def test_server_and_runtime_images_install_tooling_shims() -> None:
    server = text("units/hosts/server/image/Containerfile")
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv" in server
    )
    assert (
        "for command in access-lockdown secrets-seed sops-decrypt "
        "selinux-policy-converge user-password; do" in server
    )
    assert "exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli" in server
    runtime = text("units/agents/agent-runtime/image/Containerfile")
    assert (
        "COPY units/tooling/src/homelab/tooling/ /usr/lib/homelab/tooling-src/homelab/tooling/"
        in runtime
    )
    assert "for command in source-watch syncthing-hostcheck agent-config-seed; do" in runtime
    assert "github-backup-git" in runtime and "github-backup-askpass" in runtime
    assert "/usr/libexec/github-backup/git" in runtime
    assert "/usr/libexec/github-backup/askpass" in runtime


def test_systemd_units_keep_the_usr_libexec_contract() -> None:
    assert "ExecStart=/usr/libexec/selinux-policy-converge module" in text(
        "units/hosts/server/state/systemd/selinux-nvidia-map.service"
    )
    assert "ExecStart=/usr/libexec/selinux-policy-converge ports" in text(
        "units/hosts/server/state/systemd/selinux-caddy-proxy.service"
    )
    sops = text("units/hosts/server/state/systemd/sops-decrypt.service")
    assert "ExecStartPre=/usr/libexec/secrets-seed" in sops
    assert "ExecStart=/usr/libexec/sops-decrypt" in sops
    assert "ExecStart=/usr/libexec/user-password" in text(
        "units/hosts/server/state/systemd/user-password.service"
    )


def test_source_watch_roots_config_and_quadlet_contract() -> None:
    config = json.loads(
        text("units/hosts/server/state/rootfs/usr/share/homelab/agent/watch-roots.json")
    )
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
    assert "ReadOnly=true" in quadlet
    assert "DropCapability=ALL" in quadlet
    assert "SecurityLabelDisable=true" in quadlet
    assert 'os.path.join(home, "watch")' in text(
        "units/tooling/src/homelab/tooling/server_services.py"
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
    proxy = text("units/materia/state/components/syncthing/syncthing-gui-proxy.service")
    assert "Requires=syncthing-hostcheck.service" in proxy
    assert "After=" in proxy and "syncthing-hostcheck.service" in proxy
    assert "Requires=selinux-caddy-proxy.service" in proxy


def test_tang_image_installs_the_expected_thumbprint_shim() -> None:
    containerfile = text("units/hosts/tang/image/Containerfile")
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
        in containerfile
    )
    assert (
        "exec /usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli expected-thumbprint"
        in containerfile
    )
    assert "test -x /usr/libexec/expected-thumbprint" in containerfile
    runbook = text("units/hosts/tang/runbook.md")
    assert "sudo /usr/libexec/expected-thumbprint" in runbook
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
    for host in ("server", "edge", "laptop", "tang"):
        containerfile = text(f"units/hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/python "
            "/usr/libexec/homelab/python" in containerfile
        ), host
