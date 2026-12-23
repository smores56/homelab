#!/usr/bin/env python3
"""Static checks for the public edge image and its unit tree.

    python3 -m homelab.edge.check [--root DIR] [--lint|--no-lint]

The image is the edge's whole configuration, so the invariants an on-box verify
proves at runtime are asserted here against the tree the image ships: the
state rootfs, the Containerfile that copies it, the pins it builds from, the
Materia gateway component content it relies on, and the platform facts it reads.
The checks are stdlib-only so CI's system Python can run them; `--lint` runs
`bootc container lint` when the checker is inside the built image.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from homelab.edge.unit_paths import unit_paths_check
from homelab.tooling.modules import render_host_text


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _lines(path: Path) -> list[str]:
    return _read(path).splitlines()


def _contains(path: Path, needle: str) -> bool:
    return needle in _read(path)


def _has_line(path: Path, expected: str) -> bool:
    return any(line == expected for line in _lines(path))


def _has_regex(path: Path, pattern: str, flags: int = re.MULTILINE) -> bool:
    return re.search(pattern, _read(path), flags) is not None


def _count_regex(path: Path, pattern: str) -> int:
    return sum(1 for line in _lines(path) if re.search(pattern, line))


def _load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in _lines(path):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        value = re.sub(
            r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)",
            lambda match: values.get(match.group(1) or match.group(2), ""),
            value,
        )
        values[key] = value
    return values


def _block(text: str, name: str) -> str:
    lines = text.splitlines()
    start = re.compile(rf"^{re.escape(name)} \{{")
    collected: list[str] = []
    inside = False
    for line in lines:
        if not inside:
            if start.match(line):
                inside = True
                collected.append(line)
            continue
        collected.append(line)
        if line.startswith("}"):
            break
    return "\n".join(collected)


class EdgeCheck:
    def __init__(
        self,
        repo: Path,
        *,
        root: Path | None = None,
        lint: str = "auto",
        emitter: Callable[[str], None] = print,
    ) -> None:
        self.repo = repo.resolve()
        self.module_dir = Path(__file__).resolve().parent
        self._containerfile_temp = tempfile.NamedTemporaryFile(
            prefix="edge-containerfile.", suffix=".Containerfile", delete=False
        )
        self._containerfile_temp.close()
        self._containerfile_path = Path(self._containerfile_temp.name)
        self.doctrine = (self.repo / "units/hosts/edge/image/modules.txt").is_file()
        try:
            self._containerfile_text = render_host_text(self.repo, "edge")
            self._containerfile_path.write_text(self._containerfile_text, encoding="utf-8")
            self.doctrine = True
        except Exception:
            old = self.repo / "units/hosts/edge/image/Containerfile"
            if old.is_file():
                self._containerfile_text = _read(old)
                self._containerfile_path.write_text(self._containerfile_text, encoding="utf-8")
                self.doctrine = True
            else:
                self._containerfile_text = ""
        default_root = self.repo / "units/hosts/edge/state/rootfs"
        if root is None:
            self.root = default_root if default_root.is_dir() else Path("/")
        else:
            self.root = root.resolve()
        self.lint = lint
        self.emit = emitter
        self.ran = 0
        self.failed = 0
        self._temp_dir: Path | None = None

        self.component = self.repo / "units/materia/state/components/gateway"
        self.caddyfile = self.component / "Caddyfile"
        self.caddy_unit = self.component / "caddy.container"
        self.recovery_unit = self.component / "recovery.container"
        self.recovery_image = self.repo / "units/recovery/image/Containerfile"
        self.recovery_entrypoint = self.repo / "units/recovery/image/entrypoint.py"
        self.zones = self.root / "usr/share/homelab/firewalld/zones"
        self.public_zone = self.zones / "public.xml"
        self.tailscale_zone = self.zones / "tailscale.xml"
        self.zones_helper = self.root / "usr/libexec/firewall-zones"
        self.sshd_dropin = self.root / "etc/ssh/sshd_config.d/05-edge-hardening.conf"
        self.rootfs = self.repo / "units/hosts/edge/state/rootfs"
        self.containerfile = self._containerfile_path
        self.pins = self.repo / "units/platform/state/pins.env"
        self.build_program = self.repo / "units/tooling/src/homelab/tooling/images.py"
        self.publish_workflow = self.repo / ".github/workflows/publish-bootc.yml"
        self.gateway_service = self.repo / "units/hosts/edge/state/systemd/gateway-update.service"
        self.gateway_timer = self.repo / "units/hosts/edge/state/systemd/gateway-update.timer"
        self.plane_units = self.root / "usr/lib/systemd/system"
        self.plane_render: Path | None = None

    # --- output -----------------------------------------------------------

    def ok(self, name: str) -> None:
        self.emit(f"ok   {name}")

    def bad(self, name: str) -> None:
        self.failed += 1
        self.emit(f"FAIL {name}")

    def note(self, message: str) -> None:
        self.emit(f"skip {message}")

    def check(self, name: str, predicate: Callable[[], bool]) -> None:
        self.ran += 1
        try:
            passed = bool(predicate())
        except Exception:
            passed = False
        if passed:
            self.ok(name)
        else:
            self.bad(name)

    def check_build(self, name: str, predicate: Callable[[], bool]) -> None:
        if not self.doctrine:
            self.note(f"{name} (build-side: no repository checkout at {self.repo})")
            return
        self.check(name, predicate)

    # --- preparation ------------------------------------------------------

    def _prepare_plane(self) -> None:
        rootfs = (self.repo / "units/hosts/edge/state/rootfs").resolve()
        if not self.doctrine or self.root != rootfs:
            return
        if (self.plane_units / "image-update.service").is_file():
            return
        renderer = self.repo / "units/platform/src/homelab/platform/render_units.py"
        facts = self.repo / "units/platform/state/hosts.d/edge.env"
        templates = self.repo / "units/platform/state/systemd/units"
        temp = Path(tempfile.mkdtemp(prefix="edge-check-plane."))
        self._temp_dir = temp
        proc = subprocess.run(
            [
                sys.executable,
                str(renderer),
                "--facts",
                str(facts),
                "--templates",
                str(templates),
                "--out",
                str(temp),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            self.plane_units = temp
            self.plane_render = temp
        else:
            self.bad("the boot plane renders")

    def _cleanup(self) -> None:
        if self._temp_dir is not None:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            self._temp_dir = None
        try:
            self._containerfile_path.unlink(missing_ok=True)
        except OSError:
            pass

    # --- Caddy: the whole of what the edge serves -------------------------

    def caddyfile_validated(self) -> bool:
        if not _has_line(
            self.caddy_unit,
            "Exec=caddy run --config /etc/caddy/Caddyfile --adapter caddyfile --envfile /etc/caddy/site.env",
        ):
            return False
        if not self.doctrine:
            return True
        script = _read(self.component / "caddy-apply.sh")
        checks = (
            "config=${CADDY_CONFIG:-/var/lib/materia/components/gateway/Caddyfile}",
            '"$podman" run --rm --network=none',
            "--security-opt label=disable",
            "--entrypoint /usr/bin/caddy",
            '"$caddy_image" validate --config "$config" --adapter caddyfile --envfile "$env_file"',
            '"$systemctl_bin" restart caddy.service',
        )
        if any(needle not in script for needle in checks):
            return False
        if not _contains(
            self.component / "caddy-apply.service",
            "ExecStart=/bin/bash /var/lib/materia/scripts/caddy-apply.sh",
        ):
            return False
        return _contains(
            self.gateway_service,
            "ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete",
        )

    def caddy_container_contract(self) -> bool:
        required = (
            "Image=docker.io/library/caddy:2",
            "AutoUpdate=registry",
            "ContainerName=caddy",
            "Network=host",
            "User=1000:1000",
            "AddCapability=NET_BIND_SERVICE",
            "DropCapability=ALL",
            "Exec=caddy run --config /etc/caddy/Caddyfile --adapter caddyfile --envfile /etc/caddy/site.env",
            "ConditionPathExists=/etc/caddy/site.env",
            "Volume=/var/lib/materia/components/gateway/Caddyfile:/etc/caddy/Caddyfile:ro,z",
            "Volume=/var/lib/materia/components/gateway/site:/var/lib/materia/components/gateway/site:ro,z",
            "Volume=/etc/caddy/site.env:/etc/caddy/site.env:ro,z",
            "Volume=/var/lib/caddy:/var/lib/caddy:rw,z",
            "ReadOnly=true",
            "NoNewPrivileges=true",
            "Restart=on-failure",
        )
        if any(not _has_line(self.caddy_unit, line) for line in required):
            return False
        if not self.doctrine:
            return True
        return not _contains(self.caddy_unit, "PublishPort=")

    def pq_certificates(self) -> bool:
        text = _read(self.caddyfile)
        return (
            len(re.findall(r"(?m)^[ \t]*tls \{", text)) == 10
            and len(re.findall(r"(?m)^[ \t]*key_type p384$", text)) == 10
            and len(re.findall(r"(?m)^[ \t]*protocols tls1\.2 tls1\.3$", text)) == 10
        )

    def serves(self, name: str) -> bool:
        return _has_line(self.caddyfile, f"{name} {{")

    def proxies(self, upstream: str) -> bool:
        return _contains(self.caddyfile, f"reverse_proxy {upstream}")

    def admin_off(self) -> bool:
        return _has_regex(self.caddyfile, r"^[ \t]*admin off[ \t]*$", re.MULTILINE)

    def exactly_ten_names(self) -> bool:
        names: list[str] = []
        for line in _lines(self.caddyfile):
            match = re.match(r"^([a-z0-9.-]+)[ \t]*\{", line)
            if match is not None:
                names.append(match.group(1))
        expected = sorted(
            [
                "bootstrap.sammohr.dev",
                "keyboards.sammohr.dev",
                "mta-sts.sammohr.dev",
                "opds.sammohr.dev",
                "photos.sammohr.dev",
                "recovery.sammohr.dev",
                "resume.sammohr.dev",
                "sammohr.dev",
                "wallpapers.sammohr.dev",
                "www.sammohr.dev",
            ]
        )
        return sorted(names) == expected

    def no_site_proxies_443(self) -> bool:
        return ":443" not in _read(self.caddyfile)

    def no_plain_http_site(self) -> bool:
        return not any(line.startswith("http://") for line in _lines(self.caddyfile))

    def no_port_80(self) -> bool:
        text = _read(self.caddyfile)
        if re.search(r"(?m)^[ \t]*auto_https disable_redirects[ \t]*$", text) is None:
            return False
        code = "\n".join(line for line in text.splitlines() if not re.match(r"^[ \t]*#", line))
        return re.search(r":80([^0-9]|$)", code) is None

    def operator_env_file(self) -> bool:
        if not self.doctrine:
            return not (self.root / "etc/caddy/site.env").exists()
        if not _has_line(
            self.caddy_unit,
            "Volume=/etc/caddy/site.env:/etc/caddy/site.env:ro,z",
        ):
            return False
        if not _has_line(self.caddy_unit, "ConditionPathExists=/etc/caddy/site.env"):
            return False
        if (self.root / "etc/caddy/site.env").exists():
            return False
        return _contains(self.containerfile, "test ! -e /etc/caddy/site.env")

    def caddyfile_outside_etc(self) -> bool:
        if not self.doctrine:
            return True
        if not self.caddyfile.is_file():
            return False
        if (self.root / "etc/caddy/Caddyfile").exists():
            return False
        if not _has_line(
            self.caddy_unit,
            "Volume=/var/lib/materia/components/gateway/Caddyfile:/etc/caddy/Caddyfile:ro,z",
        ):
            return False
        if not _has_line(
            self.caddy_unit,
            "Volume=/var/lib/materia/components/gateway/site:/var/lib/materia/components/gateway/site:ro,z",
        ):
            return False
        container_text = _read(self.containerfile)
        if any(
            re.match(rf"^COPY .*(?:{needle})", line)
            for line in container_text.splitlines()
            for needle in ("units/materia/state", "components/gateway", "Caddyfile")
        ):
            return False
        return "test ! -e /etc/caddy" in container_text

    # --- firewalld: the public surface ------------------------------------

    def default_zone_drop(self) -> bool:
        firewall_path = self.repo / "units/boot-helper/src/homelab/boot_helper/firewall.py"
        firewall_source = _read(firewall_path)
        if re.search(r'(?m)^DEFAULT_ZONE\s*=\s*"drop"\s*$', firewall_source) is None:
            return False
        if "homelab.boot_helper.cli firewall zones" not in _read(self.zones_helper):
            return False
        if not self.doctrine:
            return True
        return _contains(self.containerfile, "--set-default-zone=drop")

    def public_zone_carries_no_service(self) -> bool:
        text = _read(self.public_zone)
        return all(needle not in text for needle in ("<service", "<source", "<interface"))

    def public_zone_ports_are_the_reviewed_two(self) -> bool:
        ports = re.findall(r'<port port="[0-9]+" protocol="[a-z]+"/>', _read(self.public_zone))
        return ports == [
            '<port port="443" protocol="tcp"/>',
            '<port port="41641" protocol="udp"/>',
        ]

    def direct_wireguard_open(self) -> bool:
        return _contains(self.public_zone, '<port port="41641" protocol="udp"/>')

    def no_public_ssh(self) -> bool:
        if _contains(self.public_zone, '<port port="22"'):
            return False
        if re.search(r'<service\s+name="ssh"', _read(self.public_zone)) is not None:
            return False
        if self.zones.is_dir():
            for zone in sorted(self.zones.glob("*.xml")):
                if zone.name == "tailscale.xml":
                    continue
                if _contains(zone, '<port port="22"'):
                    return False
        return True

    def tailnet_is_the_only_interface(self) -> bool:
        if not _contains(self.tailscale_zone, '<interface name="tailscale0"/>'):
            return False
        entries = sum(
            line.count("<interface")
            for zone in sorted(self.zones.glob("*.xml"))
            for line in _lines(zone)
        )
        return entries == 1

    def public_zone_accepts_icmp_echo(self) -> bool:
        return _contains(self.public_zone, "<icmp-block-inversion/>") and _contains(
            self.public_zone, '<icmp-block name="echo-request"/>'
        )

    def zones_parse_at_build(self) -> bool:
        return _contains(self.containerfile, "firewall-offline-cmd --check-config")

    # --- sshd: keys only, root by key -------------------------------------

    def sshd_refuses_passwords(self) -> bool:
        if not _has_regex(self.sshd_dropin, r"^PasswordAuthentication no$", re.MULTILINE):
            return False
        dropins = self.root / "etc/ssh/sshd_config.d"
        if dropins.is_dir():
            for dropin in sorted(dropins.glob("*.conf")):
                if (
                    re.search(
                        r"(?m)^[ \t]*PasswordAuthentication[ \t]+yes",
                        _read(dropin),
                    )
                    is not None
                ):
                    return False
        return True

    def sshd_refuses_a_root_password(self) -> bool:
        return (
            _has_regex(self.sshd_dropin, r"^PermitRootLogin prohibit-password$", re.MULTILINE)
            and _has_regex(self.sshd_dropin, r"^PermitEmptyPasswords no$", re.MULTILINE)
            and not any(
                re.match(r"^[ \t]*ListenAddress", line) for line in _lines(self.sshd_dropin)
            )
        )

    # --- the boot: every unit the design depends on -----------------------

    def units_enabled(self) -> bool:
        if not (self.root / "usr/lib/systemd/system/firewall-public.service").is_file():
            return False
        for unit in ("firewall-zones", "tailscale-up", "firewall-tailscale"):
            if not (self.plane_units / f"{unit}.service").is_file():
                return False
        if not self.doctrine:
            return True
        text = _read(self.containerfile)
        for unit in (
            "firewalld.service",
            "tailscaled.service",
            "firewall-zones.service",
            "firewall-public.service",
            "firewall-tailscale.service",
            "tailscale-up.service",
            "gateway-update.service",
            "gateway-update.timer",
            "podman.socket",
        ):
            if (
                re.search(
                    rf"(?m)^[ \t]+{re.escape(unit)}(?:[ \t;]|$)",
                    text,
                )
                is None
            ):
                return False
        if re.search(r"(?m)^[ \t]+caddy\.service(?:[ \t;]|$)", text) is not None:
            return False
        return self.gateway_service.is_file() and self.gateway_timer.is_file()

    def run_chains_intact(self) -> bool:
        inside = False
        for line in _read(self.containerfile).splitlines():
            if re.match(r"^[ \t]*$", line) or re.match(r"^[ \t]*#", line):
                continue
            if inside and re.match(r"^[ \t]", line):
                inside = line.rstrip().endswith("\\")
                continue
            if not inside and re.match(r"^[ \t]", line):
                return False
            inside = line.rstrip().endswith("\\")
        return True

    def reader_mounts_on_the_host(self) -> bool:
        if not self.doctrine:
            return True
        forbidden = (
            "ProtectSystem",
            "ProtectHome",
            "PrivateTmp",
            "PrivateMounts",
            "PrivateDevices",
            "PrivateUsers",
            "ProtectClock",
            "MountFlags",
            "ReadWritePaths",
            "ReadOnlyPaths",
            "ProtectKernelTunables",
            "ProtectKernelModules",
            "ProtectControlGroups",
        )
        pattern = r"^(?:" + "|".join(forbidden) + r")="
        if any(re.match(pattern, line) for line in _lines(self.recovery_unit)):
            return False
        if _has_line(self.recovery_unit, "NoNewPrivileges=true"):
            return False
        for line in (
            "Network=host",
            "User=1000:1000",
            "AddDevice=/dev/fuse",
            "AddCapability=SYS_ADMIN",
            "DropCapability=ALL",
            "ReadOnly=true",
            "SecurityLabelDisable=true",
            "Volume=/var/cache/recovery:/var/cache/recovery:rw,z",
            "Volume=/var/lib/copyparty:/var/lib/copyparty:rw,z",
            "Volume=/var/lib/materia/components/gateway/recovery.secret.json:/etc/homelab/recovery.secret:ro,z",
        ):
            if not _has_line(self.recovery_unit, line):
                return False
        return _has_regex(
            self.recovery_unit,
            r"^Tmpfs=/run/recovery:[^\n]*mode=1777$",
        )

    def unit_limits_spelled_right(self) -> bool:
        if not _has_line(self.recovery_unit, "LimitCore=0"):
            return False
        for service in sorted((self.root / "usr/lib/systemd/system").glob("*.service")):
            if _has_regex(service, r"^LimitCore=", re.MULTILINE):
                return False
        if not self.doctrine:
            return True
        return not any(
            _has_regex(service, r"^LimitCore=", re.MULTILINE)
            for service in sorted(self.component.glob("*.service"))
        )

    # --- the image itself: no secret, and a base that can be rebuilt ------

    def no_secret_in_the_image(self) -> bool:
        for relative in (
            "etc/homelab/tailscale-authkey",
            "etc/caddy/site.env",
            "etc/sops/age/keys.txt",
        ):
            if (self.root / relative).exists():
                return False
        pattern = re.compile(
            r"tskey-|BEGIN [A-Z ]*PRIVATE KEY|AGE-SECRET-KEY|^sops:",
            re.IGNORECASE | re.MULTILINE,
        )
        if self.root.is_dir():
            for path in self.root.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    data = path.read_bytes()
                except OSError:
                    continue
                if b"\x00" in data:
                    continue
                if pattern.search(data.decode("utf-8", errors="ignore")) is not None:
                    return False
        return _contains(
            self.plane_units / "tailscale-up.service", "LoadCredential=tailscale-authkey"
        )

    def base_is_a_stream_tag(self) -> bool:
        values = _load_env(self.pins)
        base = values.get("EDGE_IMAGE", "")
        if (
            re.fullmatch(r"ghcr\.io/ublue-os/ucore-minimal:[A-Za-z0-9][A-Za-z0-9._-]*", base)
            is None
        ):
            return False
        if base.endswith(":latest"):
            return False
        if not _contains(
            self.containerfile,
            '*:latest) echo "BASE_IMAGE must be a stream tag, not :latest',
        ):
            return False
        if not _contains(self.containerfile, "BASE_IMAGE must be a stream tag, not a digest"):
            return False
        if not _contains(
            self.containerfile,
            'org.opencontainers.image.base.digest="${BASE_DIGEST}"',
        ):
            return False
        return _contains(self.build_program, "BASE_DIGEST") and _contains(
            self.publish_workflow, "BASE_DIGEST"
        )

    def pull_request_runs_this_checker(self) -> bool:
        workflows = self.repo / ".github/workflows"
        if not workflows.is_dir():
            return False
        for workflow in sorted(workflows.glob("*.yml")):
            text = _read(workflow)
            if re.search(r"(?m)^  pull_request:", text) is not None and "mise run" in text:
                return True
        return False

    # --- the paths the units name -----------------------------------------

    def unit_paths(self) -> bool:
        return unit_paths_check(self.repo, self.plane_render, self.emit)

    # --- the deploy triggers ----------------------------------------------

    def image_update_ships(self) -> bool:
        update_service = self.plane_units / "image-update.service"
        update_timer = self.plane_units / "image-update.timer"
        if not _has_line(
            update_service,
            "ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto",
        ):
            return False
        service_text = _read(update_service)
        if re.search(r"skopeo|bootc switch", service_text) is not None:
            return False
        if not _has_line(update_service, "OnFailure=deploy-page@%n.service"):
            return False
        if not _has_line(update_service, "SuccessExitStatus=SIGTERM"):
            return False
        if self.doctrine:
            if not _contains(
                self.containerfile,
                "grep -qxF 'ExecStart=/usr/bin/bootc upgrade --apply --soft-reboot=auto'",
            ):
                return False
            page = self.root / "usr/libexec/deploy-page"
            page_text = _read(page)
            if (
                not page_text.startswith("#!/bin/sh\n")
                or "DEPLOY_PING_KEY" not in page_text
                or "homelab.tooling" in page_text
                or "venv/bin/python" in page_text
            ):
                return False
            if not _contains(self.containerfile, "chmod 0755 /usr/libexec/deploy-page"):
                return False
        if not _has_line(update_timer, "OnCalendar=*-*-* 03:30:00 America/New_York"):
            return False
        if (
            re.search(
                r"(?m)^(?:Persistent|RandomizedDelaySec)=",
                _read(update_timer),
            )
            is not None
        ):
            return False
        if not _has_line(update_timer, "WantedBy=timers.target"):
            return False
        if not self.doctrine:
            return True
        container_text = _read(self.containerfile)
        return bool(
            re.search(r"(?m)^[ \t]+image-update\.timer \\$", container_text)
            and re.search(
                r"systemctl mask .*bootc-fetch-apply-updates\.timer",
                container_text,
            )
        )

    # --- the file server ---------------------------------------------------

    def copyparty_unit(self) -> bool:
        text = _read(self.recovery_entrypoint)
        if not text:
            return False
        collapsed = re.sub(r"\s+", " ", text)
        required = (
            '"/app/venv/bin/python", "-m", "homelab.recovery.server"',
            '"--host", "127.0.0.1", "--port", "9898"',
            '"/app/venv/bin/copyparty"',
            '"-i", "127.0.0.1", "-p", "3923"',
            '"--http-only"',
            '"--no-bauth"',
            '"--no-robots"',
            '"--no-thumb"',
            '"--no-html"',
            '"--no-readme"',
            '"--no-logues"',
            '"--no-del"',
            '"--no-mv"',
            '"--unpost", "0"',
            '"--hist", "/var/lib/copyparty/hist"',
            '"-v", "/run/recovery/view::r"',
            '"/run/recovery"',
            '"/var/cache/recovery"',
            '"/var/lib/copyparty"',
        )
        if any(needle not in collapsed for needle in required):
            return False
        if any(forbidden in collapsed for forbidden in ("::rw", "-e2", '"--allow-other"')):
            return False
        if "os.umask(0o077)" not in collapsed:
            return False
        return text.count("subprocess.Popen(") == 2

    def copyparty_smoke_at_build(self) -> bool:
        block = ""
        seen = False
        for line in _read(self.recovery_image).splitlines():
            if "copyparty-smoke" in line:
                seen = True
            if seen:
                block += line + "\n"
                if not line.rstrip().endswith("\\"):
                    break
        if not block:
            return False
        if "/app/venv/bin/copyparty -i 127.0.0.1 -p 3923" not in block:
            return False
        for word in (
            "--http-only",
            "--no-bauth",
            "--no-robots",
            "--no-thumb",
            "--no-html",
            "--no-readme",
            "--no-logues",
            "--no-del",
            "--no-mv",
        ):
            if f" {word} " not in block:
                return False
        if "--unpost 0" not in block:
            return False
        if '--hist "$hist"' not in block:
            return False
        if '-v "$vol::r"' not in block:
            return False
        if " -e2" in block:
            return False
        for word in ("206", "207", "PROPFIND", "?zip"):
            if word not in block:
                return False
        if "volume.before" not in block or "volume.after" not in block:
            return False
        return "/app/venv/bin/python -c" in block

    # --- the native Materia gateway component and the shared sysext support --

    def recovery_image_contract(self) -> bool:
        text = _read(self.recovery_image)
        if not text:
            return False
        pins = _load_env(self.pins)
        restic_version = pins.get("RESTIC_VERSION", "")
        restic_sha = pins.get("RESTIC_SHA256", "")
        if not restic_version or not restic_sha:
            return False
        checks = (
            "FROM ${PYTHON_BASE_IMAGE}",
            "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest",
            f"ARG RESTIC_VERSION={restic_version}",
            f"ARG RESTIC_SHA256={restic_sha}",
            "apt-get install -y --no-install-recommends",
            "bzip2 curl fuse3",
            "ln -sf /usr/bin/fusermount3 /usr/bin/fusermount",
            "uv sync --frozen --package homelab-recovery --no-dev --no-editable",
            "import copyparty, cryptography, homelab.recovery.server",
            "COPY units/recovery/image/entrypoint.py /usr/local/bin/recovery-entrypoint",
            "USER 1000:1000",
            'ENTRYPOINT ["/usr/local/bin/recovery-entrypoint"]',
            "test ! -e /etc/homelab/recovery.secret",
            "test ! -e /usr/share/homelab/recovery.secret",
            "/usr/bin/restic version",
            "test -L /usr/bin/fusermount",
        )
        if any(needle not in text for needle in checks):
            return False
        pyproject = _read(self.repo / "units/recovery/pyproject.toml")
        if '"copyparty==1.20.26"' not in pyproject:
            return False
        if '"cryptography==50.0.2"' not in pyproject:
            return False
        if "recovery.secret.json" in text or "COPY units/materia" in text:
            return False
        return True

    def recovery_container_contract(self) -> bool:
        required = (
            "Image=ghcr.io/smores56/homelab/recovery:latest",
            "AutoUpdate=registry",
            "ContainerName=recovery",
            "Network=host",
            "User=1000:1000",
            "AddDevice=/dev/fuse",
            "AddCapability=SYS_ADMIN",
            "DropCapability=ALL",
            "Volume=/var/cache/recovery:/var/cache/recovery:rw,z",
            "Volume=/var/lib/copyparty:/var/lib/copyparty:rw,z",
            "Volume=/var/lib/materia/components/gateway/recovery.secret.json:/etc/homelab/recovery.secret:ro,z",
            "ReadOnly=true",
            "SecurityLabelDisable=true",
            "StartLimitIntervalSec=0",
            "Restart=always",
            "LimitCore=0",
        )
        if any(not _has_line(self.recovery_unit, line) for line in required):
            return False
        if not _has_regex(
            self.recovery_unit,
            r"^Tmpfs=/run/recovery:rw,nosuid,nodev,size=256m,mode=1777$",
        ):
            return False
        if _contains(self.recovery_unit, "PublishPort="):
            return False
        if not self.doctrine:
            return True
        blob = self.component / "recovery.secret.json"
        if not blob.is_file():
            return False
        return "recovery.secret.json" in _read(self.component / "MANIFEST.toml")

    def materia_owns_edge_runtime(self) -> bool:
        for relative in (
            "Caddyfile",
            "caddy-apply.sh",
            "caddy-apply.service",
            "caddy.container",
            "recovery.container",
            "recovery.secret.json",
            "site/index.html",
            "site/style.css",
            "site/favicon.ico",
            "site/collage.jpg",
            "site/collage-small.jpg",
            "site/fonts/work-sans-latin.woff2",
            "MANIFEST.toml",
        ):
            if not (self.component / relative).is_file():
                return False
        manifest = _read(self.component / "MANIFEST.toml")
        if not _contains(self.component / "MANIFEST.toml", 'Scripts = ["caddy-apply.sh"]'):
            return False
        for service in ("caddy.service", "recovery.service", "caddy-apply.service"):
            if f'Service = "{service}"' not in manifest:
                return False
        for needle in (
            'RestartedBy = ["caddy.container"]',
            'RestartedBy = ["recovery.container", "recovery.secret.json"]',
            'State = "lazy"',
            "Disabled = true",
            "Oneshot = true",
        ):
            if needle not in manifest:
                return False
        if "Secrets" in manifest:
            return False
        if not _contains(
            self.component / "caddy-apply.service",
            "ExecStart=/bin/bash /var/lib/materia/scripts/caddy-apply.sh",
        ):
            return False
        for line in _lines(self.containerfile):
            if line.startswith("COPY") and (
                "units/materia/state" in line
                or "components/gateway" in line
                or "Caddyfile" in line
                or "recovery.secret.json" in line
            ):
                return False
        return True

    def edge_sysext_support(self) -> bool:
        if (self.repo / "units/hosts/edge/state/sysext/payload.tsv").exists():
            return False
        if (self.repo / ".github/workflows/publish-edge-sysext.yml").exists():
            return False
        if (
            self.repo
            / "units/hosts/edge/state/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf"
        ).exists():
            return False
        container_text = _read(self.containerfile)
        workflow_text = _read(self.publish_workflow)
        if "edge.sysext.raw" in container_text or "edge.sysext.raw" in workflow_text:
            return False
        for needle in (
            "COPY build/baseline",
            "sysext-baseline",
            "payload.abs.tsv",
            "prune-image.sh",
        ):
            if needle in container_text:
                return False
        for needle in (
            "COPY units/platform/state/containers/sysext-verity.pem "
            "/usr/lib/verity.d/homelab-sysext.crt",
            "COPY units/platform/state/sysext/10-signed.conf "
            "/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
            "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update",
            "COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml",
        ):
            if needle not in container_text:
                return False
        facts = _read(self.repo / "units/platform/state/hosts.d/edge.env")
        for key in ("SYSEXT_ID=", "SYSEXT_REPO=", "SYSEXT_REQUIRED=", "SYSEXT_ONCALENDAR="):
            if not re.search(rf"(?m)^{re.escape(key)}", facts):
                return False
        if "baseline" in workflow_text:
            return False
        if "inputs.image == 'edge'" in workflow_text:
            return False
        return True

    def image_keeps_the_boot_contract(self) -> bool:
        enabled = "\n".join(
            line for line in _lines(self.containerfile) if not re.match(r"^[ \t]*#", line)
        )
        for unit in (
            "firewalld.service",
            "tailscaled.service",
            "tailscale-up.service",
            "firewall-zones.service",
            "firewall-public.service",
            "firewall-prejoin.service",
            "firewall-tailscale.service",
            "boot-counter.service",
            "boot-counter-arm.service",
            "boot-rw.service",
            "greenboot-healthcheck.service",
            "gateway-update.service",
            "gateway-update.timer",
            "podman.socket",
        ):
            if re.search(rf"(?m)^[ \t]+{re.escape(unit)}(?:[ \t;]|$)", enabled) is None:
                return False
        if (
            re.search(
                r"(?m)^[ \t]+(?:caddy|copyparty|recovery)\.service(?:[ \t;]|$)",
                enabled,
            )
            is not None
        ):
            return False
        if (self.root / "usr/share/homelab/recovery.secret").exists():
            return False
        if not self.gateway_service.is_file() or not self.gateway_timer.is_file():
            return False
        service = _read(self.gateway_service)
        checks = (
            "MATERIA_HOSTNAME=smoresnet",
            "MATERIA_SOURCE_SUBPATH=units/materia/state",
            "MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts",
            "MATERIA_ATTRIBUTES=sops",
            "MATERIA_SOPS__BASE_DIR=secrets",
            "MATERIA_SOPS__VAULTS=vault.yml",
            "SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt",
            "--volume /var/lib/homelab/age:/run/materia-age:ro",
            "OnFailure=deploy-page@%n.service",
            "Requires=podman.socket",
            "[Install]",
            "WantedBy=multi-user.target",
            "OnFailure=",
            "TimeoutStartSec=900",
            "ExecStartPre=/usr/bin/bash -c 'test -d /var/lib/materia/source/units/materia/state",
            "/usr/bin/podman run --rm --network=host --security-opt label=disable --volume /var/lib/materia:/var/lib/materia --entrypoint /usr/bin/git ghcr.io/stryan/materia:stable clone --branch main https://github.com/smores56/homelab /var/lib/materia/source",
        )
        if any(needle not in service for needle in checks):
            return False
        if re.search(r"(?m)/usr/bin/git\s+clone", service) is not None:
            return False
        if not _has_line(
            self.root / "etc/tmpfiles.d/homelab.conf",
            "d /var/lib/homelab/age 0700 root root -",
        ):
            return False
        if not _has_line(
            self.root / "etc/tmpfiles.d/homelab.conf",
            "d /var/lib/caddy 0750 1000 1000 -",
        ):
            return False
        if not _has_line(
            self.root / "etc/tmpfiles.d/homelab.conf",
            "d /var/lib/copyparty 0700 1000 1000 -",
        ):
            return False
        if not _has_line(
            self.root / "etc/tmpfiles.d/homelab.conf",
            "d /var/cache/recovery 0700 1000 1000 -",
        ):
            return False
        container_text = _read(self.containerfile)
        for needle in (
            "test ! -e /usr/bin/caddy",
            "test ! -e /usr/bin/copyparty",
            "test ! -e /usr/bin/restic",
            "test ! -e /usr/bin/fusermount",
            "test ! -e /usr/bin/git",
            "test ! -e /usr/libexec/recovery",
            "test ! -e /usr/share/homelab/recovery.secret",
            "dnf5 -y remove git-core",
            "for pkg in caddy copyparty git-core; do",
        ):
            if needle not in container_text:
                return False
        if (
            re.search(
                r"(?m)^[ \t]*dnf5[^\n]*\binstall\b[^\n]*\b(?:caddy|copyparty|fuse3|bzip2|policycoreutils|git-core|restic)\b",
                container_text,
            )
            is not None
        ):
            return False
        if not _has_line(self.gateway_timer, "Unit=gateway-update.service"):
            return False
        if not _has_line(self.gateway_timer, "OnCalendar=*-*-* 04:30:00 America/New_York"):
            return False
        return True

    def greenboot_waits_for_sync(self) -> bool:
        dropin = (
            self.root / "usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf"
        )
        if not _has_line(dropin, "Wants=gateway-update.service"):
            return False
        if not _has_line(dropin, "After=gateway-update.service"):
            return False
        if not _has_line(dropin, "TimeoutStartSec=600"):
            return False
        if not _contains(
            self.gateway_service,
            "ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete",
        ):
            return False
        return _contains(
            self.repo / "units/platform/state/greenboot/assertions.d/edge/10-health.sh",
            "first-sync.complete",
        )

    def materia_units_start_from_component(self) -> bool:
        fragment = self.root / "etc/tmpfiles.d/homelab.conf"
        if any(
            re.match(
                r"^L /etc/systemd/system/multi-user\.target\.wants/(?:caddy|copyparty|recovery)\.service",
                line,
            )
            for line in _lines(fragment)
        ):
            return False
        if not _has_line(fragment, "d /var/lib/materia 0755 root root -"):
            return False
        if not _has_line(fragment, "d /var/lib/materia/scripts 0755 root root -"):
            return False
        return _has_line(fragment, "Z /var/lib/materia/scripts - - - -")

    def materia_scripts_labelled_bin_t(self) -> bool:
        text = _read(self.containerfile)
        return all(
            needle in text
            for needle in (
                "test ! -e /usr/etc/selinux",
                "semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'",
                "semanage fcontext -N -m -t bin_t '/var/lib/materia/scripts(/.*)?'",
                "semodule -N --refresh",
                "test -f /etc/selinux/targeted/policy/policy.35",
                "semanage fcontext -l | awk",
            )
        )

    def shared_python_runtime(self) -> bool:
        text = _read(self.containerfile)
        checks = (
            "FROM ${PYTHON_BASE_IMAGE} AS python-runtime",
            "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable",
            "COPY units/boot-helper/pyproject.toml /src/units/boot-helper/pyproject.toml",
            "COPY units/boot-helper/src/ /src/units/boot-helper/src/",
            "homelab.boot_helper.cli",
            "/usr/libexec/homelab/venv",
            "/usr/libexec/homelab/python",
            "/usr/libexec/homelab/venv/bin/python",
            "site-packages/homelab/boot_helper",
            "site-packages/homelab/tooling",
            "site-packages/homelab/edge",
            "site-packages/homelab/recovery",
            "find /usr/libexec/homelab/venv -name 'check*.py'",
        )
        if any(needle not in text for needle in checks):
            return False
        if any(
            forbidden in text
            for forbidden in (
                "COPY units/recovery",
                "COPY units/hosts/edge/pyproject.toml",
                "uv sync --frozen --package homelab-recovery",
                "uv sync --frozen --package homelab-edge",
                "PYTHONPATH=/usr/lib/homelab/tooling-src",
                "python3-cryptography",
            )
        ):
            return False
        return re.search(r"(?m)^[ \t]*dnf5[^\n]*\bpython3\b", text) is None

    def container_signature_policy(self) -> bool:
        text = _read(self.containerfile)
        checks = (
            "COPY .rendered/containers/policy.json /etc/containers/policy.json",
            "units/platform/state/containers/cosign.pub /etc/pki/containers/homelab.pub",
            "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml",
            'docker["ghcr.io/smores56/homelab"]',
            'docker["ghcr.io/stryan/materia"]',
            'docker["docker.io/library/caddy"]',
        )
        if any(needle not in text for needle in checks):
            return False
        if "units/platform/state/containers/policy.json /etc/containers/policy.json" in text:
            return False
        containers = self.repo / "units/platform/state/containers"
        try:
            base = json.loads(_read(containers / "policy.json"))
            table = json.loads(_read(containers / "policy.d/server.json"))
        except (OSError, json.JSONDecodeError):
            return False
        default = base.get("default", []) if isinstance(base, dict) else []
        if not default or default[0].get("type") != "reject":
            return False
        if not isinstance(table, dict):
            return False
        entry = table.get("ghcr.io/smores56/homelab")
        if not isinstance(entry, list) or not entry:
            return False
        first = entry[0]
        if not isinstance(first, dict) or first.get("keyPath") != "/etc/pki/containers/homelab.pub":
            return False
        if table.get("ghcr.io/stryan/materia") != [{"type": "insecureAcceptAnything"}]:
            return False
        if table.get("docker.io/library/caddy") != [{"type": "insecureAcceptAnything"}]:
            return False
        if "" in table:
            return False
        from homelab.tooling import _catalog

        if _catalog.app_image_ref("caddy") != "docker.io/library/caddy:2":
            return False
        if _catalog.app_image_built("recovery") != "units/recovery/image/Containerfile":
            return False
        return "recovery" in _catalog.PUBLISH_PLAN_ORDER

    # --- the public routes and component content --------------------------

    def recovery_block(self) -> str:
        return _block(_read(self.caddyfile), "recovery.sammohr.dev")

    def local_recovery(self) -> bool:
        block = self.recovery_block()
        if not block:
            return False
        needles = (
            "forward_auth 127.0.0.1:9898",
            "uri /auth",
            "reverse_proxy 127.0.0.1:9898",
            "reverse_proxy 127.0.0.1:3923",
            "X-Robots-Tag noindex",
            'Cache-Control "private, no-store"',
            "header_up -Authorization",
        )
        if any(needle not in block for needle in needles):
            return False
        return all(
            needle not in block for needle in ("file_server", "/raw", "/tar", "RECOVERY_UPSTREAM")
        )

    def personal_site_block(self) -> str:
        return _block(_read(self.caddyfile), "sammohr.dev")

    def personal_site_serves(self) -> bool:
        if not self.doctrine:
            return True
        block = self.personal_site_block()
        if not block:
            return False
        match = re.search(r"(?m)^[ \t]*root \* (/[^ \t]+)[ \t]*$", block)
        if match is None or match.group(1) != "/var/lib/materia/components/gateway/site":
            return False
        if re.search(r"(?m)^[ \t]*file_server$", block) is None:
            return False
        csp = (
            "Content-Security-Policy \"default-src 'self'; img-src 'self' data:; "
            "style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\""
        )
        if csp not in block:
            return False
        if 'Referrer-Policy "strict-origin-when-cross-origin"' not in block:
            return False
        if 'X-Content-Type-Options "nosniff"' not in block:
            return False
        if "reverse_proxy" in block:
            return False
        for relative in (
            "index.html",
            "style.css",
            "favicon.ico",
            "collage.jpg",
            "collage-small.jpg",
            "fonts/work-sans-latin.woff2",
        ):
            if not (self.component / "site" / relative).is_file():
                return False
        return True

    def resume_redirect(self) -> bool:
        block = _block(_read(self.caddyfile), "resume.sammohr.dev")
        if not block or "header X-Robots-Tag noindex" not in block:
            return False
        return (
            re.search(
                r"(?m)^[ \t]*redir https://github\.com/smores56/resume/releases/latest/download/"
                r"samuel-mohr-resume\.pdf 302$",
                block,
            )
            is not None
        )

    def keyboards_redirect(self) -> bool:
        block = _block(_read(self.caddyfile), "keyboards.sammohr.dev")
        if not block or "header X-Robots-Tag noindex" not in block:
            return False
        return (
            re.search(
                r"(?m)^[ \t]*redir https://github\.com/smores56/keyboards 301$",
                block,
            )
            is not None
        )

    def www_redirect(self) -> bool:
        block = _block(_read(self.caddyfile), "www.sammohr.dev")
        if not block or "header X-Robots-Tag noindex" not in block:
            return False
        return (
            re.search(
                r"(?m)^[ \t]*redir https://sammohr\.dev\{uri\} 301$",
                block,
            )
            is not None
        )

    def mta_sts_block(self) -> str:
        return _block(_read(self.caddyfile), "mta-sts.sammohr.dev")

    def mta_sts_document(self) -> str:
        lines = _lines(self.caddyfile)
        start = re.compile(r"^[ \t]*respond /\.well-known/mta-sts\.txt <<POLICY$")
        collected: list[str] = []
        inside = False
        for line in lines:
            if not inside:
                if start.match(line):
                    inside = True
                continue
            if line == "POLICY":
                break
            collected.append(line)
        return "\n".join(collected).rstrip("\n")

    def mta_sts_policy(self) -> bool:
        block = self.mta_sts_block()
        if not block:
            return False
        expected = (
            "version: STSv1\n"
            "mode: testing\n"
            "max_age: 86400\n"
            "mx: us1-smtp.messagingengine.com\n"
            "mx: us2-smtp.messagingengine.com"
        )
        if self.mta_sts_document() != expected:
            return False
        if not any(line == "POLICY" for line in block.splitlines()):
            return False
        if re.search(r"(?m)^[ \t]*respond 404$", block) is None:
            return False
        return all(
            re.search(r"(?m)^[ \t]*(?:reverse_proxy|file_server|redir)\b", line) is None
            for line in block.splitlines()
        )

    def bootstrap_redirect(self) -> bool:
        block = _block(_read(self.caddyfile), "bootstrap.sammohr.dev")
        return (
            "redir https://raw.githubusercontent.com/smores56/homelab/main/units/dotfiles/engine/state/scripts/bootstrap.sh 302"
            in block
        )

    def recovery_blob(self) -> bool:
        blob = self.component / "recovery.secret.json"
        if not blob.is_file():
            return False
        if (self.root / "usr/share/homelab/recovery.secret").exists():
            return False
        try:
            document = json.loads(blob.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(document, dict):
            return False
        if set(document) != {"version", "kdf", "cipher", "ciphertext"}:
            return False
        if document.get("version") != 1:
            return False
        kdf = document.get("kdf")
        cipher = document.get("cipher")
        return (
            isinstance(kdf, dict)
            and kdf.get("name") == "scrypt"
            and isinstance(cipher, dict)
            and cipher.get("name") == "aes-256-gcm"
        )

    def wallpapers_endpoint(self) -> bool:
        block = _block(_read(self.caddyfile), "wallpapers.sammohr.dev")
        if not block:
            return False
        if "reverse_proxy {$WALLPAPERS_UPSTREAM}" not in block:
            return False
        code = "\n".join(line for line in block.splitlines() if not re.match(r"^[ \t]*#", line))
        return (
            re.search(
                r"forward_auth|client_auth|basicauth|header_up -Authorization",
                code,
            )
            is None
        )

    def no_cache_route(self) -> bool:
        text = _read(self.caddyfile)
        return "cache.sammohr.dev" not in text and "CACHE_UPSTREAM" not in text

    # --- run --------------------------------------------------------------

    def _git_toplevel(self) -> Path | None:
        proc = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return None
        try:
            return Path(proc.stdout.strip()).resolve()
        except OSError:
            return None

    def publish_scope_check(self) -> bool:
        env = dict(os.environ)
        paths = [
            str(self.repo / "units/hosts/edge/src"),
            str(self.repo / "units/platform/src"),
            str(self.repo / "units/tooling/src"),
            str(self.repo / "units/boot-helper/src"),
        ]
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(paths + ([existing] if existing else []))
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "homelab.tooling.cli",
                "publish-scope",
                "--host",
                "edge",
                "--check",
            ],
            cwd=self.repo,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        return proc.returncode == 0

    def _inside_image(self) -> bool:
        return Path("/run/.containerenv").is_file() or Path("/.dockerenv").is_file()

    def run(self) -> int:
        try:
            self._prepare_plane()
            self._run_rows()
            self._run_tail()
        finally:
            self._cleanup()
        self.emit(f"\n{self.ran} checks, {self.failed} failed")
        return 0 if self.failed == 0 else 1

    def _run_rows(self) -> None:
        self.check_build(
            "the Caddyfile validates in the Caddy container before every start",
            self.caddyfile_validated,
        )
        self.check_build(
            "Caddy runs from the pinned upstream container with an explicit policy allowlist",
            self.caddy_container_contract,
        )
        self.check_build(
            "the signed recovery image bundles the reader, restic, FUSE and copyparty",
            self.recovery_image_contract,
        )
        self.check_build(
            "the recovery container mounts the content resource and restarts with the server down",
            self.recovery_container_contract,
        )
        self.check_build(
            "every public name requests a P-384 certificate",
            self.pq_certificates,
        )
        for name in (
            "photos.sammohr.dev",
            "opds.sammohr.dev",
            "wallpapers.sammohr.dev",
            "recovery.sammohr.dev",
            "bootstrap.sammohr.dev",
        ):
            self.check_build(f"Caddy serves {name}", lambda name=name: self.serves(name))
        self.check_build(
            "the bootstrap name redirects to the user bootstrap script",
            self.bootstrap_redirect,
        )
        self.check_build(
            "Caddy serves mta-sts.sammohr.dev", lambda: self.serves("mta-sts.sammohr.dev")
        )
        self.check_build("Caddy serves sammohr.dev", lambda: self.serves("sammohr.dev"))
        self.check_build("the apex serves the personal-site bytes", self.personal_site_serves)
        self.check_build(
            "Caddy serves resume.sammohr.dev", lambda: self.serves("resume.sammohr.dev")
        )
        self.check_build("the resume name redirects to the release asset", self.resume_redirect)
        self.check_build(
            "Caddy serves keyboards.sammohr.dev", lambda: self.serves("keyboards.sammohr.dev")
        )
        self.check_build("the keyboards name redirects to the repository", self.keyboards_redirect)
        self.check_build("Caddy serves www.sammohr.dev", lambda: self.serves("www.sammohr.dev"))
        self.check_build("the www name redirects to the apex, path preserved", self.www_redirect)
        self.check_build(
            "the recovery blob is present and is ciphertext only",
            self.recovery_blob,
        )
        self.check_build(
            "Caddy proxies Immich to the Service upstream",
            lambda: self.proxies("{$IMMICH_UPSTREAM}"),
        )
        self.check_build(
            "Caddy proxies OPDShelf to the Service upstream",
            lambda: self.proxies("{$OPDS_UPSTREAM}"),
        )
        self.check_build(
            "Caddy proxies the wallpaper library to the Service upstream",
            self.wallpapers_endpoint,
        )
        self.check_build(
            "Caddy serves no cache.sammohr.dev route",
            self.no_cache_route,
        )
        self.check_build(
            "Caddy serves the recovery view from the local file server",
            self.local_recovery,
        )
        self.check_build(
            "the recovery entrypoint runs the reader and copyparty read-only on loopback",
            self.copyparty_unit,
        )
        self.check_build(
            "the recovery image build proves the shipped copyparty serves the view",
            self.copyparty_smoke_at_build,
        )
        self.check_build("the Containerfile RUN chains are intact", self.run_chains_intact)
        self.check_build(
            "the core limit is spelled the way systemd reads it",
            self.unit_limits_spelled_right,
        )
        self.check_build(
            "the recovery container keeps the FUSE view visible to copyparty without host namespaces",
            self.reader_mounts_on_the_host,
        )
        self.check_build("Caddy never answers the HTTP-01 challenge", self.http01_never_answered)
        self.check_build("Caddy has no admin API", self.admin_off)
        self.check_build(
            "the MTA-STS name serves the edge policy and nothing else",
            self.mta_sts_policy,
        )
        self.check_build(
            "Caddy serves exactly the ten public names",
            self.exactly_ten_names,
        )
        self.check_build("no site proxies 443", self.no_site_proxies_443)
        self.check_build("no site answers plain HTTP", self.no_plain_http_site)
        self.check_build("Caddy never binds port 80", self.no_port_80)
        self.check(
            "the Caddy environment file is the operator's, at /etc/caddy/site.env",
            self.operator_env_file,
        )
        self.check_build("the Caddyfile ships outside /etc", self.caddyfile_outside_etc)
        self.check_build("the default firewalld zone is drop", self.default_zone_drop)
        self.check("the public zone carries no service", self.public_zone_carries_no_service)
        self.check("443 is the only public service", self.public_zone_ports_are_the_reviewed_two)
        self.check("41641/udp is open for a direct WireGuard path", self.direct_wireguard_open)
        self.check("22 is never accepted from a public interface", self.no_public_ssh)
        self.check(
            "the tailnet interface is the only interface accepted",
            self.tailnet_is_the_only_interface,
        )
        self.check(
            "the public zone accepts ICMP echo, by block inversion",
            self.public_zone_accepts_icmp_echo,
        )
        self.check_build(
            "the shipped zones are parsed by firewalld at build",
            self.zones_parse_at_build,
        )
        self.check("sshd refuses passwords", self.sshd_refuses_passwords)
        self.check("sshd refuses a root password login", self.sshd_refuses_a_root_password)
        self.check_build("every unit the edge needs is enabled", self.units_enabled)
        self.check_build(
            "the image consumes the shared Python runtime and workspace venv",
            self.shared_python_runtime,
        )
        self.check_build(
            "the image ships the rendered containers signature policy",
            self.container_signature_policy,
        )
        self.check_build(
            "no secret, key or operator file is in the image",
            self.no_secret_in_the_image,
        )
        self.check_build(
            "the base is a stream tag and the build records its digest",
            self.base_is_a_stream_tag,
        )
        self.check_build(
            "a pull_request workflow runs this checker on the edge tree",
            self.pull_request_runs_this_checker,
        )
        self.check_build("the daily image update ships", self.image_update_ships)
        self.check_build("every path the units name is created before boot", self.unit_paths)
        self.check_build(
            "the gateway component owns the runtime state", self.materia_owns_edge_runtime
        )
        self.check_build(
            "the edge selects shared sysext support with no edge layer or baseline DDI",
            self.edge_sysext_support,
        )
        self.check_build(
            "the image keeps the boot contract and delegates component units",
            self.image_keeps_the_boot_contract,
        )
        self.check_build(
            "greenboot waits for the first successful Materia sync",
            self.greenboot_waits_for_sync,
        )
        self.check(
            "the file server and reader units start from the Materia component",
            self.materia_units_start_from_component,
        )
        self.check_build(
            "the image labels the Materia scripts directory bin_t",
            self.materia_scripts_labelled_bin_t,
        )

    def http01_never_answered(self) -> bool:
        text = _read(self.caddyfile)
        challenges = len(re.findall(r"(?m)^[ \t]*disable_http_challenge$", text))
        issuers = len(re.findall(r"(?m)^[ \t]*issuer acme \{", text))
        return challenges > 0 and challenges == issuers

    def _run_tail(self) -> None:
        toplevel = self._git_toplevel()
        if toplevel == self.repo:
            self.check_build(
                "the caller delegates the trigger and the boot set still derives",
                self.publish_scope_check,
            )
        else:
            self.note(
                "the caller delegates the trigger and the boot set still derives "
                f"(no checkout at {self.repo}: the derivation reads git)"
            )
        self.note(
            "unattended upgrades are on (runtime: bootc updates the image, T7/T10; "
            "nothing in an image to assert)"
        )
        if self.lint == "no":
            self.note("bootc container lint (disabled by --no-lint)")
        elif shutil.which("bootc") is None:
            self.note(
                "bootc container lint (bootc is not installed; it runs inside the built image)"
            )
        elif self.lint != "yes" and not self._inside_image():
            self.note(
                "bootc container lint (not inside the built image; "
                "run `podman run --rm <image> bootc container lint`)"
            )
        else:
            self.check(
                "bootc container lint passes",
                lambda: subprocess.run(["bootc", "container", "lint"], check=False).returncode == 0,
            )


def run_checks(
    repo: Path,
    *,
    root: Path | None = None,
    lint: str = "auto",
    emitter: Callable[[str], None] = print,
) -> int:
    return EdgeCheck(repo, root=root, lint=lint, emitter=emitter).run()


def _usage(prog: str) -> str:
    return f"usage: {prog} [--root DIR] [--lint|--no-lint]"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root: Path | None = None
    lint = "auto"
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--root":
            if index + 1 >= len(args) or not args[index + 1]:
                print("edge-check: --root needs a directory", file=sys.stderr)
                return 2
            root = Path(args[index + 1])
            index += 2
        elif arg.startswith("--root="):
            value = arg.split("=", 1)[1]
            if not value:
                print("edge-check: --root needs a directory", file=sys.stderr)
                return 2
            root = Path(value)
            index += 1
        elif arg == "--lint":
            lint = "yes"
            index += 1
        elif arg == "--no-lint":
            lint = "no"
            index += 1
        elif arg in ("-h", "--help"):
            print(_usage(Path(sys.argv[0]).name))
            return 0
        else:
            print(f"edge-check: unknown argument {arg} (try --help)", file=sys.stderr)
            return 2
    if root is not None and not root.is_dir():
        print(f"edge-check: no such root: {root}", file=sys.stderr)
        return 2
    here = Path(__file__).resolve()
    repo = here.parents[6] if len(here.parents) > 6 else Path("/")
    if not (repo / "units/hosts/edge").is_dir():
        repo = next(
            (
                parent
                for parent in here.parents
                if (parent / "units/hosts/edge/src/homelab/edge/check.py").is_file()
            ),
            repo,
        )
    return run_checks(repo, root=root, lint=lint)


if __name__ == "__main__":
    raise SystemExit(main())
