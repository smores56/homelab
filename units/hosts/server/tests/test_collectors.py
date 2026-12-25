"""Materia collectors component, upstream images and finance fixture behavior."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path

from homelab.tooling._catalog import APP_IMAGES, PUBLISH_PLAN_ORDER, app_image_ref

MATERIA = "components/collectors/resources"
SCRIPT = f"{MATERIA}/collectors-finance.sh"
REPO = Path(__file__).resolve().parents[4]


def _text(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def _run_finance(tmp_path: Path, accountset: Mapping[str, object], **extra: str):
    accountset_path = tmp_path / "accountset.json"
    accountset_path.write_text(json.dumps(accountset), encoding="utf-8")
    finance = tmp_path / "finance"
    accounts = finance / "accounts.json"
    accounts.parent.mkdir(parents=True, exist_ok=True)
    accounts.write_text('{"acct-1": "assets:bank:checking"}\n', encoding="utf-8")
    env = {
        **os.environ,
        "FINANCE_DIR": str(finance),
        "FINANCE_ACCOUNTS": str(accounts),
        "FINANCE_ACCOUNTS_TEMPLATE": str(tmp_path / "missing-template.json"),
        "FINANCE_ACCOUNTSET": str(accountset_path),
        **extra,
    }
    return (
        finance,
        accounts,
        subprocess.run(
            ["bash", str(REPO / SCRIPT)],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        ),
    )


def test_collectors_component_schedules_upstream_tools() -> None:
    manifest = _text("components/collectors/component.toml")
    assert "owner-migration gates" in manifest
    for line in (
        "Secrets = []",
        'Scripts = ["collectors-finance.sh"]',
        'Service = "mbsync.service"',
        'Service = "vdirsyncer.service"',
        'Service = "finance.service"',
        'Service = "ffsclient-history.service"',
        'Service = "beets-import.service"',
    ):
        assert line in manifest
    assert not list((REPO / MATERIA).glob("beets*.timer"))

    mbsync = _text(f"{MATERIA}/mbsync.service")
    for needle in (
        "docker.io/theohbrothers/docker-isync:1.5.1",
        "--volume /srv/email:/mail:z",
        "--volume /var/lib/state/collectors/mbsync:/state:z",
        "--volume /var/lib/materia/components/collectors/mbsyncrc.conf:/mbsyncrc:ro,z",
        "--secret materia-collectors-fastmail-mail-password,type=mount,"
        "target=/run/secrets/fastmail-mail-password,uid=1000,gid=1000,mode=0400",
        "--read-only --cap-drop=ALL --security-opt no-new-privileges --user 1000:1000",
    ):
        assert needle in mbsync, needle
    config = _text(f"{MATERIA}/mbsyncrc.conf")
    for needle in (
        "Host imap.fastmail.com",
        "Port 993",
        'PassCmd "cat /run/secrets/fastmail-mail-password"',
        "Sync Pull",
        "Remove Near",
        "Expunge Near",
        "SyncState /state/mbsync",
    ):
        assert needle in config, needle

    vdirsyncer = _text(f"{MATERIA}/vdirsyncer.service")
    for needle in (
        "docker.io/bleala/vdirsyncer:2.7.1",
        "--volume /srv/calendar:/calendar:z",
        "--volume /var/lib/state/collectors/vdirsyncer:/state:z",
        "--volume /var/lib/materia/components/collectors/vdirsyncer.conf:/vdirsyncer/config:ro,z",
        "--secret materia-collectors-fastmail-calendar-password,type=mount,"
        "target=/run/secrets/fastmail-calendar-password,uid=1000,gid=1000,mode=0400",
        "--entrypoint /bin/sh",
        "yes | vdirsyncer discover && vdirsyncer sync",
    ):
        assert needle in vdirsyncer, needle
    vconfig = _text(f"{MATERIA}/vdirsyncer.conf")
    for needle in (
        'url = "https://caldav.fastmail.com/dav/"',
        'collections = ["from a"]',
        "read_only = true",
        'password.fetch = ["command", "cat", "/run/secrets/fastmail-calendar-password"]',
        'path = "/calendar"',
    ):
        assert needle in vconfig, needle

    finance = _text(f"{MATERIA}/finance.service")
    for needle in (
        "ExecStart=/var/lib/materia/scripts/collectors-finance.sh",
        "docker.io/dastapov/hledger:2.0",
        "hledger -f /data/finance.journal check",
        "--network none",
        "--volume /srv/finance:/data:ro",
        "zfs-ready@raw-finance.service",
    ):
        assert needle in finance, needle
    assert _text(f"{MATERIA}/finance.timer").count("06:30:00 America/New_York") == 1

    ffs = _text(f"{MATERIA}/ffsclient-history.service")
    for needle in (
        "Requires=zfs-ready@raw-history.service zfs-ready@state.service "
        "agent-gateway-network.service",
        "ghcr.io/smores56/homelab/ffsclient:latest",
        "ConditionPathExists=/var/lib/state/collectors/ffs/session.secret",
        "--network agent-gateway.network:ip=10.89.75.5",
        "--env HTTPS_PROXY=http://10.89.75.4:18012",
        "--env HTTP_PROXY=http://10.89.75.4:18012",
        "--volume /var/lib/state/collectors/ffs:/state:z",
        "--volume /srv/history:/history:z",
        "list history --decoded --format json --minimized-json --sessionfile "
        "/state/session.secret -o /history/history.json",
    ):
        assert needle in ffs, needle
    assert "--network collectors" not in ffs
    assert "*-*-* *:00/15:00" in _text(f"{MATERIA}/ffsclient-history.timer")

    beets = _text(f"{MATERIA}/beets-import.service")
    for needle in (
        "docker.io/linuxserver/beets:2.15.0",
        "After=zfs-ready@raw-music.service zfs-ready@state.service navidrome.service",
        "--entrypoint /lsiopy/bin/beet",
        "import -q /music",
        "--volume /srv/music:/music:z",
        "--volume /var/lib/state/collectors/beets:/config:z",
        "--volume /var/lib/materia/components/collectors/beets.yaml:/config/config.yaml:ro,z",
    ):
        assert needle in beets, needle
    beets_yaml = _text(f"{MATERIA}/beets.yaml")
    assert "directory: /music" in beets_yaml
    assert "library: /state/library.db" in beets_yaml


def test_finance_fixture_writes_provider_raw_and_balanced_journal(tmp_path: Path) -> None:
    accountset = {
        "accounts": [
            {
                "id": "acct-1",
                "name": "Checking",
                "currency": "USD",
                "transactions": [
                    {
                        "id": "t-cleared",
                        "posted": 1767225600,
                        "amount": "-12.50",
                        "description": "Cafe",
                        "pending": False,
                    },
                    {
                        "id": "t-pending",
                        "posted": 1767312000,
                        "amount": "100.00",
                        "description": "Pay",
                        "pending": True,
                    },
                    {
                        "id": "t-undated",
                        "amount": "1.00",
                        "description": "Unknown",
                        "pending": False,
                    },
                ],
            },
            {
                "id": "acct-2",
                "name": "Savings",
                "currency": "USD",
                "transactions": [
                    {
                        "id": "t-savings",
                        "posted": 1767225600,
                        "amount": "5.25",
                        "description": "Interest",
                        "pending": False,
                    }
                ],
            },
        ]
    }
    finance, accounts, completed = _run_finance(tmp_path, accountset)
    assert completed.returncode == 0, completed.stderr
    summary = json.loads(completed.stdout)
    assert summary == {
        "accounts": 2,
        "journal_changed": True,
        "skipped": 1,
        "transactions": 4,
    }
    assert accounts.read_text(encoding="utf-8") == '{"acct-1": "assets:bank:checking"}\n'
    provider = json.loads((finance / "provider.json").read_text(encoding="utf-8"))
    assert provider == accountset
    transactions = json.loads((finance / "transactions.json").read_text(encoding="utf-8"))
    assert len(transactions) == 4
    assert [row["account"] for row in transactions] == [
        "assets:bank:checking",
        "assets:unknown:acct-2",
        "assets:bank:checking",
        "assets:bank:checking",
    ]
    journal = (finance / "finance.journal").read_text(encoding="utf-8")
    for needle in (
        "account assets:bank:checking",
        "account assets:unknown:acct-2",
        "account expenses:unknown",
        "2026-01-01 * Cafe",
        "2026-01-02 ! Pay",
    ):
        assert needle in journal, needle
    for pattern in (
        r"^    assets:bank:checking\s+-12\.50 USD$",
        r"^    expenses:unknown\s+12\.50 USD$",
        r"^    assets:bank:checking\s+100\.00 USD$",
        r"^    expenses:unknown\s+-100\.00 USD$",
    ):
        assert re.search(pattern, journal, re.MULTILINE), pattern
    assert "Unknown" not in journal
    csv_text = (finance / "transactions.csv").read_text(encoding="utf-8")
    assert (
        "date,status,account_id,account,transaction_id,amount,currency,description,pending"
        in csv_text
    )
    assert "t-pending" in csv_text and "true" in csv_text

    # An unchanged second pass leaves the journal inode and bytes alone.
    before = (finance / "finance.journal").stat()
    country = tmp_path / "accountset.json"
    completed = subprocess.run(
        ["bash", str(REPO / SCRIPT)],
        cwd=REPO,
        env={
            **os.environ,
            "FINANCE_DIR": str(finance),
            "FINANCE_ACCOUNTS": str(accounts),
            "FINANCE_ACCOUNTS_TEMPLATE": str(tmp_path / "missing-template.json"),
            "FINANCE_ACCOUNTSET": str(country),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["journal_changed"] is False
    assert (finance / "finance.journal").stat().st_ino == before.st_ino


def test_finance_refuses_provider_errors_and_bad_mapping(tmp_path: Path) -> None:
    accountset = {
        "errlist": ["provider failed"],
        "accounts": [{"id": "acct-1", "transactions": []}],
    }
    finance, _, completed = _run_finance(tmp_path, accountset)
    assert completed.returncode == 3
    assert "provider failed" in completed.stderr
    assert not (finance / "provider.json").exists()

    bad = Path(tmp_path / "bad-mapping")
    bad.mkdir()
    accounts = bad / "accounts.json"
    accounts.write_text('{"acct-1": "-assets:bad"}\n', encoding="utf-8")
    completed = subprocess.run(
        ["bash", str(REPO / SCRIPT)],
        cwd=REPO,
        env={
            **os.environ,
            "FINANCE_DIR": str(tmp_path / "unused"),
            "FINANCE_ACCOUNTS": str(accounts),
            "FINANCE_ACCOUNTS_TEMPLATE": str(tmp_path / "missing-template.json"),
            "FINANCE_ACCOUNTSET": str(tmp_path / "accountset.json"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 3
    assert "starts with '-'" in completed.stderr


def test_ffsclient_image_is_pinned_catalogued_and_published() -> None:
    containerfile = _text("units/ffsclient/image/Containerfile")
    pins = dict(
        line.split("=", 1)
        for line in _text("units/platform/state/pins.env").splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert f"ARG FFS_CLIENT_VERSION={pins['FFS_CLIENT_VERSION']}" in containerfile
    assert f"ARG FFS_CLIENT_SHA256={pins['FFS_CLIENT_SHA256']}" in containerfile
    assert "ffsclient_linux-amd64-static" in containerfile
    assert "sha256sum -c -" in containerfile
    assert "apk add ca-certificates curl tzdata" in containerfile
    assert "COPY --from=build /usr/share/zoneinfo /usr/share/zoneinfo" in containerfile
    assert "FROM scratch" in containerfile
    assert "USER 1000:1000" in containerfile
    assert "ffsclient|built:units/ffsclient/image/Containerfile" in APP_IMAGES
    assert app_image_ref("ffsclient") == "ghcr.io/smores56/homelab/ffsclient:latest"
    assert "ffsclient" in PUBLISH_PLAN_ORDER
    assert (REPO / "units/ffsclient/unit.toml").read_text(encoding="utf-8") == (
        'kind = "image"\nscope = "machine"\n'
    )
    policy = json.loads(_text("units/platform/state/containers/policy.json"))
    assert policy["default"] == [{"type": "insecureAcceptAnything"}]
