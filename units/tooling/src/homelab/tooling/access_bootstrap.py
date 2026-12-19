"""Open SSH on the wired interfaces until the tailnet is enrolled.

The zone is set on the NetworkManager connection, not on the interface:
NM re-asserts its own zone on every activation, so a firewalld-only binding
is reset and the box becomes unreachable. The bootstrap zone permits ssh and
nothing else; access-lockdown reverses this after enrollment.
"""

from __future__ import annotations

from ._common import run


def command(argv: list[str]) -> int:
    del argv
    listed = run(
        ["nmcli", "-t", "-f", "UUID,TYPE", "connection", "show"],
        capture=True,
    )
    if listed.returncode != 0:
        return listed.returncode
    for line in (listed.stdout or "").splitlines():
        fields = line.split(":")
        if len(fields) >= 2 and fields[1] == "802-3-ethernet" and fields[0]:
            modified = run(
                ["nmcli", "connection", "modify", fields[0], "connection.zone", "bootstrap"],
                capture=False,
            )
            if modified.returncode != 0:
                return modified.returncode

    devices = run(["nmcli", "-t", "-f", "DEVICE,TYPE", "device", "status"], capture=True)
    for line in (devices.stdout or "").splitlines():
        fields = line.split(":")
        if len(fields) < 2 or fields[1] != "ethernet" or not fields[0]:
            continue
        run(["nmcli", "device", "reapply", fields[0]], capture=False)

    reloaded = run(["firewall-cmd", "--reload"], capture=False)
    if reloaded.returncode != 0:
        return reloaded.returncode
    print("access-bootstrap: wired interfaces in the bootstrap zone until enrollment")
    return 0


COMMANDS = {"access-bootstrap": command}
