"""Behavior contracts for the containerized gateway and recovery runtime."""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
GATEWAY = REPO / "components/gateway/resources"
WEBSITES = REPO / "components/websites/resources"


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_caddy_quadlet_uses_upstream_image_and_component_mounts() -> None:
    container = GATEWAY / "caddy.container"
    lines = _lines(container)
    for expected in (
        "Image=docker.io/library/caddy:2",
        "AutoUpdate=registry",
        "Network=host",
        "User=1000:1000",
        "AddCapability=NET_BIND_SERVICE",
        "DropCapability=ALL",
        "Exec=caddy run --config /etc/caddy/Caddyfile --adapter caddyfile --envfile /etc/caddy/site.env",
        "ConditionPathExists=/etc/caddy/site.env",
        "Volume=/var/lib/materia/components/gateway/Caddyfile:/etc/caddy/Caddyfile:ro,z",
        "Volume=/var/lib/materia/components/websites:/var/lib/materia/components/websites:ro,z",
        "Volume=/etc/caddy/site.env:/etc/caddy/site.env:ro,z",
        "Volume=/var/lib/caddy:/var/lib/caddy:rw,z",
        "ReadOnly=true",
        "Restart=on-failure",
    ):
        assert expected in lines, expected
    assert not any(line.startswith("PublishPort=") for line in lines)
    policy = json.loads(
        (REPO / "units/platform/state/containers/policy.json").read_text(encoding="utf-8")
    )
    assert policy == {"default": [{"type": "insecureAcceptAnything"}]}
    caddyfile = (GATEWAY / "Caddyfile").read_text(encoding="utf-8")
    apex = caddyfile.split("\nsammohr.dev {", 1)[1].split("\n}\n", 1)[0]
    assert "root * /var/lib/materia/components/websites" in apex
    assert "rewrite * /sammohr.dev/index.html" in apex
    assert "@collage path /collage.jpg /collage-small.jpg" in apex
    assert "rewrite * /sammohr.dev{uri}" in apex
    assert "/var/lib/materia/components/gateway/site" not in apex


def test_caddy_apply_validates_in_container_then_restarts_caddy_service() -> None:
    script = (WEBSITES / "caddy-apply.sh").read_text(encoding="utf-8")
    for expected in (
        '"$podman" run --rm --network=none',
        "--security-opt label=disable",
        '--volume "$config:$config:ro"',
        '--volume "$env_file:$env_file:ro"',
        "--entrypoint /usr/bin/caddy",
        '"$caddy_image" validate --config "$config" --adapter caddyfile --envfile "$env_file"',
        '"$systemctl_bin" restart caddy.service',
    ):
        assert expected in script, expected
    assert "restart caddy.service" in script
    assert "reload" not in script.split("systemctl_bin", 1)[1].splitlines()[0]
    assert "caddy validate --config" not in script


def test_recovery_quadlet_runs_the_signed_image_without_the_server() -> None:
    container = GATEWAY / "recovery.container"
    lines = _lines(container)
    for expected in (
        "Image=ghcr.io/smores56/homelab/recovery:latest",
        "AutoUpdate=registry",
        "Network=host",
        "User=1000:1000",
        "AddDevice=/dev/fuse",
        "AddCapability=SYS_ADMIN",
        "DropCapability=ALL",
        "Volume=/var/cache/recovery:/var/cache/recovery:rw,z",
        "Volume=/var/lib/copyparty:/var/lib/copyparty:rw,z",
        "Volume=/var/lib/materia/components/gateway/recovery.secret.json:/etc/homelab/recovery.secret:ro,z",
        "Tmpfs=/run/recovery:rw,nosuid,nodev,size=256m,mode=1777",
        "ReadOnly=true",
        "SecurityLabelDisable=true",
        "StartLimitIntervalSec=0",
        "Restart=always",
        "LimitCore=0",
    ):
        assert expected in lines, expected
    # The cached image is reused when the upstream is down, and a fresh edge
    # can still pull the published tag on its first start.
    assert not any(line.startswith(("Pull=never", "Pull=always")) for line in lines)
    assert not any(line.startswith("PublishPort=") for line in lines)
    assert "smortress" not in container.read_text(encoding="utf-8").lower()


def test_recovery_image_bundles_every_process_and_has_no_blob() -> None:
    image = (REPO / "units/recovery/image/Containerfile").read_text(encoding="utf-8")
    for expected in (
        "curl bzip2 fuse3",
        "ln -sf /usr/bin/fusermount3 /usr/bin/fusermount",
        "/usr/bin/restic version",
        "uv sync --frozen --package homelab-recovery --no-dev --no-editable",
        "import copyparty, cryptography, homelab.recovery.server",
        "COPY units/recovery/image/entrypoint.py /usr/local/bin/recovery-entrypoint",
        'ENTRYPOINT ["/usr/local/bin/recovery-entrypoint"]',
        "test ! -e /etc/homelab/recovery.secret",
        "test ! -e /usr/share/homelab/recovery.secret",
    ):
        assert expected in image, expected
    assert "recovery.secret.json" not in image
    pins = dict(
        line.split("=", 1)
        for line in (REPO / "units/platform/state/pins.env")
        .read_text(encoding="utf-8")
        .splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert f"ARG RESTIC_VERSION={pins['RESTIC_VERSION']}" in image
    assert f"ARG RESTIC_SHA256={pins['RESTIC_SHA256']}" in image
    entrypoint = (REPO / "units/recovery/image/entrypoint.py").read_text(encoding="utf-8")
    for expected in (
        '"/app/venv/bin/python"',
        '"homelab.recovery.server"',
        '"/app/venv/bin/copyparty"',
        '"/run/recovery/view::r"',
        '"/var/lib/copyparty/hist"',
        '"127.0.0.1"',
        "os.umask(0o077)",
    ):
        assert expected in entrypoint, expected


def test_recovery_blob_is_a_read_only_component_content_resource() -> None:
    blob = GATEWAY / "recovery.secret.json"
    document = json.loads(blob.read_text(encoding="utf-8"))
    assert set(document) == {"version", "kdf", "cipher", "ciphertext"}
    assert document["version"] == 1
    assert document["kdf"]["name"] == "scrypt"
    assert document["cipher"]["name"] == "aes-256-gcm"
    assert len(document["ciphertext"]) > 64
    manifest = (GATEWAY.parent / "component.toml").read_text(encoding="utf-8")
    assert 'RestartedBy = ["recovery.container", "recovery.secret.json"]' in manifest
    assert "Secrets" not in manifest
    assert not (REPO / "units/hosts/edge/state/rootfs/usr/share/homelab/recovery.secret").exists()


def test_recovery_route_is_local_even_with_smortress_off() -> None:
    caddyfile = (GATEWAY / "Caddyfile").read_text(encoding="utf-8")
    start = caddyfile.index("recovery.sammohr.dev {")
    depth = 0
    end = start
    for index, char in enumerate(caddyfile[start:], start):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    block = caddyfile[start:end]
    assert "forward_auth 127.0.0.1:9898" in block
    assert "reverse_proxy 127.0.0.1:3923" in block
    assert "reverse_proxy 127.0.0.1:9898" in block
    assert "{ $RECOVERY_UPSTREAM" not in block
    assert "https://" not in block
