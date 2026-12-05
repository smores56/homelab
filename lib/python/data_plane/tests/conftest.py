"""The loopback CalDAV server and one app password, shared by the suites here."""

from __future__ import annotations

from pathlib import Path

import pytest
from caldav_fake import KEY, FakeCalDAV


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
    path = tmp_path / "agent-thundermail-app-password"
    path.write_text(KEY + "\n", encoding="utf-8")
    return str(path)
