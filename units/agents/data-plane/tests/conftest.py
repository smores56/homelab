"""The loopback CalDAV server and one app password, shared by the suites here."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from caldav_fake import KEY, FakeCalDAV  # noqa: E402


@pytest.fixture
def serve():
    servers: list[FakeCalDAV] = []

    def start(**kwargs) -> FakeCalDAV:
        server = FakeCalDAV(**kwargs)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


@pytest.fixture
def key_file(tmp_path: Path) -> str:
    path = tmp_path / "agent-fastmail-calendar-password"
    path.write_text(KEY + "\n", encoding="utf-8")
    return str(path)
