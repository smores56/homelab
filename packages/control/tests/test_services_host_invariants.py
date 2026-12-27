"""Static delivery invariants for the migrated server and Tang service scripts."""

from __future__ import annotations

from pathlib import Path

from homelab.control.cli import load_commands

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def test_tooling_exposes_the_kept_commands_and_dropped_modules_are_gone() -> None:
    commands = load_commands()
    expected = {
        "access-lockdown",
        "aggregate-check",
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
        "state",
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
    tooling = REPO / "packages/control/src"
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
        assert not list(tooling.rglob(module)), module


def test_server_and_edge_images_install_only_boot_shims() -> None:
    for host in ("server", "edge", "laptop"):
        containerfile = text(f"hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
            in containerfile
        )
        assert containerfile.count("homelab.control.cli") == 1
        assert "homelab.control.cli build-check" in containerfile
        assert "secrets-seed" not in containerfile
        assert "secrets-index" not in containerfile
        assert "secrets/vault.yml" not in containerfile
        assert "/usr/libexec/homelab/venv/bin/python" in containerfile
        assert "secrets.index.json" not in containerfile
    server = text("hosts/server/image/Containerfile")
    assert "exec /usr/libexec/homelab/venv/bin/python -m homelab.boot.cli" in server
    assert (
        "for command in access-lockdown sops-decrypt "
        "selinux-policy-converge user-password data-health; do" in server
    )
    assert "COPY hosts/shared/scripts/deploy-page /usr/libexec/deploy-page" in server
    for removed in (
        "images/agent-runtime/image/Containerfile",
        "images/assistant/image/Containerfile",
        "images/browser/image/Containerfile",
        "images/python-base/Containerfile",
    ):
        assert not (REPO / removed).exists(), removed


def test_systemd_units_keep_the_usr_libexec_contract() -> None:
    assert "ExecStart=/usr/libexec/selinux-policy-converge module" in text(
        "hosts/server/boot/systemd/selinux-nvidia-map.service"
    )
    assert not (REPO / "hosts/server/boot/systemd/selinux-caddy-proxy.service").exists()
    sops = text("hosts/server/boot/systemd/sops-decrypt.service")
    assert "ExecStartPre=" not in sops
    assert "secrets-seed" not in sops
    assert "ExecStart=/usr/libexec/sops-decrypt" in sops
    assert "ExecStart=/usr/libexec/user-password" in text(
        "hosts/server/boot/systemd/user-password.service"
    )


def test_collectors_component_services_and_images_contract() -> None:
    manifest = text("components/collectors/component.toml")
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
    assert not (REPO / "components/collectors/resources/beets-import.timer").exists()
    mbsync = text("components/collectors/resources/mbsync.service")
    vdirsyncer = text("components/collectors/resources/vdirsyncer.service")
    finance = text("components/collectors/resources/finance.service")
    ffsclient = text("components/collectors/resources/ffsclient-history.service")
    beets = text("components/collectors/resources/beets-import.service")
    assert "docker.io/theohbrothers/docker-isync:1.5.1" in mbsync
    assert "docker.io/bleala/vdirsyncer:2.7.1" in vdirsyncer
    assert "docker.io/dastapov/hledger:2.0" in finance
    assert "ghcr.io/smores56/homelab/ffsclient:latest" in ffsclient
    assert "docker.io/linuxserver/beets:2.15.0" in beets
    assert "ConditionPathExists=/var/lib/state/collectors/ffs/session.secret" in ffsclient
    for path in (
        "components/agent/resources/agent-collect-sync.service",
        "components/agent/resources/agent-collect-calendar.service",
        "components/agent/resources/agent-collect-finance.service",
        "components/agent/resources/agent-mail-stream.service",
        "components/agent/resources/source-watch.container",
        "images/data-plane",
        "images/agent-jmap",
        "images/agent-egress",
    ):
        assert not (REPO / path).exists(), path


def test_syncthing_system_containers_and_declarative_config_contract() -> None:
    server = text("components/syncthing/resources/syncthing.container")
    assert "Image=docker.io/syncthing/syncthing:latest" in server
    assert "Network=host" in server
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in server
    assert (
        "Requires=zfs-ready@raw-files.service zfs-ready@state.service syncthing-config.service"
        in server
    )
    assert "ExecStart=/var/lib/materia/scripts/syncthing-config.sh" in text(
        "components/syncthing/resources/syncthing-config.service"
    )
    assert "syncthing-config.sh" in text("components/syncthing/component.toml")
    assert (REPO / "components/syncthing/resources/config.xml.gotmpl").is_file()
    assert not (REPO / "components/syncthing/resources/Caddyfile").exists()
    assert not (REPO / "components/syncthing/resources/syncthing-hostcheck.container").exists()
    assert not (REPO / "components/syncthing/resources/syncthing-gui-proxy.container").exists()

    laptop = text("components/syncthing-laptop/resources/syncthing-laptop.container")
    assert "Image=docker.io/syncthing/syncthing:latest" in laptop
    assert "Network=host" in laptop
    assert "Environment=STGUIADDRESS=127.0.0.1:8384" in laptop
    assert "Requires=syncthing-laptop-config.service" in laptop
    assert "ExecStart=/var/lib/materia/scripts/syncthing-laptop-config.sh" in text(
        "components/syncthing-laptop/resources/syncthing-laptop-config.service"
    )
    assert (REPO / "components/syncthing-laptop/resources/config.xml.gotmpl").is_file()


def test_tang_bootc_image_and_publish_pipeline_are_gone() -> None:
    assert not (REPO / "hosts/tang/image").exists()
    for name in ("publish.yml", "publish-bootc.yml", "publish-image.yml", "publish-sysext.yml"):
        workflow = REPO / ".github/workflows" / name
        assert "tang" not in workflow.read_text(encoding="utf-8").lower(), name
    assert not (REPO / "hosts/shared/containers/cosign.pub").exists()
    assert not (REPO / "hosts/shared/containers/policy.d").exists()
    assert not (REPO / "hosts/shared/containers/registries.d").exists()
    assert not (REPO / "hosts/shared/containers/render-policy.sh").exists()


def test_inline_python_runtime_and_consumers_stay_under_usr() -> None:
    images = sorted(
        {
            *(REPO / "hosts").glob("*/image/Containerfile"),
            *(REPO / "images").glob("*/Containerfile"),
        }
    )
    assert images
    for containerfile in images:
        content = containerfile.read_text(encoding="utf-8")
        assert "/opt/homelab-python" not in content, containerfile
        assert "python-base" not in content, containerfile
        assert "PYTHON_BASE_IMAGE" not in content, containerfile
    assert not (REPO / "images/python-base").exists()
    for host in ("server", "edge", "laptop"):
        containerfile = text(f"hosts/{host}/image/Containerfile")
        assert (
            "COPY --from=python-runtime /usr/libexec/homelab/python "
            "/usr/libexec/homelab/python" in containerfile
        ), host
        assert "site-packages/homelab/boot" in containerfile, host
        assert "find /usr/libexec/homelab/venv -name 'check*.py'" in containerfile, host
        assert "site-packages/homelab/control" in containerfile, host
        assert "FROM ${UV_IMAGE} AS uv" in containerfile
        assert "FROM ${DEBIAN_IMAGE} AS python-runtime" in containerfile
    recovery = text("images/recovery/Containerfile")
    assert "FROM ${UV_IMAGE} AS uv" in recovery
    assert "FROM ${DEBIAN_IMAGE} AS python-runtime" in recovery
    assert "FROM python-runtime AS image" in recovery
    assert not (REPO / "hosts/tang/image").exists()


def test_server_boot_inputs_use_committed_static_inputs_only() -> None:
    from homelab.control.inventory._publish import boot_input_files

    inputs = boot_input_files(REPO, "server")
    assert "secrets/vault.yml" not in inputs
    assert not any(path.startswith("secrets/") for path in inputs)
    assert "secrets/index.json" not in inputs
    assert "hosts/server/image/Containerfile" in inputs
    assert "hosts/shared/containers/policy.json" in inputs
    assert "hosts/shared/systemd/boot-counter.service" in inputs
    assert "hosts/server/boot/rootfs/usr/share/homelab/secrets.manifest" in inputs
    for removed in (
        "hosts/server/image/modules.txt",
        "hosts/shared/modules/boot-secrets/module.toml",
        "hosts/shared/hosts.d/server.env",
        "images/python-base/Containerfile",
        "packages/control/src/homelab/control/verify/build_check.py",
    ):
        assert removed not in inputs, removed
    assert all(not path.startswith("dotfiles/") for path in inputs)
