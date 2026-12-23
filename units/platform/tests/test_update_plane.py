"""The shared Podman auto-update timer drop-in is wired into every bootc host."""

from __future__ import annotations

import re
from pathlib import Path

DROPIN = "units/platform/state/systemd/podman-auto-update.timer.d/10-schedule.conf"
DESTINATION = "/usr/lib/systemd/system/podman-auto-update.timer.d/10-schedule.conf"


def test_podman_auto_update_timer_dropin_cadence(repo_root: Path) -> None:
    rows = [
        line.strip()
        for line in (repo_root / DROPIN).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert rows == [
        "[Timer]",
        "OnCalendar=",
        "OnCalendar=*:0/15",
    ]


def test_every_bootc_host_ships_and_enables_podman_auto_update_timer(
    repo_root: Path,
) -> None:
    for host in ("server", "edge", "laptop"):
        containerfile = (repo_root / f"units/hosts/{host}/image/Containerfile").read_text(
            encoding="utf-8"
        )
        assert f"COPY {DROPIN} {DESTINATION}" in containerfile, host
        assert re.search(r"^[ \t]+podman-auto-update\.timer \\$", containerfile, re.MULTILINE), host
