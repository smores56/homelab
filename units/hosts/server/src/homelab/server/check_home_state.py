"""Home-state assertions (ported from home-state.sh)."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from homelab.tooling.home_layout import home

from .check import Context, Report

ROOTFS = "units/hosts/server/state/rootfs"


def _du_bytes(path: Path) -> int | None:
    try:
        completed = subprocess.run(
            ["du", "-sb", "--", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    return int(completed.stdout.split()[0])


def run(ctx: Context, report: Report) -> None:
    home_root = os.environ.get("HOME_STATE_ROOT", home("smores"))
    units_dir_text = os.environ.get("HOME_STATE_UNITS_DIR", f"{ROOTFS}/usr/lib/systemd/user")
    units_dir = Path(units_dir_text)
    if not units_dir.is_absolute():
        units_dir = ctx.root / units_dir
    for path in ctx.storage_lines("home_state_sources"):
        refusal = ctx.storage_layout("home_state_refusal", path)
        if refusal:
            report.fail(f"home_state names {path}, which is {refusal}")
            continue
        capture = ctx.storage_layout("home_state_capture_for", path)
        if capture.startswith("/var/lib/state/home/"):
            report.ok(f"home_state captures {path} under the state root")
        else:
            report.fail(f"home_state captures {path} outside /var/lib/state/home")
        candidate = Path(path)
        if not candidate.exists():
            continue
        size = _du_bytes(candidate)
        if size is None:
            continue
        finding = ctx.storage_layout("home_state_finding", path, str(size))
        if finding:
            report.fail(finding)
        else:
            bound = ctx.storage_layout("home_state_bound_for", path)
            report.ok(f"{path} is within its {bound} bound")
    for unit in sorted(units_dir.glob("*.service")):
        try:
            lines = unit.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        display = (
            f"{units_dir_text.rstrip('/')}/{unit.name}"
            if not Path(units_dir_text).is_absolute()
            else str(unit)
        )
        for line in lines:
            match = re.match(r"^Environment=XDG_(?:CACHE|DATA)_HOME=(.*)$", line)
            if not match:
                continue
            root = match.group(1).replace("%h", home_root)
            covered = ctx.tooling("storage-layout", "home_state_covered_by", root).returncode == 0
            if covered:
                report.ok(f"{display}: {root} has a declared home_state path")
            else:
                finding = ctx.storage_layout("home_state_finding", root)
                report.fail(finding or f"{display}: {root} has no declared home_state path")
