"""Behavior tests for the agent-config-seed server command."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import server_services

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def make_fixture(tmp_path: Path) -> dict[str, Path]:
    state = tmp_path / "state"
    home = state / "local"
    home.mkdir(parents=True)
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "opencode.json").write_text('{"model": "local/local-agent"}\n', encoding="utf-8")
    (templates / "AGENTS.md").write_text("# Assistant\n", encoding="utf-8")
    (templates / "hledger-accounts.json").write_text(
        '{"checking": "assets:bank"}\n', encoding="utf-8"
    )
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "agent-ui-assistant-password").write_text(
        "correct-horse-battery\nextra\n", encoding="utf-8"
    )
    return {
        "state": state,
        "home": home,
        "templates": templates,
        "secrets": secrets,
    }


def configure_env(monkeypatch: pytest.MonkeyPatch, fixture: dict[str, Path]) -> None:
    monkeypatch.setenv("SMORTRESS_AGENT_ROOT", str(fixture["state"]))
    monkeypatch.setenv("SMORTRESS_AGENT_TEMPLATE_DIR", str(fixture["templates"]))
    monkeypatch.setenv("SMORTRESS_AGENT_SECRETS_DIR", str(fixture["secrets"]))


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_seed_installs_templates_service_directories_and_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = make_fixture(tmp_path)
    configure_env(monkeypatch, fixture)
    monkeypatch.setenv("TINYFISH_API_KEY", "canary-search-key")
    home = fixture["home"]
    (home / ".env").write_text("OLD_KEY=value\n", encoding="utf-8")
    (home / "webui.env").write_text("OLD_PASSWORD=value\n", encoding="utf-8")
    (home / "workspace" / "existing.txt").parent.mkdir(parents=True)
    (home / "workspace" / "existing.txt").write_text("keep\n", encoding="utf-8")

    chowns: list[tuple[str, int, int]] = []
    monkeypatch.setattr(
        server_services,
        "_chown",
        lambda path, uid, gid: chowns.append((os.fspath(path), uid, gid)),
    )

    assert server_services.agent_config_seed([]) == 0
    captured = capsys.readouterr()
    assert "local assistant config seeded (OpenCode password refreshed)" in captured.out
    assert "local is seeded (config, workspace, watch, quarantine, index)" in captured.out
    assert "correct-horse-battery" not in captured.out + captured.err
    assert "canary-search-key" not in captured.out + captured.err
    assert "tinyfish" not in captured.out.lower() + captured.err.lower()

    config_dir = home / ".config" / "opencode"
    assert mode(config_dir / "opencode.json") == 0o444
    assert (config_dir / "opencode.json").read_text(
        encoding="utf-8"
    ) == '{"model": "local/local-agent"}\n'
    assert (config_dir / "AGENTS.md").read_text(encoding="utf-8") == "# Assistant\n"
    service = json.loads((config_dir / "service.json").read_text(encoding="utf-8"))
    assert service == {
        "port": 49376,
        "password": "correct-horse-battery\nextra",
        "env": {"SHELL": "/bin/bash"},
    }
    service_text = (config_dir / "service.json").read_text(encoding="utf-8")
    assert "tinyfish" not in service_text.lower()
    assert "TINYFISH_API_KEY" not in service_text
    assert "canary-search-key" not in service_text
    assert mode(config_dir / "service.json") == 0o600

    for directory in (
        home / ".config",
        config_dir,
        home / ".local" / "state" / "opencode",
        home / "workspace",
        home / "opencode" / "bin",
    ):
        assert directory.is_dir()
        assert mode(directory) == 0o750
        assert (str(directory), 967, 967) in chowns
    for directory in (
        home / "watch",
        home / "quarantine",
        home / "index",
        home / "index" / "hledger",
    ):
        assert directory.is_dir()
        assert mode(directory) == 0o755
        assert (str(directory), 1000, 1000) in chowns
    sync = home / "quarantine" / "firefox-sync"
    assert sync.is_dir() and mode(sync) == 0o700
    assert (str(sync), 1000, 1000) in chowns
    assert (str(home / "workspace" / "existing.txt"), 967, 967) in chowns
    assert mode(config_dir / "service.json") == 0o600
    assert (str(config_dir / "service.json"), 967, 967) in chowns

    assert not (home / ".env").exists()
    assert not (home / "webui.env").exists()
    assert (home / "index" / "hledger" / "accounts.json").read_text(encoding="utf-8") == (
        '{"checking": "assets:bank"}\n'
    )
    assert (str(home / "index" / "hledger" / "accounts.json"), 1000, 1000) in chowns
    assert not list(config_dir.glob(".service.*"))


def test_seed_keeps_an_operator_edited_account_mapping_and_refreshes_templates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = make_fixture(tmp_path)
    configure_env(monkeypatch, fixture)
    monkeypatch.setattr(server_services, "_chown", lambda *args: None)
    home = fixture["home"]
    accounts = home / "index" / "hledger" / "accounts.json"
    accounts.parent.mkdir(parents=True)
    accounts.write_text('{"custom": "assets:mine"}\n', encoding="utf-8")

    assert server_services.agent_config_seed([]) == 0
    assert accounts.read_text(encoding="utf-8") == '{"custom": "assets:mine"}\n'

    (fixture["templates"] / "opencode.json").write_text('{"model": "new"}\n', encoding="utf-8")
    (fixture["secrets"] / "agent-ui-assistant-password").write_text("rotation\n", encoding="utf-8")
    assert server_services.agent_config_seed([]) == 0
    config_dir = home / ".config" / "opencode"
    assert (config_dir / "opencode.json").read_text(encoding="utf-8") == '{"model": "new"}\n'
    service = json.loads((config_dir / "service.json").read_text(encoding="utf-8"))
    assert service["password"] == "rotation"


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("missing_home", "is missing; zfs-ready@state.service did not run"),
        ("missing_template", "the image has no OpenCode config template"),
        ("missing_instructions", "the image has no assistant instructions"),
        ("missing_password", "agent-ui-assistant-password Podman secret is not mounted"),
    ],
)
def test_seed_fails_closed_on_missing_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutation: str,
    message: str,
) -> None:
    fixture = make_fixture(tmp_path)
    configure_env(monkeypatch, fixture)
    monkeypatch.setattr(server_services, "_chown", lambda *args: None)
    if mutation == "missing_home":
        (fixture["home"] / "dummy").write_text("x", encoding="utf-8")
        (fixture["state"] / "local").rename(fixture["state"] / "other")
    elif mutation == "missing_template":
        (fixture["templates"] / "opencode.json").unlink()
    elif mutation == "missing_instructions":
        (fixture["templates"] / "AGENTS.md").unlink()
    else:
        (fixture["secrets"] / "agent-ui-assistant-password").unlink()
    assert server_services.agent_config_seed([]) == 1
    captured = capsys.readouterr()
    assert "agent-config-seed:" in captured.err
    assert message in captured.err


def test_seed_refuses_newline_only_password_and_missing_hledger_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = make_fixture(tmp_path)
    configure_env(monkeypatch, fixture)
    monkeypatch.setattr(server_services, "_chown", lambda *args: None)
    (fixture["secrets"] / "agent-ui-assistant-password").write_text("\n", encoding="utf-8")
    assert server_services.agent_config_seed([]) == 1
    assert "the OpenCode password is empty" in capsys.readouterr().err

    (fixture["secrets"] / "agent-ui-assistant-password").write_text("secret\n", encoding="utf-8")
    (fixture["templates"] / "hledger-accounts.json").unlink()
    assert server_services.agent_config_seed([]) == 1
    assert "No such file" in capsys.readouterr().err


def test_cli_reports_missing_dataset_without_stdout(tmp_path: Path) -> None:
    env = {
        "SMORTRESS_AGENT_ROOT": str(tmp_path / "absent"),
        "SMORTRESS_AGENT_TEMPLATE_DIR": str(tmp_path / "templates"),
        "SMORTRESS_AGENT_SECRETS_DIR": str(tmp_path / "secrets"),
    }
    result = run_cli("agent-config-seed", env=env)
    assert result.returncode == 1
    assert "agent-config-seed:" in result.stderr
    assert "is missing; zfs-ready@state.service did not run" in result.stderr
    assert result.stdout == ""
