"""Behavior of the repo-wide home-layout drift guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from homelab.tooling.check_home_layout import home_layout_findings
from homelab.tooling.cli import main

CENTRAL = "units/boot-helper/src/homelab/boot_helper/_common.py"


def write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def clean_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    write(
        repo,
        "units/hosts/server/state/rootfs/etc/sysusers.d/agent.conf",
        'g agent 968\nu agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin\n',
    )
    write(
        repo,
        "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "d /var/home/agent 0700 agent agent -\n",
    )
    write(repo, "units/hosts/server/src/runtime.py", 'AGENT_HOME = "/var/home/agent"\n')
    write(repo, CENTRAL, 'HOME_ROOT = "/var/home"\n')
    return repo


def test_clean_fixture_passes(tmp_path: Path) -> None:
    assert home_layout_findings(clean_repo(tmp_path)) == []


def test_cli_passes_on_the_real_repository(
    repo_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo_root)
    assert main(["check-home-layout"]) == 0
    assert "home layout matches the shared definition" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("/home/agent", "expected home root /var/home actual /home"),
        ("/srv/home/smores", "expected home root /var/home actual /srv/home"),
        ("/srv/home", "expected home root /var/home actual /srv/home"),
        ("/var/home", "expected shared HOME_ROOT reference actual /var/home"),
    ],
)
def test_stale_or_copied_root_literal_fails(tmp_path: Path, literal: str, expected: str) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixture: runtime code must not choose or copy a home root.
    write(repo, "units/hosts/server/src/runtime.py", f'ROOT = "{literal}"\n')
    findings = home_layout_findings(repo)
    assert any(
        "units/hosts/server/src/runtime.py:1:" in row and expected in row for row in findings
    )


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            'u agent 968:968 "Coding agent" /var/home/other /usr/sbin/nologin\n',
            "expected /var/home/agent actual /var/home/other",
        ),
        (
            'u agent 968:968 "Coding agent" /var/home/other\n',
            "expected /var/home/agent actual /var/home/other",
        ),
        (
            'u agent 968:968 "Coding agent" /home/agent /usr/sbin/nologin\n',
            "expected /var/home/agent actual /home/agent",
        ),
    ],
)
def test_sysusers_home_row_mismatch_fails(tmp_path: Path, line: str, expected: str) -> None:
    repo = clean_repo(tmp_path)
    write(repo, "units/hosts/server/state/rootfs/etc/sysusers.d/agent.conf", line)
    findings = home_layout_findings(repo)
    assert any(
        "units/hosts/server/state/rootfs/etc/sysusers.d/agent.conf:1:" in row and expected in row
        for row in findings
    )


@pytest.mark.parametrize("directory_type", ["d", "D", "v"])
def test_tmpfiles_home_row_mismatch_fails(tmp_path: Path, directory_type: str) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixture: the path does not match the owning account.
    write(
        repo,
        "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        f"{directory_type} /var/home/other 0750 agent agent -\n",
    )
    findings = home_layout_findings(repo)
    assert any(
        "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf:1:" in row
        and "expected /var/home/agent actual /var/home/other" in row
        for row in findings
    )


def test_principals_component_rows_are_validated_when_present(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixtures: stale-root rows in the future principals component.
    write(
        repo,
        "units/materia/state/components/principals/principals.conf.gotmpl",
        'u agent 968:968 "Coding agent" /home/agent /usr/sbin/nologin\n',
    )
    write(
        repo,
        "units/materia/state/components/principals/homes.conf.gotmpl",
        "d /home/assistant 0750 assistant smores -\n",
    )
    text = "\n".join(home_layout_findings(repo))
    assert (
        "principals.conf.gotmpl:1:" in text
        and "expected /var/home/agent actual /home/agent" in text
    )
    assert (
        "homes.conf.gotmpl:1:" in text
        and "expected /var/home/assistant actual /home/assistant" in text
    )


def test_excluded_paths_and_state_capture_paths_pass(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    write(
        repo,
        "units/hosts/server/src/runtime.py",
        'BACKUP = "/state/home"\nCAPTURE = "/var/lib/state/home/zellij"\n',
    )
    # Negative fixtures outside runtime/config slots are documentation only.
    write(repo, "docs/example.md", "path /home/agent\n")
    write(repo, "units/hosts/server/runbook.md", "path /home/agent\n")
    write(repo, "units/hosts/server/tests/test_example.py", 'BAD = "/home/agent"\n')
    write(repo, "tests/fixtures/sample.sh", "agent_home=/home/agent\n")
    assert home_layout_findings(repo) == []


def test_group_readme_files_are_documentation_and_skipped(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    write(repo, "units/hosts/README.md", "example home /home/agent\n")
    write(repo, "units/agents/README.md", "example root /var/home\n")
    assert home_layout_findings(repo) == []
