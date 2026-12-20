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
    assert "org.opencontainers.image.description=" in containerfile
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
    sieve = (package / "sieve.py").read_text(encoding="utf-8")
    server = (package / "server.py").read_text(encoding="utf-8")
    calendars = (package / "calendars.py").read_text(encoding="utf-8")
    combined = "\n".join((jmap, folders, sieve, server, calendars))

    assert 'FIXED_ORIGIN = "https://mail.thundermail.com"' in jmap
    assert 'ACCOUNT = "smores@thundermail.com"' in jmap
    assert '"Authorization": _basic(password)' in jmap
    assert "300 <= status <= 399" in jmap
    assert '"onDestroyRemoveEmails": False' in folders
    assert 'PROTECTED_NAMES = frozenset({"human-rules", "managed"})' in sieve
    assert '"SieveScript/validate"' in sieve
    assert '"onSuccessActivateScript"' in sieve
    assert '"onSuccessDeactivateScript"' in sieve
    assert 'PASSWORD_HEADER = "x-thundermail-password"' in server
    assert 'LISTEN_HOST = "10.89.77.3"' in server
    assert "LISTEN_PORT = 18013" in server
    assert '"Calendar/get"' in calendars
    assert '"CalendarEvent/set"' in calendars
    assert '"sendSchedulingMessages": False' in calendars
    assert "CALENDAR_CAPABILITY" in calendars
    for absent_method in (
        '"Calendar/set"',
        '"CalendarEvent/get"',
        '"CalendarEvent/query"',
        '"CalendarEvent/changes"',
        '"CalendarEvent/copy"',
    ):
        assert absent_method not in calendars
    assert "BEGIN:VCALENDAR" in calendars
    assert "BEGIN:VEVENT" in calendars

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
    for legacy in ("ManageSieve", "imaplib", "CalDAV"):
        assert legacy not in combined


def test_readme_records_live_read_only_session_probe() -> None:
    readme = (UNIT / "README.md").read_text(encoding="utf-8")
    assert "Authenticated read-only session probe before cutover" in readme
    assert "/.well-known/jmap" in readme
    assert "/jmap/session" in readme
    assert "urn:ietf:params:jmap:mail" in readme
    assert "urn:ietf:params:jmap:sieve" in readme
    assert "urn:ietf:params:jmap:calendars" in readme
    assert "POST /calendars/{calendar_id}/events" in readme
    assert "GET /calendars" in readme
    assert "Etc/UTC" in readme
    assert "sendSchedulingMessages: false" in readme
    assert "no CalDAV fallback" in readme
    assert "stop before the gateway cutover" in readme
    assert "never require this credential" in readme
    for route in (
        "/mail/folders",
        "/sieve/scripts",
        "/sieve/validate",
        "/sieve/scripts/deactivate",
        "x-thundermail-password",
        "onDestroyRemoveEmails: false",
        "human-rules",
        "managed",
    ):
        assert route in readme, route
