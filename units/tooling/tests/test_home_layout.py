"""The shared home layout query and NSS check."""

from __future__ import annotations

import pwd
from types import SimpleNamespace

import pytest
from homelab.tooling import home_layout
from homelab.tooling.cli import main


def test_home_root_and_path_are_composed_centrally() -> None:
    assert home_layout.HOME_ROOT == "/var/home"
    assert home_layout.home("smores") == "/var/home/smores"
    assert home_layout.home("agent") == "/var/home/agent"
    assert home_layout.home("assistant") == "/var/home/assistant"


@pytest.mark.parametrize(
    "user",
    ["", ".", "..", "a/b", "/root", "a b", "a\tb", "a\nb", ".hidden", "-flag"],
)
def test_home_rejects_invalid_account_names(user: str) -> None:
    with pytest.raises(ValueError, match="invalid account name"):
        home_layout.home(user)


def test_cli_root_and_path(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["home-layout", "root"]) == 0
    assert capsys.readouterr().out == "/var/home\n"
    assert main(["home-layout", "path", "smores"]) == 0
    assert capsys.readouterr().out == "/var/home/smores\n"


@pytest.mark.parametrize("user", [".", "..", "a/b"])
def test_cli_path_rejects_invalid_names(user: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["home-layout", "path", user]) == 2
    assert "invalid account name" in capsys.readouterr().err


def test_cli_check_reports_ok_rows_for_repeated_users(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        pwd,
        "getpwnam",
        lambda user: SimpleNamespace(pw_dir=home_layout.home(user)),
    )
    assert main(["home-layout", "check", "smores", "smores"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ("ok smores /var/home/smores\nok smores /var/home/smores\n")
    assert captured.err == ""


def test_cli_check_reports_mismatch_and_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Negative fixture: a legacy root and a missing principal both report drift.
    homes = {"smores": "/home/smores", "agent": "/var/home/agent"}

    def lookup(user: str) -> SimpleNamespace:
        if user not in homes:
            raise KeyError(user)
        return SimpleNamespace(pw_dir=homes[user])

    monkeypatch.setattr(pwd, "getpwnam", lookup)
    assert main(["home-layout", "check", "smores", "agent", "assistant"]) == 1
    captured = capsys.readouterr()
    assert "FAIL smores expected=/var/home/smores actual=/home/smores" in captured.out
    assert "ok agent /var/home/agent" in captured.out
    assert "FAIL assistant expected=/var/home/assistant actual=missing" in captured.out
    assert "2 of 3 user home(s) differ from /var/home" in captured.err


@pytest.mark.parametrize(
    "args",
    [["home-layout"], ["home-layout", "nope"], ["home-layout", "path"], ["home-layout", "check"]],
)
def test_cli_usage_errors_exit_two(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(args) == 2
    assert "usage: homelab-tooling home-layout" in capsys.readouterr().err
