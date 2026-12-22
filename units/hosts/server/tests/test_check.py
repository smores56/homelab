"""Behavior of the Python server check and its pure helpers."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from homelab.server import check, check_assistant_server
from homelab.server.check import CheckError, Context, Report, load_shell_env
from homelab.server.check_access import _private_material_found
from homelab.server.check_assistant_server import _has_policy
from homelab.server.check_deploy import (
    GATEWAY_DOC_FILES,
    _copy_sources_exist,
    _docs_with_placeholders,
    _docs_with_stale_live_commands,
    _missing,
    _runtime_installs_only_greenboot,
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
    containerfile = tmp_path / "units/hosts/server/image/Containerfile"
    containerfile.parent.mkdir(parents=True)
    containerfile.write_text(
        "FROM base AS build\n"
        "FROM base\n"
        "COPY --from=build /src/tool /usr/local/bin/tool\n"
        "COPY --chown=0:0 pyproject.toml uv.lock \\\n"
        "     units/hosts/server/state/rootfs/ /\n"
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
    assert "units/hosts/server/state/rootfs/" in sources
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
    paths = [repo_root / "units/hosts/server/src", repo_root / "units/platform/src"]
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
        "    dnf5 -y --setopt=install_weak_deps=False install greenboot; \\\n    dnf5 clean all;\n"
    )
    assert _runtime_installs_only_greenboot(base + install)
    assert not _runtime_installs_only_greenboot(base + install + "    dnf5 install pam;\n")
    assert not _runtime_installs_only_greenboot(
        base + "    dnf5 -y --setopt=install_weak_deps=False install caddy "
        "git-core google-noto-sans-cjk-vf-fonts; \\\n"
    )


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
    assert (
        _state_tree_copy_sources(["units/materia/src/", "units/hosts/laptop/pyproject.toml"]) == []
    )
    assert _state_tree_copy_sources(["units/materia/state/secrets/vault.yml"]) == [
        "units/materia/state/secrets/vault.yml"
    ]
    assert _state_tree_copy_sources(
        [
            "units/materia/state/MANIFEST.toml",
            "units/hosts/laptop/state/sysext/build.sh",
            "units/hosts/laptop/state/sysext",
        ]
    ) == [
        "units/materia/state/MANIFEST.toml",
        "units/hosts/laptop/state/sysext/build.sh",
        "units/hosts/laptop/state/sysext",
    ]


def test_libexec_scanner_ignores_comments_and_keeps_references() -> None:
    assert _libexec_programs_from_text("# /usr/libexec/ghost was retired\n") == set()
    assert _libexec_programs_from_text("ExecStart=/usr/libexec/real-helper\n") == {"real-helper"}


def test_loopback_block_is_last_and_denies_passwords() -> None:
    good = "PasswordAuthentication no\nMatch Address 127.0.0.1,::1\n  PasswordAuthentication no\n"
    assert _loopback_block_last(good)
    bad = "Match Address 127.0.0.1,::1\n  PasswordAuthentication no\nPasswordAuthentication no\n"
    assert not _loopback_block_last(bad)


def test_assistant_server_static_checks_pass_on_the_tree(repo_root: Path) -> None:
    report = Report()
    check_assistant_server.run(Context(repo_root), report)
    assert report.failures == 0


def test_gateway_doc_helpers_detect_placeholders_and_stale_live_commands() -> None:
    clean = {"docs/ok.md": "exact final commands only\n"}
    assert _docs_with_placeholders(clean) == []
    assert _docs_with_stale_live_commands(clean) == []
    assert _missing("exact final commands", ("exact", "final", "absent")) == ["absent"]
    assert _docs_with_placeholders({"docs/todo.md": "TODO: finish this\n"}) == ["docs/todo.md"]
    assert _docs_with_placeholders({"docs/tbd.md": "TBD later\n"}) == ["docs/tbd.md"]
    for stale in (
        "systemctl start tinyfish-proxy.service\n",
        "podman exec agent-media curl http://127.0.0.1:18010\n",
        "curl http://127.0.0.1:18009\n",
    ):
        assert _docs_with_stale_live_commands({"docs/stale.md": stale}) == ["docs/stale.md"]
    cleanup_tag = "restic forget --tag unit:agent-media\n"
    assert _docs_with_stale_live_commands({"docs/cleanup.md": cleanup_tag}) == []
    assert _docs_with_stale_live_commands(
        {"docs/stale.md": "systemctl restart agent-media.service\n"}
    ) == ["docs/stale.md"]


def test_gateway_docs_carry_the_final_operations_contract(repo_root: Path) -> None:
    texts = {
        relative: (repo_root / relative).read_text(encoding="utf-8")
        for relative in GATEWAY_DOC_FILES
    }
    assert _docs_with_placeholders(texts) == []
    assert _docs_with_stale_live_commands(texts) == []
    runbook = texts["units/hosts/server/runbook.md"]
    for needle in (
        "10.89.75.2:18011",
        "10.89.78.2:18012",
        "10.89.77.3:18013",
        "sudo podman network inspect --format",
        '.transports.docker["cr.agentgateway.dev/agentgateway"][0].type == "insecureAcceptAnything"',
        "ss -ltnH",
        "cat /proc/net/ipv6_route",
        "peer_refused",
        "network_refused",
        "host_refused",
        "coding_refused",
        "agent_gateway_guard",
        "agent_proxy_guard",
        "guard table missing",
        "probe failed: host ->",
        "probe failed: agent-coding ->",
        "unexpected reachability: host ->",
        "unexpected reachability: agent-coding ->",
        "probe failed: broker -> proxy",
        "unexpected reachability: broker -> proxy",
        "Only the four images this repository",
        "openssl s_client",
        "-servername other.example",
        "https://agent.tinyfish.ai:8443/",
        "http://example.com/",
        "-L -o /dev/null",
        "X-API-Key",
        "immich_album_list",
        '"body": {"query": "homelab"}',
        '"path": {"album_id": album_id}',
        '"body": {"albumName": scratch_album}',
        'set(value) == {"data"}',
        "two `true` lines and `env-ok`",
        '(.password | type == "string" and length > 0)',
        "tools 11",
        "Mailbox/get",
        "materia-agent-fastmail-api-token",
        "FASTMAIL_API_TOKEN_FILE",
        "https://api.fastmail.com",
        "Authorization: Bearer",
        "no-sieve-calendar-tools",
        "mail-folder-lifecycle",
        "Sieve or calendar tool is exposed",
        "opencode service set env TINYFISH_API_KEY '<value>'",
        "sudo systemctl restart agent-mail-stream.service",
        "agent-fastmail-app-password",
        "x-fastmail-api-token",
        "imap.fastmail.com:993",
        "https://caldav.fastmail.com/dav/",
        "feeds-backup-$target.service",
        "unit:feeds,verified",
        "fastmail.mail",
        "fastmail.calendar",
        "scratch `--target` location",
        "no on-host archive",
        "sudo rm -rf /var/lib/state/agent/media",
        "test ! -e /var/lib/state/agent/media",
        "forget --prune --host smortress --tag unit:agent-media",
        "snapshots --json --no-lock --host smortress --tag unit:agent-media",
        "set -euo pipefail",
        "including any without `verified`",
        "r2-credentials.yaml",
        "no scheduled retention forgets",
        "The two local snapshot queries and the R2 snapshot query each print `[]`",
        "prove the 33 new template instances",
    ):
        assert needle in runbook, needle
    secrets_doc = texts["docs/secrets.md"]
    assert (
        "`agent-config`, `agent-collect-calendar`, `agent-collect-finance`, "
        "`agent-local`, `agent-mail-stream`, `agentgateway`" in secrets_doc
    )
    assert "`opencode service set env TINYFISH_API_KEY`" in secrets_doc
    assert "`agent-fastmail-app-password`" in secrets_doc
    assert "Typed tools and the only web path" in texts["docs/agent-data-plane.md"]
    assert "Fixed-listener nftables guards" in texts["docs/agent-data-plane.md"]
    assert "/var/lib/state/agent/media" in texts["units/recovery/README.md"]
    assert "unit:agent-media" in texts["units/recovery/README.md"]
    assert "including any without `verified`" in texts["units/recovery/README.md"]
    assert "agentgateway-egress" in texts["units/materia/README.md"]
    assert "fixed-listener nftables guards" in texts["units/materia/README.md"]


def test_assistant_policy_match_requires_all_fields() -> None:
    policies: list[dict[str, object]] = [
        {"action": "provider.use", "resource": "*", "effect": "deny"},
        {"action": "provider.use", "resource": "local", "effect": "allow"},
    ]
    assert _has_policy(policies, "provider.use", "*", "deny")
    assert not _has_policy(policies, "provider.use", "local", "deny")


def test_private_material_scanner_rejects_a_key(tmp_path: Path) -> None:
    state = tmp_path / "units/hosts/server/state"
    state.mkdir(parents=True)
    (state / "safe.conf").write_text("nothing secret\n", encoding="utf-8")
    context = Context(tmp_path)
    assert not _private_material_found(context)
    (state / "leak.txt").write_text("-----BEGIN " + "PRIVATE KEY-----\n", encoding="utf-8")
    assert _private_material_found(context)
