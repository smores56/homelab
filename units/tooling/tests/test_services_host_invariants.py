"""Static delivery invariants for the migrated server and Tang service scripts."""

from __future__ import annotations

from pathlib import Path

from homelab.tooling.cli import load_commands

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def test_tooling_exposes_the_kept_commands_and_dropped_modules_are_gone() -> None:
    commands = load_commands()
    expected = {
        "access-lockdown",
        "aggregate-check",
        "backups",
        "boot-inputs",
        "boot-secrets",
        "build-check",
        "build-image",
        "change-impact",
        "check-action-pins",
        "check-notify",
        "check-plane-graph",
        "check-pr-secret-boundary",
        "check-sops-drift",
        "check-tofu-providers",
        "deploy-page",
        "edge-bootstrap",
        "filter-affected-tasks",
        "github-backup-git",
        "github-backup-askpass",
        "install-ci-tools",
        "notify-sync",
        "plan-check",
        "plan-publish",
        "publish-inputs",
        "publish-plan",
        "publish-scope",
        "quadlet-images",
        "refresh-pins",
        "render-ignition",
        "secrets-check",
        "secrets-index",
        "secrets-operator",
        "sops-decrypt",
        "tofu-cloudflare",
        "update-restart",
        "user-password",
        "verify-caa",
        "verify-image",
    }
    assert expected <= set(commands)
    for dropped in (
        "agent-config-seed",
        "verify-fleet",
        "source-watch",
        "provision-sd",
        "tang-render-ignition",
        "check-home-layout",
        "check-ci-owner-guard",
        "agent-runtime-drill",
        "access-bootstrap",
    ):
        assert dropped not in commands
    tooling = REPO / "units/tooling/src/homelab/tooling"
    for module in (
        "modules.py",
        "home_layout.py",
        "check_ci_owner_guard.py",
        "check_home_layout.py",
        "verify_fleet.py",
        "source_watch.py",
        "agent_runtime_drill.py",
        "access_bootstrap.py",
        "tang_scripts.py",
    ):
        assert not (tooling / module).exists(), module


def test_server_and_edge_images_install_only_boot_helper_shims() -> None:
    for host in ("server", "edge", "laptop"):
        containerfile = text(f"units/hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
            in containerfile
        )
        assert containerfile.count("homelab.tooling.cli") == 1
        assert "homelab.tooling.cli build-check" in containerfile
        assert "secrets-seed" not in containerfile
        assert "secrets-index" not in containerfile
        assert "units/materia/state/secrets/vault.yml" not in containerfile
        assert "/usr/libexec/homelab/venv/bin/python" in containerfile
        assert "secrets.index.json" not in containerfile
    server = text("units/hosts/server/image/Containerfile")
    assert "exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli" in server
    assert (
        "for command in access-lockdown sops-decrypt "
        "selinux-policy-converge user-password data-health; do" in server
    )
    assert "COPY units/platform/state/scripts/deploy-page /usr/libexec/deploy-page" in server
    for removed in (
        "units/agents/agent-runtime/image/Containerfile",
        "units/agents/assistant/image/Containerfile",
        "units/agents/browser/image/Containerfile",
        "units/python-base/image/Containerfile",
    ):
        assert not (REPO / removed).exists(), removed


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


def test_collectors_component_services_and_images_contract() -> None:
    manifest = text("units/materia/state/components/collectors/MANIFEST.toml")
    assert "Secrets = []" in manifest
    for service in (
        "mbsync.service",
        "vdirsyncer.service",
        "finance.service",
        "ffsclient-history.service",
        "beets-import.service",
    ):
        assert f'Service = "{service}"' in manifest
    for timer in ("mbsync.timer", "vdirsyncer.timer", "finance.timer", "ffsclient-history.timer"):
        assert f'Service = "{timer}"' in manifest
    assert not (REPO / "units/materia/state/components/collectors/beets-import.timer").exists()
    mbsync = text("units/materia/state/components/collectors/mbsync.service")
    vdirsyncer = text("units/materia/state/components/collectors/vdirsyncer.service")
    finance = text("units/materia/state/components/collectors/finance.service")
    ffsclient = text("units/materia/state/components/collectors/ffsclient-history.service")
    beets = text("units/materia/state/components/collectors/beets-import.service")
    assert "docker.io/theohbrothers/docker-isync:1.5.1" in mbsync
    assert "docker.io/bleala/vdirsyncer:2.7.1" in vdirsyncer
    assert "docker.io/dastapov/hledger:2.0" in finance
    assert "ghcr.io/smores56/homelab/ffsclient:latest" in ffsclient
    assert "docker.io/linuxserver/beets:2.15.0" in beets
    assert "ConditionPathExists=/var/lib/state/collectors/ffs/session.secret" in ffsclient
    for path in (
        "units/materia/state/components/agent/agent-collect-sync.service",
        "units/materia/state/components/agent/agent-collect-calendar.service",
        "units/materia/state/components/agent/agent-collect-finance.service",
        "units/materia/state/components/agent/agent-mail-stream.service",
        "units/materia/state/components/agent/source-watch.container",
        "units/agents/data-plane",
        "units/agents/agent-jmap",
        "units/agents/agent-egress",
    ):
        assert not (REPO / path).exists(), path


def test_syncthing_system_containers_and_declarative_config_contract() -> None:
    server = text("units/materia/state/components/syncthing/syncthing.container")
    assert "Image=docker.io/syncthing/syncthing:latest" in server
    assert "Network=host" in server
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in server
    assert (
        "Requires=zfs-ready@raw-files.service zfs-ready@state.service syncthing-config.service"
        in server
    )
    assert "ExecStart=/var/lib/materia/scripts/syncthing-config.sh" in text(
        "units/materia/state/components/syncthing/syncthing-config.service"
    )
    assert "syncthing-config.sh" in text("units/materia/state/components/syncthing/MANIFEST.toml")
    assert (REPO / "units/materia/state/components/syncthing/config.xml.gotmpl").is_file()
    assert not (REPO / "units/materia/state/components/syncthing/Caddyfile").exists()
    assert not (
        REPO / "units/materia/state/components/syncthing/syncthing-hostcheck.container"
    ).exists()
    assert not (
        REPO / "units/materia/state/components/syncthing/syncthing-gui-proxy.container"
    ).exists()

    laptop = text("units/materia/state/components/syncthing-laptop/syncthing-laptop.container")
    assert "Image=docker.io/syncthing/syncthing:latest" in laptop
    assert "Network=host" in laptop
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in laptop
    assert "Requires=syncthing-laptop-config.service" in laptop
    assert "ExecStart=/var/lib/materia/scripts/syncthing-laptop-config.sh" in text(
        "units/materia/state/components/syncthing-laptop/syncthing-laptop-config.service"
    )
    assert (REPO / "units/materia/state/components/syncthing-laptop/config.xml.gotmpl").is_file()


def test_tang_bootc_image_and_publish_pipeline_are_gone() -> None:
    assert not (REPO / "units/hosts/tang/image").exists()
    for name in ("publish.yml", "publish-bootc.yml", "publish-image.yml", "publish-sysext.yml"):
        workflow = REPO / ".github/workflows" / name
        assert "tang" not in workflow.read_text(encoding="utf-8").lower(), name
    assert not (REPO / "units/platform/state/containers/cosign.pub").exists()
    assert not (REPO / "units/platform/state/containers/policy.d").exists()
    assert not (REPO / "units/platform/state/containers/registries.d").exists()
    assert not (REPO / "units/platform/state/containers/render-policy.sh").exists()


def test_inline_python_runtime_and_consumers_stay_under_usr() -> None:
    images = sorted(
        {
            *(REPO / "units").glob("*/image/Containerfile"),
            *(REPO / "units").glob("*/*/image/Containerfile"),
        }
    )
    assert images
    for containerfile in images:
        content = containerfile.read_text(encoding="utf-8")
        assert "/opt/homelab-python" not in content, containerfile
        assert "python-base" not in content, containerfile
        assert "PYTHON_BASE_IMAGE" not in content, containerfile
    assert not (REPO / "units/python-base").exists()
    for host in ("server", "edge", "laptop"):
        containerfile = text(f"units/hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/python "
            "/usr/libexec/homelab/python" in containerfile
        ), host
        assert "site-packages/homelab/boot_helper" in containerfile, host
        assert "find /usr/libexec/homelab/venv -name 'check*.py'" in containerfile, host
        assert "site-packages/homelab/tooling" in containerfile, host
        assert "FROM ${UV_IMAGE} AS uv" in containerfile
        assert "FROM ${DEBIAN_IMAGE} AS python-runtime" in containerfile
    recovery = text("units/recovery/image/Containerfile")
    assert "FROM ${UV_IMAGE} AS uv" in recovery
    assert "FROM ${DEBIAN_IMAGE} AS python-runtime" in recovery
    assert "FROM python-runtime AS image" in recovery
    assert not (REPO / "units/hosts/tang/image").exists()


def test_server_boot_inputs_use_committed_static_inputs_only() -> None:
    from homelab.tooling._publish import boot_input_files

    inputs = boot_input_files(REPO, "server")
    assert "units/materia/state/secrets/vault.yml" not in inputs
    assert not any(path.startswith("units/materia/state/secrets/") for path in inputs)
    assert "units/secrets/state/index.json" not in inputs
    assert "units/hosts/server/image/Containerfile" in inputs
    assert "units/platform/state/containers/policy.json" in inputs
    assert "units/platform/state/systemd/boot-counter.service" in inputs
    assert "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest" in inputs
    for removed in (
        "units/hosts/server/image/modules.txt",
        "units/platform/state/modules/boot-secrets/module.toml",
        "units/platform/state/hosts.d/server.env",
        "units/python-base/image/Containerfile",
        "units/tooling/src/homelab/tooling/build_check.py",
    ):
        assert removed not in inputs, removed
    assert all(not path.startswith("units/dotfiles/") for path in inputs)
