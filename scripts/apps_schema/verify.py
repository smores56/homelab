"""Re-validate a rendered plan and recognise rendered files."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .plan import (
    DATA_ROOT,
    INTERNAL_NETWORK,
    LOOPBACK_BASE,
    LOOPBACK_SPAN,
    MARKER,
)
from .validate import (
    APP_NAME,
    IMAGE_REF,
    QUOTA,
    QUOTA_CEILING,
    quota_bytes,
)


def verify_plan(plan: Path) -> list[str]:
    """Re-validate a rendered plan, independently of how it was produced.

    The plan is root-owned and every consumer acts on it, so each of them runs
    this against the file it is about to trust: a foreign path, a port outside
    the platform range, a duplicate project id, a quota above the ceiling, or a
    non-object entry must fail closed. Prints one problem per line.
    """
    problems: list[str] = []

    def add(message: str) -> None:
        problems.append(f"{plan}: {message}")

    try:
        data = json.loads(plan.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        add(f"not readable as JSON: {exc}")
        return problems
    if not isinstance(data, dict):
        add("not a JSON object")
        return problems
    apps = data.get("apps")
    if not isinstance(apps, dict):
        add("has no apps object")
        return problems

    projects: dict[int, str] = {}
    for name in sorted(apps):
        where = f"apps.{name}"
        entry = apps[name]
        if not isinstance(entry, dict):
            add(f"{where} is not an object")
            continue
        if not APP_NAME.fullmatch(name):
            add(f"{where} is not a valid app name")
        base = entry.get("basePath")
        if base != f"/apps/{name}":
            add(f"{where}.basePath is {base!r}, want /apps/{name}")
        port = entry.get("loopbackPort")
        if isinstance(port, bool) or not isinstance(port, int):
            add(f"{where}.loopbackPort is not an integer: {port!r}")
        elif not LOOPBACK_BASE <= port < LOOPBACK_BASE + LOOPBACK_SPAN:
            add(
                f"{where}.loopbackPort {port} is outside {LOOPBACK_BASE}-{LOOPBACK_BASE + LOOPBACK_SPAN - 1}"
            )
        project = entry.get("projectId")
        if isinstance(project, bool) or not isinstance(project, int):
            add(f"{where}.projectId is not an integer: {project!r}")
        elif not 1 <= project <= 2**32 - 1:
            add(f"{where}.projectId {project} is out of range")
        elif project in projects:
            add(f"{where}.projectId {project} is also used by {projects[project]}")
        else:
            projects[project] = name
        quota = entry.get("quota")
        if not isinstance(quota, str) or not QUOTA.fullmatch(quota):
            add(f"{where}.quota is not a quota: {quota!r}")
        else:
            size = quota_bytes(quota)
            ceiling = quota_bytes(QUOTA_CEILING)
            if size is None or size <= 0:
                add(f"{where}.quota is not a positive size: {quota!r}")
            elif ceiling is not None and size > ceiling:
                add(f"{where}.quota {quota} exceeds the platform ceiling {QUOTA_CEILING}")
        image = entry.get("image")
        if not isinstance(image, str) or not IMAGE_REF.fullmatch(image):
            add(f"{where}.image is not a tagged reference: {image!r}")
        data_path = entry.get("dataPath")
        if data_path != str(DATA_ROOT / name):
            add(f"{where}.dataPath is {data_path!r}, want {DATA_ROOT / name}")
        network = entry.get("network")
        if network not in {"pasta", INTERNAL_NETWORK}:
            add(f"{where}.network is not a tenant network: {network!r}")
        mcs = entry.get("mcs")
        if not isinstance(mcs, str) or not re.fullmatch(r"s0:c[0-9]+,c[0-9]+", mcs):
            add(f"{where}.mcs is not an MCS level: {mcs!r}")
        secrets = entry.get("secretNames")
        if not isinstance(secrets, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in secrets.items()
        ):
            add(f"{where}.secretNames is not a name map")
        unit = entry.get("unitName")
        if unit != f"{name}.container":
            add(f"{where}.unitName is {unit!r}, want {name}.container")
    return problems


def is_rendered(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8") as handle:
            return handle.readline().startswith(MARKER)
    except OSError, ValueError:
        return False


def owned(path: Path) -> bool:
    """A file this renderer wrote: a managed suffix with the rendered marker."""
    return path.suffix in {".container", ".network"} and is_rendered(path)
