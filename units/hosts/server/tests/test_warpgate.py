"""Warpgate component, bootstrap, secret and host-assignment contracts."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from homelab.materia.source import (
    EXPECTED_HOSTS,
    load_toml,
    parse_unit_file,
    unit_environment,
)
from homelab.materia.vault import parse_vault_metadata
from homelab.tooling._catalog import APP_IMAGES, app_image_ref

MATERIA = "units/materia/state/components"
WARPGATE = f"{MATERIA}/warpgate"
WARPGATE_IMAGE = (
    "ghcr.io/warp-tech/warpgate@sha256:"
    "0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b"
)
WARPGATE_SECRETS = [
    "warpgate-encryption-key",
    "warpgate-admin-password",
    "warpgate-admin-token",
]


def _text(repo_root: Path, relative: str) -> str:
    if relative == "units/hosts/server/image/Containerfile":
        from homelab.tooling.modules import render_host_text

        return render_host_text(repo_root, "server")
    return (repo_root / relative).read_text(encoding="utf-8")


def _tokens(value: str) -> set[str]:
    return set(re.split(r"\s+", value.strip()))


def _manifest(repo_root: Path) -> dict[str, object]:
    return load_toml(repo_root / WARPGATE / "MANIFEST.toml")


def _service_rows(manifest: dict[str, object]) -> dict[str, dict[str, object]]:
    rows: dict[str, dict[str, object]] = {}
    services = manifest.get("Services")
    assert isinstance(services, list)
    for entry in services:
        assert isinstance(entry, dict)
        rows[str(entry["Service"])] = entry
    return rows


def _simple_yaml_mapping(text: str) -> dict[str, object]:
    """Parse the flat two-level scalar mapping used by warpgate.yaml."""
    root: dict[str, object] = {}
    current: dict[str, object] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        key, separator, value = stripped.partition(":")
        assert separator == ":", stripped
        key = key.strip()
        value = value.strip()
        if indent == 0:
            if value:
                root[key] = value
                current = None
            else:
                nested: dict[str, object] = {}
                root[key] = nested
                current = nested
        else:
            assert indent == 2 and current is not None, stripped
            current[key] = value
    return root


def _parse_yaml_documents(text: str) -> list[dict[str, Any]]:
    """Parse the small indentation-based YAML subset the GitOps files use."""
    raw_docs: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "---":
            if current:
                raw_docs.append(current)
                current = []
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        current.append((indent, stripped))
    if current:
        raw_docs.append(current)

    def scalar(value: str) -> Any:
        if value == "true":
            return True
        if value == "false":
            return False
        if re.fullmatch(r"[0-9]+", value):
            return int(value)
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            return [] if not inner else [item.strip() for item in inner.split(",")]
        return value

    def parse_map(
        lines: list[tuple[int, str]], index: int, indent: int
    ) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while index < len(lines):
            line_indent, line = lines[index]
            if line_indent < indent:
                break
            assert line_indent == indent, (line_indent, line)
            key, separator, rest = line.partition(":")
            assert separator == ":", line
            key = key.strip()
            rest = rest.strip()
            index += 1
            if rest:
                result[key] = scalar(rest)
                continue
            if index < len(lines) and lines[index][0] > indent:
                child_indent = lines[index][0]
                if lines[index][1].startswith("- "):
                    items: list[Any] = []
                    while (
                        index < len(lines)
                        and lines[index][0] == child_indent
                        and lines[index][1].startswith("- ")
                    ):
                        items.append(scalar(lines[index][1][2:].strip()))
                        index += 1
                    result[key] = items
                else:
                    child, index = parse_map(lines, index, child_indent)
                    result[key] = child
            else:
                result[key] = None
        return result, index

    documents: list[dict[str, Any]] = []
    for lines in raw_docs:
        parsed, index = parse_map(lines, 0, lines[0][0])
        assert index == len(lines)
        documents.append(parsed)
    return documents


def test_warpgate_image_is_digest_pinned_and_never_auto_updates(repo_root: Path) -> None:
    assert app_image_ref("warpgate") == WARPGATE_IMAGE
    assert f"warpgate|{WARPGATE_IMAGE}" in APP_IMAGES
    assert not any(row.startswith("warpgate|ghcr.io/warp-tech/warpgate:") for row in APP_IMAGES)

    container = parse_unit_file(repo_root / WARPGATE / "warpgate.container")
    assert container.value("Container", "Image") == WARPGATE_IMAGE
    assert not container.has_key("Container", "AutoUpdate")
    assert ":latest" not in WARPGATE_IMAGE

    policy = json.loads(_text(repo_root, "units/platform/state/containers/policy.d/server.json"))
    assert isinstance(policy, dict)
    assert policy["ghcr.io/warp-tech/warpgate"] == [{"type": "insecureAcceptAnything"}]
    assert "ghcr.io" not in policy
    assert "ghcr.io/warp-tech/warpgate" in _text(
        repo_root, "units/hosts/server/src/homelab/server/check_registry.py"
    )


def test_warpgate_container_is_hardened_and_loopback_only(repo_root: Path) -> None:
    container = parse_unit_file(repo_root / WARPGATE / "warpgate.container")
    assert container.value("Container", "ContainerName") == "warpgate"
    assert container.value("Container", "Network") == "host"
    assert container.value("Container", "User") == "1000:1000"
    assert (
        container.value("Container", "Exec")
        == "--skip-securing-files --config /etc/warpgate/warpgate.yaml run --enable-admin-token"
    )
    assert not container.has_key("Container", "PublishPort")
    assert container.values("Container", "Secret") == (
        "materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY",
        "materia-warpgate-admin-token,type=env,target=WARPGATE_ADMIN_TOKEN",
    )
    assert container.values("Container", "Volume") == (
        "/var/lib/state/warpgate:/var/lib/state/warpgate:z",
        "/var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z",
    )
    assert container.value("Container", "ReadOnly") == "true"
    assert container.value("Container", "Tmpfs") == "/tmp:rw,size=1g"
    assert container.value("Container", "NoNewPrivileges") == "true"
    assert container.value("Container", "DropCapability") == "ALL"
    assert not container.has_key("Container", "AddCapability")
    assert unit_environment(container) == {"WARPGATE_PEER_ADDRESS": "127.0.0.1:18020"}

    requires = _tokens(container.value("Unit", "Requires") or "")
    assert {"zfs-ready@state.service", "warpgate-bootstrap.service"} <= requires
    after = _tokens(container.value("Unit", "After") or "")
    assert {
        "network-online.target",
        "zfs-ready@state.service",
        "warpgate-bootstrap.service",
    } <= after
    assert container.value("Service", "Restart") == "on-failure"
    assert container.value("Install", "WantedBy") == "multi-user.target"

    raw = _text(repo_root, WARPGATE + "/warpgate.container")
    assert "EnvironmentFile=" not in raw
    assert "WARPGATE_ADMIN_PASSWORD=" not in raw
    assert "WARPGATE_ADMIN_TOKEN=" not in raw
    assert "WARPGATE_ENCRYPTION_KEY=" not in raw


def test_warpgate_config_binds_loopback_and_matches_external_host(repo_root: Path) -> None:
    config = _simple_yaml_mapping(_text(repo_root, WARPGATE + "/warpgate.yaml"))
    assert config["database_url"] == "sqlite:/var/lib/state/warpgate/db"
    assert config["external_host"] == "access.stonecat-jazz.ts.net"
    assert config["http"] == {
        "listen": "127.0.0.1:18020",
        "external_port": "443",
        "certificate": "/var/lib/state/warpgate/tls.certificate.pem",
        "key": "/var/lib/state/warpgate/tls.key.pem",
        "trust_x_forwarded_headers": "true",
    }
    assert config["ssh"] == {
        "enable": "true",
        "listen": "127.0.0.1:18021",
        "external_port": "2222",
    }
    for protocol in ("mysql", "postgres", "kubernetes", "vnc", "rdp"):
        assert config[protocol] == {"enable": "false"}
    assert set(config) == {
        "database_url",
        "external_host",
        "http",
        "ssh",
        "mysql",
        "postgres",
        "kubernetes",
        "vnc",
        "rdp",
    }
    raw = _text(repo_root, WARPGATE + "/warpgate.yaml")
    assert "recordings:" not in raw
    assert "host_key_verification:" not in raw
    assert "0.0.0.0" not in raw
    assert "[::]" not in raw


def test_warpgate_bootstrap_is_marker_gated_and_retries_safely(repo_root: Path) -> None:
    unit = parse_unit_file(repo_root / WARPGATE / "warpgate-bootstrap.service")
    assert unit.value("Unit", "ConditionPathExists") == (
        "!/var/lib/state/warpgate/.bootstrap-complete"
    )
    assert "db.sqlite3" not in (unit.value("Unit", "ConditionPathExists") or "")
    requires = _tokens(unit.value("Unit", "Requires") or "")
    assert "zfs-ready@state.service" in requires
    after = _tokens(unit.value("Unit", "After") or "")
    assert "zfs-ready@state.service" in after
    assert unit.value("Service", "Type") == "oneshot"
    assert unit.value("Service", "RemainAfterExit") == "yes"
    assert unit.value("Service", "User") == "root"

    pre = unit.value("Service", "ExecStartPre") or ""
    assert "rm -f" in pre
    assert "/var/lib/state/warpgate/bootstrap.yaml" in pre

    start = unit.value("Service", "ExecStart") or ""
    for needle in (
        "/usr/bin/podman run --rm --pull=always --network none --read-only",
        "--user 1000:1000",
        "--cap-drop=all",
        "--security-opt no-new-privileges",
        "--tmpfs /tmp:rw,size=1g",
        "--env WARPGATE_PEER_ADDRESS=127.0.0.1:8888",
        "--volume /var/lib/state/warpgate:/var/lib/state/warpgate:z",
        "--secret materia-warpgate-admin-password,type=env,target=WARPGATE_ADMIN_PASSWORD",
        "--secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY",
        WARPGATE_IMAGE,
        "--skip-securing-files --config /var/lib/state/warpgate/bootstrap.yaml unattended-setup",
        "--data-path /var/lib/state/warpgate",
        "--http-port 8888",
        "--ssh-port 2222",
        "--listen-address 0.0.0.0",
        "--record-sessions",
        "--host-key-verification auto-reject",
        "--external-host access.stonecat-jazz.ts.net",
    ):
        assert needle in start, needle
    for forbidden in (
        "--admin-password",
        "WARPGATE_ADMIN_PASSWORD=",
        "WARPGATE_ENCRYPTION_KEY=",
        "materia-warpgate-admin-token",
        "--pull=never",
        "--host-key-verification prompt",
        "--host-key-verification ignore",
        "--host-key-verification auto_accept",
    ):
        assert forbidden not in start, forbidden

    post = unit.value("Service", "ExecStartPost") or ""
    for needle in (
        "/var/lib/state/warpgate/db/db.sqlite3",
        "/var/lib/state/warpgate/tls.certificate.pem",
        "/var/lib/state/warpgate/tls.key.pem",
        "test -s",
        'stat -c "%%u"',
        "= 1000",
        "install -o 1000 -g 1000 -m 0600 /dev/null",
        ".bootstrap-complete.tmp",
        "mv -f",
        "/var/lib/state/warpgate/.bootstrap-complete",
        "rm -f /var/lib/state/warpgate/bootstrap.yaml",
    ):
        assert needle in post, needle

    raw = _text(repo_root, WARPGATE + "/warpgate-bootstrap.service")
    for comment_contract in (
        "partial run",
        "preserves its",
        "install_tls",
        "--pull=always",
    ):
        assert comment_contract in raw, comment_contract


def test_warpgate_manifest_host_assignment_and_docs(repo_root: Path) -> None:
    manifest = _manifest(repo_root)
    assert manifest.get("Secrets") == WARPGATE_SECRETS
    assert manifest.get("Scripts") == ["warpgate-access.sh"]
    rows = _service_rows(manifest)
    assert rows == {
        "warpgate.service": {
            "Service": "warpgate.service",
            "RestartedBy": ["warpgate.container", "warpgate.yaml"],
        },
        "warpgate-bootstrap.service": {
            "Service": "warpgate-bootstrap.service",
            "Type": "unit",
            "Oneshot": True,
            "RestartedBy": ["warpgate-bootstrap.service"],
        },
        "warpgate-gitops.service": {
            "Service": "warpgate-gitops.service",
            "Type": "unit",
            "RestartedBy": [
                "warpgate-gitops.service",
                "warpgate.yaml",
                "gitops/roles.yaml",
                "gitops/targets.yaml",
            ],
        },
        "warpgate-agent-key.service": {
            "Service": "warpgate-agent-key.service",
            "Type": "unit",
            "Oneshot": True,
            "RestartedBy": ["warpgate-agent-key.service"],
        },
        "warpgate-backup-ssd.service": {
            "Service": "warpgate-backup-ssd.service",
            "Type": "unit",
            "State": "lazy",
            "Disabled": True,
            "Oneshot": True,
            "RestartedBy": ["warpgate-backup-ssd.service", "profiles.toml"],
        },
        "warpgate-backup@warpgate-backup-ssd.timer": {
            "Service": "warpgate-backup@warpgate-backup-ssd.timer",
            "Type": "unit",
            "RestartedBy": ["warpgate-backup@.timer"],
        },
        "warpgate-backup-hdd.service": {
            "Service": "warpgate-backup-hdd.service",
            "Type": "unit",
            "State": "lazy",
            "Disabled": True,
            "Oneshot": True,
            "RestartedBy": ["warpgate-backup-hdd.service", "profiles.toml"],
        },
        "warpgate-backup@warpgate-backup-hdd.timer": {
            "Service": "warpgate-backup@warpgate-backup-hdd.timer",
            "Type": "unit",
            "RestartedBy": ["warpgate-backup@.timer"],
        },
        "warpgate-backup-r2.service": {
            "Service": "warpgate-backup-r2.service",
            "Type": "unit",
            "State": "lazy",
            "Disabled": True,
            "Oneshot": True,
            "RestartedBy": ["warpgate-backup-r2.service", "profiles.toml"],
        },
        "warpgate-backup@warpgate-backup-r2.timer": {
            "Service": "warpgate-backup@warpgate-backup-r2.timer",
            "Type": "unit",
            "RestartedBy": ["warpgate-backup@.timer"],
        },
    }
    for name, row in rows.items():
        if name.endswith((".service", ".timer")) and name != "warpgate.service":
            assert row["Type"] == "unit", name

    root_manifest = load_toml(repo_root / "units/materia/state/MANIFEST.toml")
    assert "warpgate" in root_manifest["Hosts"]["smortress"]["Components"]
    assert "warpgate" in EXPECTED_HOSTS["smortress"]
    assert "warpgate" in _text(repo_root, "units/materia/README.md")


def test_warpgate_gitops_roles_and_targets_are_public_key_only(repo_root: Path) -> None:
    roles = _parse_yaml_documents(_text(repo_root, WARPGATE + "/gitops/roles.yaml"))
    targets = _parse_yaml_documents(_text(repo_root, WARPGATE + "/gitops/targets.yaml"))
    role_names: set[str] = set()
    for doc in roles:
        assert doc["apiVersion"] == "warpgate/v1"
        assert doc["kind"] == "Role"
        metadata = doc["metadata"]
        spec = doc["spec"]
        assert isinstance(metadata, dict) and isinstance(spec, dict)
        name = metadata["name"]
        assert isinstance(name, str) and name not in role_names
        assert spec["description"]
        assert spec["is_default"] is False
        role_names.add(name)
    assert role_names == {"smortress-root", "smoresnet-root", "smorespro-root"}

    target_names: set[str] = set()
    used_roles: list[str] = []
    for doc in targets:
        assert doc["apiVersion"] == "warpgate/v1"
        assert doc["kind"] == "Target"
        metadata = doc["metadata"]
        spec = doc["spec"]
        assert isinstance(metadata, dict) and isinstance(spec, dict)
        name = metadata["name"]
        assert isinstance(name, str) and name not in target_names
        target_names.add(name)
        assigned = spec["roles"]
        assert isinstance(assigned, list) and len(assigned) == 1
        assert assigned[0] in role_names
        used_roles.append(assigned[0])
        ssh = spec["options"]["ssh"]
        assert isinstance(ssh, dict)
        assert ssh["host"] and ssh["port"] == 22 and ssh["username"] == "root"
        assert ssh["auth"] == {"kind": "publickey"}
        assert "key_id" not in ssh["auth"]
        serialized = json.dumps(doc).lower()
        for forbidden in ("password", "ignore", "auto_accept", "prompt"):
            assert forbidden not in serialized, forbidden
    assert target_names == {"smortress", "smoresnet", "smorespro"}
    assert len(used_roles) == len(set(used_roles))
    assert set(used_roles) == role_names
    by_name = {doc["metadata"]["name"]: doc for doc in targets}
    assert by_name["smortress"]["spec"]["options"]["ssh"] == {
        "host": "127.0.0.1",
        "port": 22,
        "username": "root",
        "auth": {"kind": "publickey"},
    }
    assert by_name["smoresnet"]["spec"]["options"]["ssh"] == {
        "host": "smoresnet.stonecat-jazz.ts.net",
        "port": 22,
        "username": "root",
        "auth": {"kind": "publickey"},
    }
    assert by_name["smorespro"]["spec"]["options"]["ssh"] == {
        "host": "smorespro.stonecat-jazz.ts.net",
        "port": 22,
        "username": "root",
        "auth": {"kind": "publickey"},
    }
    for doc in (*roles, *targets):
        assert doc["kind"] in {"Role", "Target"}
        assert "assignment" not in json.dumps(doc).lower()
    assert sorted(path.name for path in (repo_root / WARPGATE / "gitops").iterdir()) == [
        "roles.yaml",
        "targets.yaml",
    ]

    client_key = _text(repo_root, "units/platform/state/ssh/authorized-keys.d/warpgate")
    key_lines = client_key.splitlines()
    assert len(key_lines) == 1
    assert re.fullmatch(r"^ssh-ed25519 [A-Za-z0-9+/]+={0,2}(\s.*)?$", key_lines[0])
    assert "PRIVATE KEY" not in client_key
    assert "sk-" not in client_key
    assert (
        key_lines[0]
        != _text(repo_root, "units/platform/state/ssh/authorized-keys.d/smores").strip()
    )


def test_warpgate_gitops_service_applies_with_bounded_readiness_and_retries(
    repo_root: Path,
) -> None:
    unit = parse_unit_file(repo_root / WARPGATE / "warpgate-gitops.service")
    requires = _tokens(unit.value("Unit", "Requires") or "")
    assert {"zfs-ready@state.service", "warpgate-bootstrap.service", "warpgate.service"} <= requires
    after = _tokens(unit.value("Unit", "After") or "")
    assert {
        "zfs-ready@state.service",
        "warpgate-bootstrap.service",
        "warpgate.service",
    } <= after
    assert unit.value("Unit", "OnFailure") == "deploy-page@%n.service"
    assert unit.value("Unit", "StartLimitIntervalSec") == "120"
    assert unit.value("Unit", "StartLimitBurst") == "3"
    assert unit.value("Service", "Type") == "oneshot"
    assert unit.value("Service", "RemainAfterExit") == "yes"
    assert unit.value("Service", "User") == "root"
    assert unit.value("Service", "TimeoutStartSec") == "180"
    assert unit.value("Install", "WantedBy") == "multi-user.target"

    pre = unit.value("Service", "ExecStartPre") or ""
    for needle in (
        "/usr/bin/podman run --rm --pull=always --network host",
        WARPGATE_IMAGE,
        "--skip-securing-files --config /etc/warpgate/warpgate.yaml healthcheck",
        "seq 1 30",
        "sleep 2",
    ):
        assert needle in pre, needle

    start = unit.value("Service", "ExecStart") or ""
    for needle in (
        "/usr/bin/podman run --rm --pull=always --network host",
        "--user 1000:1000",
        WARPGATE_IMAGE,
        "--volume /var/lib/state/warpgate:/var/lib/state/warpgate:z",
        "--volume /var/lib/materia/components/warpgate/warpgate.yaml:/etc/warpgate/warpgate.yaml:ro,z",
        "--volume /var/lib/materia/components/warpgate/gitops:/etc/warpgate/gitops:ro,z",
        "--secret materia-warpgate-encryption-key,type=env,target=WARPGATE_ENCRYPTION_KEY",
        "--skip-securing-files --config /etc/warpgate/warpgate.yaml config apply --yes /etc/warpgate/gitops",
        "seq 1 3",
        "sleep 5",
    ):
        assert needle in start, needle
    assert start.index("--skip-securing-files") < start.index(
        "config apply --yes /etc/warpgate/gitops"
    )
    assert "/var/lib/state/warpgate:/var/lib/state/warpgate:ro" not in start
    for forbidden in ("--privileged", "--pull=never", "password", "admin-token"):
        assert forbidden not in (pre + start).lower()


def test_warpgate_smortress_target_runbook_contract(repo_root: Path) -> None:
    runbook = " ".join(_text(repo_root, "units/hosts/server/runbook.md").split())
    for needle in (
        "client-ed25519",
        "client-rsa",
        "client-mldsa44-ed25519",
        "clear `is_default` on or delete `client-rsa` and `client-mldsa44-ed25519`",
        "single OpenSSH Ed25519 public-key line",
        "private half stays only in Warpgate's encrypted database",
        "fresh bootstrap regenerates host and client keys",
        "units/platform/state/ssh/authorized-keys.d/warpgate",
        "/etc/ssh/authorized_keys.d/root",
        "/etc/ssh/authorized_keys.d/smores",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u",
        "PermitRootLogin prohibit-password",
        "AllowUsers smores root",
        "Permission denied",
        "smores-key-as-root",
        "known-host 127.0.0.1 22 ssh-ed25519",
        "AutoReject",
        "unknown target host key is refused",
        "warpgate-gitops.service",
        'Type = "unit"',
        "30 attempts at 2-second intervals",
        "3 attempts 5 seconds apart",
        "config apply",
        "PUT",
        "sweep window",
        "root persistence is not undone",
        "direct unbrokered SSH attempt",
        "audit",
        "recordings",
    ):
        assert needle in runbook, needle


def test_warpgate_edge_target_runbook_contract(repo_root: Path) -> None:
    runbook = " ".join(_text(repo_root, "units/hosts/server/runbook.md").split())
    for needle in (
        "smoresnet-root",
        "smoresnet.stonecat-jazz.ts.net",
        "known-host",
        "smoresnet.stonecat-jazz.ts.net 22 ssh-ed25519",
        "tag:smortress",
        "tag:vps:22",
        "shared host-tag direct reach",
        "direct authentication proof below fails",
        "PermitRootLogin prohibit-password",
        "PasswordAuthentication no",
        "public TLS with tailnet-only sshd",
        "2m",
        "sweep window",
        "audit",
        "recordings",
        "target-side root persistence is not undone",
        "no target key",
    ):
        assert needle in runbook, needle

    edge = " ".join(_text(repo_root, "units/hosts/edge/runbook.md").split())
    for needle in (
        "units/platform/state/ssh/authorized-keys.d/smores",
        "units/platform/state/ssh/authorized-keys.d/warpgate",
        "ssh_authorized_keys_local",
        "edge.json",
        "no secret or private key",
        "/root/.ssh/authorized_keys",
        "/root/.ssh/authorized_keys.d/ignition",
        "preserving the existing operator key",
        "verify a new root session",
        "Rotating keys, both operator and Warpgate",
        "Host-tag direct reach residual",
        "tag:smortress -> tag:vps:22",
        "no target key",
        "PermitRootLogin prohibit-password",
        "PasswordAuthentication no",
        "PermitEmptyPasswords no",
    ):
        assert needle in edge, needle


def test_warpgate_laptop_target_runbook_contract(repo_root: Path) -> None:
    runbook = " ".join(_text(repo_root, "units/hosts/server/runbook.md").split())
    for needle in (
        "smorespro-root",
        "smorespro.stonecat-jazz.ts.net",
        "smorespro.stonecat-jazz.ts.net 22 ssh-ed25519",
        "openssh-server",
        "sshd.service",
        "05-tailnet-ssh.conf",
        "PermitRootLogin prohibit-password",
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitEmptyPasswords no",
        "AllowUsers root",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate",
        "units/platform/state/ssh/authorized-keys.d/warpgate",
        "/etc/ssh/authorized_keys.d/warpgate",
        "sshd -T -C",
        "listenaddress [::]:22",
        "listenaddress 0.0.0.0:22",
        "ListenAddress",
        "firewall-cmd --zone=public --list-services",
        "omits ssh",
        "tailscale0",
        "tailnet.xml",
        "100.64.0.0/10",
        "firewall-cmd --zone=tailnet --list-all",
        "100.66.148.78",
        'dst = ["smorespro:22"]',
        "tag:smortress",
        "tag:vps",
        "tag:probe",
        "tag:untrusted",
        "old-IP reuse",
        "reinstall or any address change",
        "for a short window",
        "second session and reconnect",
        "sweep window",
        "revoke",
        "no authorized target",
        "BatchMode=yes",
        "root@smorespro.stonecat-jazz.ts.net true",
        "no target key",
        "AutoReject",
        "never switch verification to prompt or ignore",
        "not a tested network boundary",
        "always-on sshd",
        "pivot to Warpgate admin",
        "rotate the Warpgate admin password/TOTP/static token",
        "smortress-root/Warpgate-admin collapse",
        "phone",
        "not a root target",
    ):
        assert needle in runbook, needle

    laptop = " ".join(_text(repo_root, "units/hosts/laptop/runbook.md").split())
    for needle in (
        "Warpgate root target",
        "openssh-server",
        "sshd.service",
        "05-tailnet-ssh.conf",
        "PermitRootLogin prohibit-password",
        "PasswordAuthentication no",
        "AllowUsers root",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate",
        "units/platform/state/ssh/authorized-keys.d/warpgate",
        "/etc/ssh/authorized_keys.d/warpgate",
        "public.xml",
        "removes the base's `ssh` service",
        "tailnet.xml",
        "100.64.0.0/10",
        "firewall-cmd --zone=public --list-services",
        "firewall-cmd --zone=tailnet --list-all",
        "firewall-cmd --state",
        "ListenAddress",
        "wildcard",
        "sshd -T -C",
        "100.66.148.78",
        'dst = ["smorespro:22"]',
        "tag:smortress",
        "tailscale ip -4",
        "units/tofu/state/tailscale.tf",
        "test_tailnet_policy.py",
        "known-host",
        "smorespro.stonecat-jazz.ts.net 22 ssh-ed25519 BASE64_KEY",
        "AutoReject",
        "never switch verification to prompt or ignore",
        "gh workflow run publish.yml --ref main",
        "sudo bootc upgrade --check",
        "sudo systemctl start image-update.service",
        "rpm-ostree status",
        "sudo systemctl reboot",
        "systemctl is-active sshd.service",
        "nc -vz <laptop-lan-ip> 22",
        "second session and reconnect",
        "sweep window",
        "revoke",
        "no authorized target",
        "BatchMode=yes",
        "no target key",
        "always-on sshd",
        "pivot to Warpgate admin",
        "rotate the Warpgate admin password/TOTP/ static token",
        "old-IP reuse",
        "smortress-root/Warpgate-admin collapse",
        "phone",
        "not a root target",
    ):
        assert needle in laptop, needle


def test_warpgate_access_service_owner_admin_and_agent_broker(repo_root: Path) -> None:
    tofu = _text(repo_root, "units/tofu/state/tailscale.tf")
    assert 'name  = "svc:access"' in tofu
    assert 'ports = ["tcp:443", "tcp:2222"]' in tofu
    assert re.search(r'"svc:access"\s+= \["tag:smortress"\]', tofu)
    assert "tailscale_service.access" in tofu
    assert tofu.count('dst = ["svc:access"]') == 2
    assert 'src = ["group:owner"]' in tofu
    assert 'ip  = ["443"]' in tofu
    assert 'src = ["tag:smortress"]' in tofu
    assert 'ip  = ["2222"]' in tofu
    assert "not a network boundary" in tofu
    assert not re.search(r"tailscale_funnel|funnel\s*=", tofu, re.IGNORECASE)

    script = _text(repo_root, "units/materia/state/components/host-jobs/tailscale-serve.sh")
    route = "serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020"
    assert script.count(route) == 1
    assert script.count("serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021") == 1
    assert "declared_services=(" in script
    declared = re.search(r"^declared_services=\((.*)\)$", script, re.MULTILINE)
    assert declared is not None
    assert "svc:access" in declared.group(1).split()
    assert script.index("svc:access") > script.index("svc:wallpapers")


def test_warpgate_agent_key_service_registers_pubkey_after_broker_boot(
    repo_root: Path,
) -> None:
    unit = parse_unit_file(repo_root / WARPGATE / "warpgate-agent-key.service")
    assert _tokens(unit.value("Unit", "Requires") or "") == {
        "zfs-ready@state.service",
        "warpgate-bootstrap.service",
        "warpgate.service",
    }
    after = _tokens(unit.value("Unit", "After") or "")
    assert {
        "zfs-ready@state.service",
        "warpgate-bootstrap.service",
        "warpgate.service",
        "warpgate-gitops.service",
    } <= after
    assert unit.value("Unit", "ConditionPathExists") == (
        "/var/home/agent/.ssh/id_ed25519_warpgate.pub"
    )
    assert unit.value("Service", "Type") == "oneshot"
    assert unit.value("Service", "RemainAfterExit") is None
    assert unit.value("Service", "User") == "root"
    assert unit.value("Service", "ExecStart") == (
        "/var/lib/materia/scripts/warpgate-access.sh sync-agent-key "
        "/var/home/agent/.ssh/id_ed25519_warpgate.pub"
    )
    assert unit.value("Install", "WantedBy") == "multi-user.target"
    raw = _text(repo_root, WARPGATE + "/warpgate-agent-key.service")
    assert "warpgate ssh public key" in raw.lower()
    assert "warpgate-gitops" in raw


def test_warpgate_access_wrapper_is_root_only_and_pipes_token_to_stdin(
    repo_root: Path,
) -> None:
    manifest = _manifest(repo_root)
    assert manifest.get("Scripts") == ["warpgate-access.sh"]
    script_path = repo_root / WARPGATE / "warpgate-access.sh"
    script = script_path.read_text(encoding="utf-8")
    assert script.startswith("#!/usr/bin/env bash\n")
    assert "set -euo pipefail" in script
    assert "if ((EUID != 0)); then" in script
    assert "must run as root" in script
    assert "materia-warpgate-admin-token" in script
    assert "secret inspect --showsecret --format '{{.SecretData}}'" in script
    assert "{{.Secret}}" not in script
    assert (
        '/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli warpgate-access "$@"'
    ) in script
    assert "|" in script
    assert "<<<" not in script
    assert "mktemp" not in script
    assert "$( " not in script
    assert "token=" not in script.lower()
    assert "WARPGATE_ADMIN_TOKEN" not in script
    assert not re.search(r"secret inspect[^\n]*\$\(", script)
    # The wrapper reads no token file and carries no token literal.
    assert "cat " not in script
    assert "openssl rand" not in script

    if os.geteuid() != 0:
        completed = subprocess.run(
            ["bash", str(script_path), "status", "agent"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode != 0
        assert "must run as root" in completed.stderr
        assert completed.stdout == ""


def test_warpgate_agent_broker_wrapper_and_runbook_contract(repo_root: Path) -> None:
    runbook = " ".join(_text(repo_root, "units/hosts/server/runbook.md").split())
    for needle in (
        "svc:access:2222",
        "not a network boundary",
        "tcp://127.0.0.1:18021",
        "--tcp=2222",
        "/var/home/agent/.ssh/id_ed25519_warpgate",
        "0700",
        "0600",
        "agent:<target>@access.stonecat-jazz.ts.net",
        "[access.stonecat-jazz.ts.net]:2222",
        "StrictHostKeyChecking",
        "warpgate-access.sh grant agent smortress-root --ttl 30m",
        "--permanent",
        "warpgate-access.sh revoke agent smortress-root",
        "warpgate-access.sh status agent",
        "known-host HOST PORT KEY_TYPE KEY_BASE64",
        "sync-agent-key",
        "warpgate-agent-key.service",
        "agent-home-seed.service",
        "ssh-config",
        "ssh smortress",
        "ssh -G smortress",
        "User agent:%n",
        "pam_rssh",
        "30 minutes",
        "admin UI",
        "One grant is a time window",
        "no per-session approval",
        "soft discipline",
        "AutoReject",
        "ssh-keyscan",
        "materia-warpgate-admin-token",
        "every admin API permission independent of any user session",
        "bootc upgrade --apply",
    ):
        assert needle in runbook, needle

    script = _text(repo_root, WARPGATE + "/warpgate-access.sh")
    assert "warpgate-access" in script
    assert "grant/revoke/status/known-host" in script
    assert "sync-agent-key" in script


def test_warpgate_vault_declarations_and_no_plaintext_secret(repo_root: Path) -> None:
    metadata = parse_vault_metadata(repo_root / "units/materia/state/secrets/vault.yml")
    assert metadata.unencrypted_paths == ()
    assert metadata.components.get("warpgate") == tuple(sorted(WARPGATE_SECRETS))
    assert len(metadata.leaf_paths) == 40

    component_files = [path for path in (repo_root / WARPGATE).rglob("*") if path.is_file()]
    assert component_files
    for path in component_files:
        text = path.read_text(encoding="utf-8")
        assert "BEGIN OPENSSH PRIVATE KEY" not in text
        assert "BEGIN AGE ENCRYPTED FILE" not in text
        assert "WARPGATE_ADMIN_PASSWORD=" not in text
        assert "WARPGATE_ADMIN_TOKEN=" not in text
        assert "WARPGATE_ENCRYPTION_KEY=" not in text
        assert "--admin-password" not in text
        assert "admin-password:" not in text
        assert "admin-token:" not in text
        assert "encryption-key:" not in text

    # The declared secret tokens are consumed inside this component only.
    runtime_roots = (
        repo_root / "units/materia/state/components",
        repo_root / "units/hosts/server/state",
    )
    for secret in WARPGATE_SECRETS:
        token = f"materia-{secret}"
        consumers = [
            path
            for root in runtime_roots
            for path in root.rglob("*")
            if path.is_file()
            and path.suffix
            in {".container", ".service", ".timer", ".yaml", ".yml", ".sh", ".py", ".conf", ".json"}
            and token in path.read_text(encoding="utf-8", errors="replace")
        ]
        assert consumers, token
        assert all(str(path).startswith(str(repo_root / WARPGATE)) for path in consumers), (
            token,
            consumers,
        )


def test_warpgate_secret_values_never_appear_in_manifest_or_config(repo_root: Path) -> None:
    for relative in (
        WARPGATE + "/MANIFEST.toml",
        WARPGATE + "/warpgate.yaml",
        WARPGATE + "/warpgate.container",
        WARPGATE + "/warpgate-bootstrap.service",
        WARPGATE + "/warpgate-gitops.service",
        WARPGATE + "/gitops/roles.yaml",
        WARPGATE + "/gitops/targets.yaml",
        WARPGATE + "/profiles.toml",
    ):
        text = _text(repo_root, relative)
        assert not re.search(r"(?i)(password|token|encryption[_-]?key)\s*[:=]\s*\S+", text), (
            relative
        )
