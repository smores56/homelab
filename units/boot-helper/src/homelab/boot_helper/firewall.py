"""Runtime firewall helpers for the edge host.

The rootfs ships tiny POSIX shims at /usr/libexec/firewall-bind,
/usr/libexec/firewall-prejoin and /usr/libexec/firewall-zones; those shims exec
this module through the installed workspace venv. The zone table, the default
zone, the NetworkManager binding and the pre-join ssh window live here so they
can be tested without a live firewalld.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

DEFAULT_ZONE = "drop"
PUBLIC_ZONE = "public"
TAILSCALE_ZONE = "tailscale"
SKIP_INTERFACE_PREFIXES = ("tailscale", "veth", "podman", "docker", "cni", "br-")
CommandRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


class FirewallError(Exception):
    """A firewall step that cannot leave the host in the requested state."""


class FirewallRuntime:
    """The side effects of one firewall helper invocation."""

    def __init__(
        self,
        *,
        prog: str = "firewall",
        runner: CommandRunner | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        net_dir: Path = Path("/sys/class/net"),
        zones_dir: Path = Path("/usr/share/homelab/firewalld/zones"),
        target_zones_dir: Path = Path("/etc/firewalld/zones"),
        firewall_conf: Path = Path("/etc/firewalld/firewalld.conf"),
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self.prog = prog
        self.runner = runner
        self.sleeper = sleeper
        self.net_dir = net_dir
        self.zones_dir = zones_dir
        self.target_zones_dir = target_zones_dir
        self.firewall_conf = firewall_conf
        self.stdout = sys.stdout if stdout is None else stdout
        self.stderr = sys.stderr if stderr is None else stderr

    def say(self, message: str) -> None:
        print(f"{self.prog}: {message}", file=self.stdout)

    def warn(self, message: str) -> None:
        print(f"{self.prog}: {message}", file=self.stderr)

    def run(
        self, argv: Sequence[str], *, capture: bool = False
    ) -> subprocess.CompletedProcess[str]:
        if self.runner is not None:
            return self.runner(list(argv))
        return subprocess.run(
            list(argv),
            check=False,
            text=True,
            capture_output=capture,
        )

    def bind_interface(self, zone: str, iface: str, firewall_cmd: str = "firewall-cmd") -> None:
        query = self.run(
            [firewall_cmd, f"--zone={zone}", f"--query-interface={iface}"],
            capture=True,
        )
        if query.returncode == 0:
            return
        added = self.run(
            [firewall_cmd, f"--zone={zone}", f"--add-interface={iface}"],
            capture=True,
        )
        if added.returncode != 0:
            raise FirewallError(f"cannot bind {iface} to the {zone} zone")

    def bind_public(self, *, nmcli: str = "nmcli", firewall_cmd: str = "firewall-cmd") -> None:
        connections = self.run(
            [nmcli, "-t", "-f", "UUID,TYPE", "connection", "show"],
            capture=True,
        )
        for line in (connections.stdout or "").splitlines():
            fields = line.split(":")
            if len(fields) < 2 or fields[1] != "802-3-ethernet":
                continue
            modified = self.run(
                [nmcli, "connection", "modify", fields[0], "connection.zone", PUBLIC_ZONE]
            )
            if modified.returncode != 0:
                raise FirewallError(f"cannot set connection.zone {PUBLIC_ZONE} on {fields[0]}")

        devices = self.run(
            [nmcli, "-t", "-f", "DEVICE,TYPE", "device", "status"],
            capture=True,
        )
        for line in (devices.stdout or "").splitlines():
            fields = line.split(":")
            if len(fields) < 2 or fields[1] != "ethernet":
                continue
            self.run([nmcli, "device", "reapply", fields[0]])

        reloaded = self.run([firewall_cmd, "--reload"], capture=True)
        if reloaded.returncode != 0:
            raise FirewallError("firewall-cmd --reload failed")

        if self.net_dir.is_dir():
            for path in sorted(self.net_dir.iterdir(), key=lambda item: item.name):
                iface = path.name
                if iface == "lo" or iface.startswith(SKIP_INTERFACE_PREFIXES):
                    continue
                self.bind_interface(PUBLIC_ZONE, iface, firewall_cmd)

    def bind_tailscale(self, *, firewall_cmd: str = "firewall-cmd") -> None:
        tailscale0 = self.net_dir / "tailscale0"
        for _ in range(60):
            if tailscale0.exists():
                break
            self.sleeper(2)
        if not tailscale0.exists():
            raise FirewallError("tailscale0 did not appear within 120s; the tailnet is not up")
        self.bind_interface(TAILSCALE_ZONE, "tailscale0", firewall_cmd)

    def prejoin(
        self,
        *,
        zone: str = PUBLIC_ZONE,
        marker: Path = Path("/var/lib/homelab/tailscale-enrolled"),
        firewall_cmd: str = "firewall-cmd",
    ) -> None:
        def ssh_open() -> bool:
            probe = self.run(
                [firewall_cmd, f"--zone={zone}", "--query-service=ssh"],
                capture=True,
            )
            return probe.returncode == 0

        if marker.exists():
            if ssh_open():
                removed = self.run(
                    [firewall_cmd, f"--zone={zone}", "--remove-service=ssh"],
                    capture=True,
                )
                if removed.returncode != 0:
                    raise FirewallError(
                        f"the tailnet is up but ssh stays open on {zone}; "
                        "the box is reachable from the internet"
                    )
                self.say("closed the public ssh window: this host has joined the tailnet")
            else:
                self.say("public ssh is closed and this host has joined the tailnet")
            return

        if not ssh_open():
            added = self.run(
                [firewall_cmd, f"--zone={zone}", "--add-service=ssh"],
                capture=True,
            )
            if added.returncode != 0:
                raise FirewallError(
                    f"cannot open ssh on {zone}; a host that cannot join the tailnet "
                    "has no other way in"
                )
        self.warn(
            "public ssh is open until the tailnet join succeeds: this host has no "
            f"{marker} yet. The next boot after the join removes it."
        )

    def install_zones(self) -> None:
        for zone in (PUBLIC_ZONE, TAILSCALE_ZONE):
            source = self.zones_dir / f"{zone}.xml"
            if not source.is_file():
                raise FirewallError(f"the shipped {zone} zone is missing at {source}")
            destination = self.target_zones_dir / f"{zone}.xml"
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            shutil.copyfile(source, destination)
            os.chmod(destination, 0o644)

        self.firewall_conf.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        existed = self.firewall_conf.is_file()
        text = self.firewall_conf.read_text(encoding="utf-8") if existed else ""
        if re.search(r"(?m)^DefaultZone=", text):
            updated = re.sub(
                r"(?m)^DefaultZone=.*$",
                f"DefaultZone={DEFAULT_ZONE}",
                text,
            )
        else:
            separator = "" if not text or text.endswith("\n") else "\n"
            updated = f"{text}{separator}DefaultZone={DEFAULT_ZONE}\n"
        self.firewall_conf.write_text(updated, encoding="utf-8")
        if not existed:
            os.chmod(self.firewall_conf, 0o644)


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: firewall bind public|tailscale | prejoin | zones", file=sys.stderr)
        return 2
    command, rest = args[0], args[1:]

    if command == "bind":
        mode = rest[0] if rest else ""
        runtime = FirewallRuntime(prog="firewall-bind")
        try:
            if mode == "public":
                runtime.bind_public(firewall_cmd=_env("FIREWALL_CMD", "firewall-cmd"))
                return 0
            if mode == "tailscale":
                runtime.bind_tailscale(firewall_cmd=_env("FIREWALL_CMD", "firewall-cmd"))
                return 0
        except (FirewallError, OSError) as exc:
            runtime.warn(str(exc))
            return 1
        print(f"usage: {runtime.prog} public|tailscale", file=sys.stderr)
        return 2

    if command == "prejoin":
        runtime = FirewallRuntime(prog="firewall-prejoin")
        try:
            runtime.prejoin(
                zone=_env("EDGE_PUBLIC_ZONE", PUBLIC_ZONE),
                marker=Path(_env("EDGE_ENROLLED_MARKER", "/var/lib/homelab/tailscale-enrolled")),
                firewall_cmd=_env("FIREWALL_CMD", "firewall-cmd"),
            )
        except (FirewallError, OSError) as exc:
            runtime.warn(str(exc))
            return 1
        return 0

    if command == "zones":
        runtime = FirewallRuntime(prog="firewall-zones")
        try:
            runtime.install_zones()
        except (FirewallError, OSError) as exc:
            runtime.warn(str(exc))
            return 1
        return 0

    print("usage: firewall bind public|tailscale | prejoin | zones", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
