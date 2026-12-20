"""Behavior of the Python server check and its pure helpers."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from homelab.server import check
from homelab.server.check import CheckError, Context, Report, load_shell_env
from homelab.server.check_access import _private_material_found
from homelab.server.check_assistant_server import _has_policy
from homelab.server.check_deploy import (
    _copy_sources_exist,
    _runtime_installs_only_caddy,
    _state_tree_copy_sources,
)
from homelab.server.check_image import _loopback_block_last, _update_upgrades_the_deployment
from homelab.server.check_secrets import _libexec_programs_from_text


def test_report_prints_rows_and_counts(capsys: pytest.CaptureFixture[str]) -> None:
    report = Report()
    report.ok("a passing row")
    report.fail("a failing row")
    report.check("a raising row", lambda: 1 / 0)
    output = capsys.readouterr()
    assert "ok   a passing row" in output.out
    assert "FAIL a failing row" in output.out
    assert "FAIL a raising row" in output.out
    assert report.checks == 3
    assert report.failures == 2


def test_load_shell_env_expands_references_and_rejects_junk(tmp_path: Path) -> None:
    facts = tmp_path / "facts.env"
    facts.write_text(
        "# comment\n"
        "UCORE_IMAGE=ghcr.io/example/core:stable\n"
        "export IMAGE_REPO=${UCORE_IMAGE}/server\n"
        'QUOTED="a value"\n',
        encoding="utf-8",
    )
    env = load_shell_env(facts)
    assert env["UCORE_IMAGE"] == "ghcr.io/example/core:stable"
    assert env["IMAGE_REPO"] == "ghcr.io/example/core:stable/server"
    assert env["QUOTED"] == "a value"
    bad = tmp_path / "bad.env"
    bad.write_text("not a pair\n", encoding="utf-8")
    with pytest.raises(CheckError):
        load_shell_env(bad)


def test_context_parses_containerfile_copy_sources_and_enabled_units(tmp_path: Path) -> None:
    containerfile = tmp_path / "units/server/image/Containerfile"
    containerfile.parent.mkdir(parents=True)
    containerfile.write_text(
        "FROM base AS build\n"
        "FROM base\n"
        "COPY --from=build /src/tool /usr/local/bin/tool\n"
        "COPY --chown=0:0 pyproject.toml uv.lock \\\n"
        "     units/server/state/rootfs/ /\n"
        "RUN set -eux; \\\n"
        "    systemctl --no-reload enable \\\n"
        '      "foo.service" bar.timer; \\\n'
        "    # systemctl enable ghost.service\n"
        "    echo done\n",
        encoding="utf-8",
    )
    context = Context(tmp_path)
    sources = context.copy_sources()
    assert "pyproject.toml" in sources
    assert "uv.lock" in sources
    assert "units/server/state/rootfs/" in sources
    assert all("--" not in source for source in sources)
    enabled = context.image_enabled_units()
    assert {"foo.service", "bar.timer"} <= enabled
    assert "ghost.service" not in enabled


def test_main_contract_honors_root_and_exit_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[Path] = []

    def passing(context: Context, report: Report) -> None:
        seen.append(context.root)
        report.ok("fixture row")

    monkeypatch.setattr(check, "_load_sections", lambda: (passing,))
    assert check.main(["--root", str(tmp_path)]) == 0
    assert seen == [tmp_path.resolve()]
    assert "ok   fixture row" in capsys.readouterr().out

    def failing(context: Context, report: Report) -> None:
        report.fail("fixture failure")

    monkeypatch.setattr(check, "_load_sections", lambda: (failing,))
    assert check.main(["--root", str(tmp_path)]) == 1
    output = capsys.readouterr()
    assert "FAIL fixture failure" in output.out
    assert "server image static checks failed" in output.err


def test_main_default_root_is_the_checkout(
    repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Path] = []

    def observe(context: Context, report: Report) -> None:
        seen.append(context.root)
        report.ok("root observed")

    monkeypatch.setattr(check, "_load_sections", lambda: (observe,))
    assert check.main([]) == 0
    assert seen == [repo_root.resolve()]


def test_module_entrypoint_help(tooling_env: dict[str, str], repo_root: Path) -> None:
    env = dict(tooling_env)
    paths = [repo_root / "units/server/src", repo_root / "units/platform/src"]
    env["PYTHONPATH"] = ":".join([*(str(p) for p in paths), env["PYTHONPATH"]])
    completed = subprocess.run(
        [sys.executable, "-m", "homelab.server.check", "--help"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert "--root" in completed.stdout
    assert "homelab.server.check" in completed.stdout


def test_update_upgrade_predicate_refuses_digest_resolution(tmp_path: Path) -> None:
    good = (
        "ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto\nSuccessExitStatus=SIGTERM\n"
    )
    assert _update_upgrades_the_deployment(good)
    assert not _update_upgrades_the_deployment("ExecStart=/bin/sh -c 'skopeo inspect docker://x'\n")
    fixture = tmp_path / "old.service"
    fixture.write_text(good + "ExecStart=/usr/bin/bootc switch x\n", encoding="utf-8")
    assert not _update_upgrades_the_deployment(fixture.read_text())


def test_runtime_stage_package_guard_accepts_only_the_reviewed_install() -> None:
    base = (
        "FROM ${BASE_IMAGE} AS sudo-build\nRUN dnf install -y git\nFROM ${BASE_IMAGE} AS runtime\n"
    )
    install = (
        "    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot "
        "git-core google-noto-sans-cjk-vf-fonts; \\\n"
        "    dnf5 clean all;\n"
    )
    assert _runtime_installs_only_caddy(base + install)
    assert not _runtime_installs_only_caddy(base + install + "    dnf5 install pam;\n")


def test_copy_source_existence_fixture(tmp_path: Path) -> None:
    (tmp_path / "units/x").mkdir(parents=True)
    (tmp_path / "units/x/file").write_text("x", encoding="utf-8")
    containerfile = tmp_path / "Containerfile"
    containerfile.write_text("FROM base\nCOPY units/x/file /etc/file\n", encoding="utf-8")
    context = Context(tmp_path)
    context.containerfile = containerfile
    assert _copy_sources_exist(context, str(containerfile))
    containerfile.write_text("FROM base\nCOPY units/x/missing /etc/missing\n", encoding="utf-8")
    assert not _copy_sources_exist(context, str(containerfile))


def test_state_tree_copy_source_guard_ignores_code_and_refuses_state() -> None:
    assert _state_tree_copy_sources(["units/materia/src/", "units/laptop/pyproject.toml"]) == []
    assert _state_tree_copy_sources(
        [
            "units/materia/state/MANIFEST.toml",
            "units/laptop/state/sysext/build.sh",
            "units/laptop/state/sysext",
        ]
    ) == [
        "units/materia/state/MANIFEST.toml",
        "units/laptop/state/sysext/build.sh",
        "units/laptop/state/sysext",
    ]


def test_libexec_scanner_ignores_comments_and_keeps_references() -> None:
    assert _libexec_programs_from_text("# /usr/libexec/ghost was retired\n") == set()
    assert _libexec_programs_from_text("ExecStart=/usr/libexec/real-helper\n") == {"real-helper"}


def test_loopback_block_is_last_and_denies_passwords() -> None:
    good = "PasswordAuthentication no\nMatch Address 127.0.0.1,::1\n  PasswordAuthentication no\n"
    assert _loopback_block_last(good)
    bad = "Match Address 127.0.0.1,::1\n  PasswordAuthentication no\nPasswordAuthentication no\n"
    assert not _loopback_block_last(bad)


def test_assistant_policy_match_requires_all_fields() -> None:
    policies: list[dict[str, object]] = [
        {"action": "provider.use", "resource": "*", "effect": "deny"},
        {"action": "provider.use", "resource": "local", "effect": "allow"},
    ]
    assert _has_policy(policies, "provider.use", "*", "deny")
    assert not _has_policy(policies, "provider.use", "local", "deny")


def test_private_material_scanner_rejects_a_key(tmp_path: Path) -> None:
    state = tmp_path / "units/server/state"
    state.mkdir(parents=True)
    (state / "safe.conf").write_text("nothing secret\n", encoding="utf-8")
    context = Context(tmp_path)
    assert not _private_material_found(context)
    (state / "leak.txt").write_text("-----BEGIN " + "PRIVATE KEY-----\n", encoding="utf-8")
    assert _private_material_found(context)
