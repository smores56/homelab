"""Unit metadata, image, secret-free surface and README probe contract."""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "agents" / "agent-jmap"


def test_unit_metadata_and_stdlib_only_workspace_member() -> None:
    unit = tomllib.loads((UNIT / "unit.toml").read_text(encoding="utf-8"))
    assert unit == {"kind": "app", "scope": "machine"}
    project = tomllib.loads((UNIT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "homelab-agent-jmap"
    assert project["project"]["dependencies"] == []
    assert project["tool"]["uv"]["build-backend"]["module-name"] == "homelab.agent_jmap"
    assert project["tool"]["uv"]["build-backend"]["namespace"] is True
    assert "homelab-core" in project["dependency-groups"]["dev"]
    assert project["tool"]["uv"]["sources"]["homelab-core"] == {"workspace": True}


def test_image_has_no_secret_mount_state_or_root_runtime() -> None:
    containerfile = (UNIT / "image" / "Containerfile").read_text(encoding="utf-8")
    assert "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest" in containerfile
    assert "FROM ${PYTHON_BASE_IMAGE} AS wheels" in containerfile
    assert "uv build --wheel --out-dir /wheels units/agents/agent-jmap" in containerfile
    assert 'LABEL org.opencontainers.image.title="homelab agent-jmap"' in containerfile
    assert (
        'org.opencontainers.image.description="Secret-free-at-rest Fastmail JMAP REST adapter"'
        in containerfile
    )
    assert "USER 1000:1000" in containerfile
    assert 'ENTRYPOINT ["/app/venv/bin/python", "-m", "homelab.agent_jmap"]' in containerfile
    for forbidden in (
        "Secret=",
        "/run/secrets",
        "/var/lib",
        "STATE",
        "0.0.0.0",
        "PublishPort",
        "chmod",
        "apk ",
        "dnf",
        "curl",
    ):
        assert forbidden not in containerfile


def test_container_quadlet_is_owned_by_the_agent_component() -> None:
    quadlet = REPO / "units" / "materia" / "state" / "components" / "agent" / "agent-jmap.container"
    assert quadlet.is_file()
    assert "Image=ghcr.io/smores56/homelab/agent-jmap:latest" in quadlet.read_text(encoding="utf-8")


def test_source_declares_expected_guards_fixed_origin_and_no_state() -> None:
    package = UNIT / "src" / "homelab" / "agent_jmap"
    jmap = (package / "jmap.py").read_text(encoding="utf-8")
    folders = (package / "folders.py").read_text(encoding="utf-8")
    server = (package / "server.py").read_text(encoding="utf-8")
    combined = "\n".join((jmap, folders, server))

    assert 'SESSION_ORIGIN = "https://api.fastmail.com"' in jmap
    assert 'SESSION_HOST = "api.fastmail.com"' in jmap
    assert "ACCOUNT" not in jmap
    assert "_basic" not in jmap
    assert "Basic" not in jmap
    assert "base64" not in jmap
    assert '"Authorization": _bearer(token)' in jmap
    assert "Bearer " in jmap
    assert "300 <= status <= 399" in jmap
    assert (
        'REGIONAL_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\\.api\\.fastmail\\.com$")'
        in jmap
    )
    assert "upload_url" not in jmap
    assert "download_url" not in jmap
    assert "uploadUrl" not in jmap
    assert "downloadUrl" not in jmap
    assert "fastmailusercontent.com" not in combined
    assert '"onDestroyRemoveEmails": False' in folders
    assert "SYSTEM_ROLES" not in folders
    assert "if isinstance(role, str) and role:" in folders
    assert 'TOKEN_HEADER = "x-fastmail-api-token"' in server
    assert 'LISTEN_HOST = "10.89.77.3"' in server
    assert "LISTEN_PORT = 18013" in server
    assert "Fastmail" in combined

    for forbidden in (
        "os.environ",
        "getenv(",
        "/run/secrets",
        "/var/lib",
        "STATE_DIR",
        "audit",
        "open(",
        "Path(",
    ):
        assert forbidden not in combined, forbidden
    assert '"onDestroyRemoveEmails": True' not in combined
    assert 'onDestroyRemoveEmails": true' not in combined
    for legacy in ("imaplib", "CalDAV"):
        assert legacy not in combined


def test_readme_records_live_read_only_session_probe() -> None:
    readme = (UNIT / "README.md").read_text(encoding="utf-8")
    assert "Authenticated read-only session probe before cutover" in readme
    assert "FASTMAIL_API_TOKEN_FILE" in readme
    assert "/.well-known/jmap" in readme
    assert "/jmap/session" in readme
    assert "https://api.fastmail.com" in readme
    assert "urn:ietf:params:jmap:mail" in readme
    assert "Authorization: Bearer" in readme
    assert "Mailbox/get" in readme
    assert "roles" in readme
    assert "apiUrl" in readme
    assert "phl.api.fastmail.com" in readme
    assert "stop before the gateway cutover" in readme
    assert "never require this credential" in readme
    assert "Fastmail" in readme
    for route in (
        "/mail/folders",
        "x-fastmail-api-token",
        "onDestroyRemoveEmails: false",
    ):
        assert route in readme, route
