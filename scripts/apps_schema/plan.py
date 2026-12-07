"""The plan document: stable ports, project ids and MCS levels."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

#: Where a rendered unit and the verify pass look for the marker and the
#: tenant's internal network; both are compiled into more than one module.
MARKER = "# Rendered from apps/"
INTERNAL_NETWORK = "apps"

DATA_ROOT = Path("/var/lib/state/apps")
QUOTA_DEFAULT = "1G"
PROJECT_MIN = 1
PROJECT_MAX = 2**32 - 1
LOOPBACK_BASE = 20000
LOOPBACK_SPAN = 10000
#: The tenant network for `egress = "none"`. A `none` network would give the
#: app nothing to bind, and no-egress apps still need a listener for Serve, so
#: they get an internal network: nothing routes out of it, and the root-owned
#: ingress proxy reaches the app from inside its namespace.
#: First line of everything this renderer writes, so it can tell its own output
#: from a foreign unit in the target directory.


def stable_ports(names: list[str]) -> dict[str, int]:
    """One loopback port per app, stable while other apps come and go.

    The name is hashed rather than indexed, so adding or removing an unrelated
    app does not move a port except when a new name's start collides with an
    existing one; the probe then walks in sorted-name order, so the result
    stays deterministic and the plan is regenerated in one pass.
    """
    taken: set[int] = set()
    ports: dict[str, int] = {}
    for name in sorted(names):
        start = int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:4], "big")
        for step in range(LOOPBACK_SPAN):
            candidate = LOOPBACK_BASE + (start + step) % LOOPBACK_SPAN
            if candidate not in taken:
                taken.add(candidate)
                ports[name] = candidate
                break
        else:
            raise RuntimeError("the loopback port range is exhausted")
    return ports


def project_ids(names: list[str]) -> dict[str, int]:
    """One ZFS project id per app, stable while other apps come and go.

    Quota accounting lives on the project id, so it should not move when an
    unrelated app appears or disappears. The hash starts the search, which
    makes that true except when a new name's start collides with an existing
    one; the probe then walks in sorted-name order for determinism, and the
    quota applier refuses to reuse an id that is still stamped on data.
    """
    used: set[int] = set()
    ids: dict[str, int] = {}
    for name in sorted(names):
        start = int.from_bytes(
            hashlib.sha256(b"project:" + name.encode("utf-8")).digest()[:4], "big"
        )
        for step in range(PROJECT_MAX):
            candidate = PROJECT_MIN + (start + step) % (PROJECT_MAX - PROJECT_MIN + 1)
            if candidate not in used:
                used.add(candidate)
                ids[name] = candidate
                break
        else:
            raise RuntimeError("the project id range is exhausted")
    return ids


def mcs_levels(names: list[str]) -> dict[str, tuple[int, int]]:
    """Two SELinux MCS categories per app, distinct and stable.

    Distinct matters: two apps sharing a pair could read each other's files
    under the same UID. The hash starts the search so nothing moves when an
    unrelated app appears, and the probe runs in sorted-name order.
    """
    used: set[tuple[int, int]] = set()
    levels: dict[str, tuple[int, int]] = {}
    for name in sorted(names):
        digest = hashlib.sha256(b"mcs:" + name.encode("utf-8")).digest()
        first0 = 1 + int.from_bytes(digest[:2], "big") % 512
        second0 = 1 + int.from_bytes(digest[2:4], "big") % 512
        for offset in range(512 * 512):
            first = 1 + (first0 - 1 + offset // 512) % 512
            second = 1 + (second0 - 1 + offset % 512) % 512
            if first != second and (first, second) not in used:
                used.add((first, second))
                levels[name] = (first, second)
                break
        else:
            raise RuntimeError("the MCS category range is exhausted")
    return levels


def render_plan(
    name: str, data: dict[str, Any], loopback: int, level: tuple[int, int], project: int
) -> dict[str, Any]:
    first, second = level
    secrets = sorted(data.get("secrets", []))
    return {
        "basePath": f"/apps/{name}",
        "containerPort": data["port"],
        "dataPath": str(DATA_ROOT / name),
        "egress": data["egress"],
        "image": data["image"],
        "loopbackPort": loopback,
        "mcs": f"s0:c{first},c{second}",
        "network": network_for(data["egress"]),
        "projectId": project,
        "quota": data.get("quota", QUOTA_DEFAULT),
        "secretNames": {secret: f"app-{name}-{secret}" for secret in secrets},
        "unitName": f"{name}.container",
    }


def network_for(egress: str) -> str:
    """The podman network the container joins, as the plan records it."""
    return "pasta" if egress == "internet" else INTERNAL_NETWORK


def quadlet_network(egress: str) -> str:
    """The value a rendered unit uses for `Network=`.

    Quadlet links a container to a Quadlet network only when the reference
    ends in `.network`; a bare name is looked up as an already-existing podman
    network, so the unit that creates it is never pulled in and the container
    fails with "network not found". `NetworkName=` in the `.network` unit keeps
    the network itself named `INTERNAL_NETWORK`, which is what `plan.json`
    records and what the deploy expects to find.
    """
    return network_for(egress) if egress == "internet" else f"{INTERNAL_NETWORK}.network"
