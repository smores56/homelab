"""The tooling dispatcher exposes dynamic command modules and fail-closed usage."""

from __future__ import annotations

import pytest

from homelab.tooling.cli import main


def test_help_lists_commands_and_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "usage: homelab-tooling <command>" in out


def test_unknown_command_fails_closed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["definitely-not-a-command"]) == 2
    err = capsys.readouterr().err
    assert "unknown command" in err
