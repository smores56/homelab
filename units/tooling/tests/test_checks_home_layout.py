"""Behavior of the repo-wide home-layout drift guard."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from homelab.tooling.check_home_layout import home_layout_findings

CENTRAL = "units/tooling/src/homelab/tooling/home_layout.py"


def write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_checker(
    repo: Path, *extra: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "check-home-layout",
            *(["--root", str(repo)] if cwd is None else []),
            *extra,
        ],
        cwd=cwd or repo,
        capture_output=True,
        text=True,
        check=False,
    )


def output(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def clean_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    write(
        repo,
        "units/server/state/rootfs/etc/sysusers.d/agent.conf",
        'g agent 968\nu agent 968:968 "Coding agent" /var/home/agent /usr/sbin/nologin\n',
    )
    write(
        repo,
        "units/server/state/rootfs/etc/sysusers.d/assistant.conf",
        'g assistant 967\nu assistant 967:967 "Personal assistant" '
        "/var/home/assistant /usr/sbin/nologin\n",
    )
    write(
        repo,
        "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "d /var/home/agent 0700 agent agent -\nd /var/home/assistant 0750 assistant smores -\n",
    )
    write(repo, "units/server/src/runtime.py", 'AGENT_HOME = "/var/home/agent"\n')
    write(repo, CENTRAL, 'HOME_ROOT = "/var/home"\n')
    return repo


def test_checker_passes_on_clean_repository_fixture(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    proc = run_checker(repo)
    assert proc.returncode == 0, output(proc)
    assert "home layout matches the shared definition" in output(proc)
    assert home_layout_findings(repo) == []


def test_checker_passes_on_the_real_repository(repo_root: Path) -> None:
    proc = run_checker(repo_root)
    assert proc.returncode == 0, output(proc)
    assert "home layout matches the shared definition" in output(proc)


def test_runtime_legacy_home_literal_fails_with_file_and_line(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixture: a stale user home root in runtime code must be reported.
    write(
        repo,
        "units/user/state/scripts/install-agent-account.sh",
        "#!/bin/sh\nagent_home=/home/agent\n",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    text = output(proc)
    assert "units/user/state/scripts/install-agent-account.sh:2:" in text
    assert "expected home root /var/home actual /home" in text
    assert "/home/agent" in text


def test_wrong_root_fails(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    # Negative fixture: a stale root outside the canonical home layout.
    write(repo, "units/server/src/runtime.py", 'HOME = "/srv/home/smores"\n')
    proc = run_checker(repo)
    assert proc.returncode != 0
    text = output(proc)
    assert "units/server/src/runtime.py:1:" in text
    assert "expected home root /var/home actual /srv/home" in text


def test_bare_home_root_literals_fail(tmp_path: Path) -> None:
    for literal, expected in (
        ("/srv/home", "expected home root /var/home actual /srv/home"),
        ("/var/home", "expected shared HOME_ROOT reference actual /var/home"),
    ):
        repo = tmp_path / literal.replace("/", "_")
        repo.mkdir()
        # Negative fixture: copying a root constant instead of deriving home().
        write(repo, "units/server/src/runtime.py", f'ROOT = "{literal}"\n')
        proc = run_checker(repo)
        assert proc.returncode != 0
        text = output(proc)
        assert "units/server/src/runtime.py:1:" in text
        assert expected in text


def test_configured_home_root_accepts_matching_rows_and_skips_central_definition(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    write(repo, CENTRAL, 'HOME_ROOT = "/var/home"\n')
    write(repo, "units/server/src/runtime.py", 'HOME = "/srv/home/smores"\n')
    write(
        repo,
        "units/server/state/rootfs/etc/sysusers.d/agent.conf",
        'u agent 968:968 "Coding agent" /srv/home/agent /usr/sbin/nologin\n',
    )
    write(
        repo,
        "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "d /srv/home/agent 0700 agent agent -\n",
    )
    proc = run_checker(repo, "--home-root", "/srv/home")
    assert proc.returncode == 0, output(proc)


def test_configured_home_root_reports_literals_under_the_wrong_root(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    # Negative fixture: the canonical root is stale under the configured layout.
    write(repo, "units/server/src/runtime.py", 'HOME = "/var/home/smores"\n')
    proc = run_checker(repo, "--home-root", "/srv/home")
    assert proc.returncode != 0
    text = output(proc)
    assert "units/server/src/runtime.py:1:" in text
    assert "expected home root /srv/home actual /var/home" in text


def test_sysusers_legacy_or_wrong_home_row_fails(tmp_path: Path) -> None:
    # Negative fixtures: stale root and wrong account home.
    for actual in ("/home/agent", "/var/home/other"):
        repo = clean_repo(tmp_path / actual.replace("/", "_"))
        write(
            repo,
            "units/server/state/rootfs/etc/sysusers.d/agent.conf",
            f'g agent 968\nu agent 968:968 "Coding agent" {actual} /usr/sbin/nologin\n',
        )
        proc = run_checker(repo)
        assert proc.returncode != 0
        text = output(proc)
        assert "units/server/state/rootfs/etc/sysusers.d/agent.conf:2:" in text
        assert f"expected /var/home/agent actual {actual}" in text


def test_sysusers_row_without_shell_still_checks_home(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixture: the home field is still the fifth field when shell is omitted.
    write(
        repo,
        "units/server/state/rootfs/etc/sysusers.d/agent.conf",
        'u agent 968:968 "Coding agent" /var/home/other\n',
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    text = output(proc)
    assert "units/server/state/rootfs/etc/sysusers.d/agent.conf:1:" in text
    assert "expected /var/home/agent actual /var/home/other" in text


def test_unparseable_native_rows_fail(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixture: malformed quoting must not be skipped silently.
    write(
        repo,
        "units/server/state/rootfs/etc/sysusers.d/agent.conf",
        'u agent 968:968 "Coding agent /var/home/agent /usr/sbin/nologin\n',
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    assert "cannot parse native sysusers row" in output(proc)


def test_tmpfiles_directory_types_validate_home_rows(tmp_path: Path) -> None:
    for kind in ("d", "D", "v"):
        repo = clean_repo(tmp_path / kind)
        # Negative fixture: the home path does not match the owning account.
        write(
            repo,
            "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
            f"d /var/home/agent 0700 agent agent -\n{kind} /var/home/other 0750 assistant smores -\n",
        )
        proc = run_checker(repo)
        assert proc.returncode != 0
        text = output(proc)
        assert "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf:2:" in text
        assert "expected /var/home/assistant actual /var/home/other" in text


def test_principals_component_rows_are_validated_when_present(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    # Negative fixtures: stale-root rows in the future principals component.
    write(
        repo,
        "units/materia/state/components/principals/principals.conf",
        'u agent 968:968 "Coding agent" /home/agent /usr/sbin/nologin\n',
    )
    write(
        repo,
        "units/materia/state/components/principals/homes.conf",
        "d /home/assistant 0750 assistant smores -\n",
    )
    proc = run_checker(repo)
    assert proc.returncode != 0
    text = output(proc)
    assert "units/materia/state/components/principals/principals.conf:1:" in text
    assert "expected /var/home/agent actual /home/agent" in text
    assert "units/materia/state/components/principals/homes.conf:1:" in text
    assert "expected /var/home/assistant actual /home/assistant" in text


def test_home_shaped_state_capture_path_is_not_flagged(tmp_path: Path) -> None:
    repo = clean_repo(tmp_path)
    write(
        repo,
        "units/tooling/src/runtime.py",
        'CAPTURE = "/var/lib/state/home/zellij-cache"\nBACKUP = "/state/home"\n',
    )
    proc = run_checker(repo)
    assert proc.returncode == 0, output(proc)


def test_docs_tests_and_fixtures_are_not_scanned(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    # Negative fixtures outside runtime/config slots are documentation only.
    write(repo, "docs/example.md", "path /home/agent\n")
    write(repo, "units/server/runbook.md", "path /home/agent\n")
    write(repo, "units/server/tests/test_example.py", 'BAD = "/home/agent"\n')
    write(repo, "tests/fixtures/sample.sh", "agent_home=/home/agent\n")
    write(repo, "units/user/tests/test_example.py", 'BAD = "/home/agent"\n')
    proc = run_checker(repo)
    assert proc.returncode == 0, output(proc)
