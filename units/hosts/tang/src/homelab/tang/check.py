"""Static checks for the tang host unit image.

The check reads files only -- no container build, registry or credentials -- and
covers the arm64 Fedora IoT base, the vendored Tailscale pin, the shared
python-base/runtime venv, the Tang listeners and their allowlists, the hardened
sshd/firewalld/tmpfiles/hostname files, the ignition facts, the stage-only
update window, the greenboot assertion and the signature policy the host trusts
its own updates with.

Runnable as ``python3 -m homelab.tang.check`` with stdlib only, or with
``--root DIR`` for a fixture tree. The default root is derived from this
module's location in the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

PIN_BASE = re.compile(r"^quay\.io/fedora/fedora-iot:[0-9]+-aarch64$")
PIN_TAILSCALE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
PIN_SHA256 = re.compile(r"^[0-9a-f]{64}$")
PIN_RAW_URL = re.compile(
    r"^https://download\.fedoraproject\.org/pub/alt/iot/[0-9]+/IoT/aarch64/images/"
    r"Fedora-IoT-raw-[0-9]+-[0-9.]+\.aarch64\.raw\.xz$"
)
SECRET_PATTERN = re.compile(rb"BEGIN [A-Z ]*PRIVATE KEY|tskey-|AGE-SECRET-KEY")
LISTEN_LINE = "ListenStream=7654"
ALLOW_LINE = "IPAddressAllow=127.0.0.1/32 10.0.0.125/32 10.0.0.135/32"
POLICY_KEY_PATH = "/etc/pki/containers/homelab.pub"
REPO_NAMES = ("ghcr.io/smores56/homelab", "ghcr.io/smores56/homelab-platform")


class Reporter:
    """Print ok/FAIL rows and count the verdicts."""

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def ok(self, name: str) -> None:
        self.passed += 1
        print(f"ok   {name}")

    def fail(self, name: str, detail: str = "") -> None:
        self.failed += 1
        print(f"FAIL {name}")
        if detail:
            print("\n".join(f"     {line}" for line in detail.splitlines()))

    def skip(self, name: str, reason: str) -> None:
        print(f"skip {name} ({reason})")

    def summary(self) -> str:
        return f"\n{self.passed} passed, {self.failed} failed"


def _default_root() -> Path:
    # .../units/hosts/tang/src/homelab/tang/check.py -> repository root
    return Path(__file__).resolve().parents[6]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _lines(path: Path) -> list[str]:
    return _read(path).splitlines()


def _check(reporter: Reporter, name: str, condition: bool, detail: str = "") -> bool:
    if condition:
        reporter.ok(name)
    else:
        reporter.fail(name, detail)
    return condition


def _read_shell_vars(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        def expand(match: re.Match[str]) -> str:
            name = match.group(1) or match.group(2)
            return values.get(name, "")

        value = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", expand, value)
        values[key] = value
    return values


def _lan_zone_ok(path: Path) -> bool:
    try:
        zone = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return False
    tang_sources: set[str] = set()
    has_ssh = False
    for rule in zone.findall("rule"):
        if rule.find("accept") is None:
            continue
        source = rule.find("source")
        port = rule.find("port")
        service = rule.find("service")
        if (
            source is not None
            and port is not None
            and port.get("port") == "7654"
            and port.get("protocol") == "tcp"
        ):
            tang_sources.add(source.get("address", ""))
        if service is not None and service.get("name") == "ssh":
            has_ssh = True
    return {"10.0.0.125/32", "10.0.0.135/32"} <= tang_sources and has_ssh


def _first_key_path(table: object, repo: str) -> object:
    if not isinstance(table, dict):
        return None
    entries = table.get(repo)
    if not isinstance(entries, list) or not entries:
        return None
    first = entries[0]
    return first.get("keyPath") if isinstance(first, dict) else None


def _check_pins(reporter: Reporter, root: Path) -> None:
    pins_name = "the base is a Fedora IoT arm64 release tag and Tailscale is hash-pinned"
    media_name = "the install media is pinned by URL and sha256"
    pins_path = root / "units/hosts/tang/state/pins.env"
    try:
        pins = _read_shell_vars(pins_path)
    except OSError as error:
        reporter.fail(pins_name, str(error))
        reporter.fail(media_name, str(error))
        return
    base = pins.get("BASE_IMAGE", "")
    tailscale_version = pins.get("TAILSCALE_VERSION", "")
    tailscale_sha = pins.get("TAILSCALE_SHA256_ARM64", "")
    _check(
        reporter,
        pins_name,
        bool(
            PIN_BASE.fullmatch(base)
            and PIN_TAILSCALE_VERSION.fullmatch(tailscale_version)
            and PIN_SHA256.fullmatch(tailscale_sha)
        ),
        f"BASE_IMAGE={base} TAILSCALE_VERSION={tailscale_version} "
        f"TAILSCALE_SHA256_ARM64={tailscale_sha}",
    )
    raw_url = pins.get("FEDORA_IOT_RAW_URL", "")
    raw_sha = pins.get("FEDORA_IOT_RAW_SHA256", "")
    _check(
        reporter,
        media_name,
        bool(PIN_RAW_URL.fullmatch(raw_url) and PIN_SHA256.fullmatch(raw_sha)),
        f"FEDORA_IOT_RAW_URL={raw_url} FEDORA_IOT_RAW_SHA256={raw_sha}",
    )


def _check_containerfile(reporter: Reporter, root: Path, containerfile: str) -> None:
    row = "the Containerfile installs tang and verifies the arm64 tarball's hash"
    install_match = re.search(
        r"dnf5 -y --setopt=install_weak_deps=False install ([^;\\\n]+)", containerfile
    )
    packages = install_match.group(1).split() if install_match else []
    _check(
        reporter,
        row,
        bool(
            packages == ["tang"]
            and "tailscale_${TAILSCALE_VERSION}_arm64.tgz" in containerfile
            and "sha256sum -c -" in containerfile
            and 'test "$(uname -m)" = aarch64' in containerfile
        ),
        f"dnf packages={packages}",
    )
    _check(
        reporter,
        "no distro python3 or jq is installed",
        not re.search(r"dnf5[^\n]*install[^\n]*\b(?:python3|jq)\b", containerfile),
        "the final image takes Python from units/python-base and renders policy with it",
    )


def _check_image_content(reporter: Reporter, root: Path, containerfile: str) -> None:
    rootfs = root / "units/hosts/tang/state/rootfs"
    jwks = sorted(rootfs.rglob("*.jwk")) if rootfs.is_dir() else []
    authkeys = (
        sorted(path for path in rootfs.rglob("*") if "authkey" in path.name)
        if rootfs.is_dir()
        else []
    )
    _check(
        reporter,
        "no Tang key and no auth key is image content, and the build proves it",
        bool(
            rootfs.is_dir()
            and not jwks
            and not authkeys
            and 'test -z "$(find /var/db/tang -name' in containerfile
            and "test ! -e /etc/homelab/tailscale-authkey" in containerfile
        ),
        f"jwks={jwks} authkeys={authkeys}",
    )
    hits: list[str] = []
    if rootfs.is_dir():
        for path in sorted(rootfs.rglob("*")):
            if not path.is_file():
                continue
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if SECRET_PATTERN.search(data):
                hits.append(str(path.relative_to(root)))
    _check(reporter, "no private key or token in the tree", not hits, "\n".join(hits))


def _check_rootfs(reporter: Reporter, root: Path) -> None:
    rootfs = root / "units/hosts/tang/state/rootfs"
    systemd = rootfs / "etc/systemd/system"
    port = systemd / "tangd.socket.d/10-port.conf"
    port_lines = _lines(port)
    _check(
        reporter,
        "the socket resets ListenStream before moving Tang to 7654",
        "ListenStream=" in port_lines and LISTEN_LINE in port_lines,
        f"{port}",
    )
    allow_ok = True
    for dropin in (
        systemd / "tangd.socket.d/20-allow.conf",
        systemd / "tangd@.service.d/20-allow.conf",
    ):
        lines = _lines(dropin)
        allow_ok = allow_ok and "IPAddressDeny=any" in lines and ALLOW_LINE in lines
    _check(
        reporter,
        "the socket and the per-connection instance allow loopback and both smortress addresses",
        allow_ok,
    )

    sshd_text = _read(rootfs / "etc/ssh/sshd_config.d/10-hardening.conf")
    directives = {
        line.strip()
        for line in sshd_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    required_sshd = {
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
        "PubkeyAuthentication yes",
        "AllowUsers smores",
    }
    _check(
        reporter,
        "the sshd policy is key-only, no root and allows only smores",
        required_sshd <= directives,
        f"missing={sorted(required_sshd - directives)}",
    )

    hostname = _read(rootfs / "etc/hostname").strip()
    tmpfiles = rootfs / "etc/tmpfiles.d/homelab.conf"
    _check(
        reporter,
        "the hostname is smorespi and the tmpfiles fragment ships",
        hostname == "smorespi" and tmpfiles.is_file(),
        f"hostname={hostname!r} tmpfiles={tmpfiles.is_file()}",
    )

    zones = rootfs / "etc/firewalld/zones"
    lan = zones / "lan.xml"
    tailscale = zones / "tailscale.xml"
    _check(
        reporter,
        "the LAN zone opens 7654 to the two smortress addresses and ssh to the LAN",
        _lan_zone_ok(lan),
        f"{lan}",
    )
    tail_text = _read(tailscale)
    interfaces = sum(_read(path).count("<interface") for path in sorted(zones.glob("*.xml")))
    _check(
        reporter,
        "the tailnet zone is ssh only and is the only interface anyone declares",
        bool(
            "7654" not in tail_text
            and '<interface name="tailscale0"/>' in tail_text
            and '<service name="ssh"/>' in tail_text
            and interfaces == 1
        ),
        f"interfaces={interfaces}",
    )


def _check_ignition(reporter: Reporter, root: Path) -> None:
    ignition = _read(root / "units/hosts/tang/state/ignition/tang.bu")
    placeholders = ("__SMORES_PIV_9A_KEY__", "__SMORESNET_PSK__", "__SMORES_PASSWORD_HASH__")
    ok = (
        all(ignition.count(placeholder) == 1 for placeholder in placeholders)
        and "- name: smores" in ignition
        and "- wheel" in ignition
        and "path: /etc/NetworkManager/system-connections/SmoresNet.nmconnection" in ignition
        and "zone=lan" in ignition
        and "ssid=SmoresNet" in ignition
        and "psk=__SMORESNET_PSK__" in ignition
        and bool(re.search(r"- name: sshd\.service\n\s+enabled: true", ignition))
        and bool(re.search(r"- name: tangd\.socket\n\s+enabled: true", ignition))
    )
    _check(
        reporter,
        "the ignition template carries the operator placeholders, smores account, "
        "lan WiFi profile and enabled units",
        ok,
    )


def _check_plane(reporter: Reporter, root: Path, containerfile: str) -> None:
    platform_units = root / "units/platform/state/systemd/units"
    templates = ("image-update*.in", "tailscale-up.service.in", "firewall-tailscale.service.in")
    with tempfile.TemporaryDirectory() as scratch:
        base = Path(scratch)
        template_dir = base / "templates"
        plane = base / "plane"
        template_dir.mkdir()
        plane.mkdir()
        for pattern in templates:
            for source in sorted(platform_units.glob(pattern)):
                shutil.copy2(source, template_dir / source.name)
        script = root / "units/platform/src/homelab/platform/render_units.py"
        facts = root / "units/platform/state/hosts.d/tang.env"
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--facts",
                    str(facts),
                    "--templates",
                    str(template_dir),
                    "--out",
                    str(plane),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as error:
            proc = None
            detail = str(error)
        else:
            detail = (proc.stdout + proc.stderr).strip()
        rendered = bool(
            proc is not None
            and proc.returncode == 0
            and (plane / "tailscale-up.service").is_file()
            and (plane / "firewall-tailscale.service").is_file()
            and (plane / "image-update.service").is_file()
            and (plane / "image-update.timer").is_file()
        )
        _check(reporter, "the plane renders this host's set", rendered, detail)

        join = _read(plane / "tailscale-up.service")
        join_lines = join.splitlines()
        join_ok = (
            "ExecStart=/usr/bin/tailscale up --hostname=smorespi --accept-routes=false "
            "--ssh=false --auth-key=file:${CREDENTIALS_DIRECTORY}/tailscale-authkey"
            in join_lines
            and "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey" in join_lines
            and "ConditionPathExists=!/var/lib/homelab/tailscale-enrolled" in join_lines
            and "ExecStart=/usr/bin/touch /var/lib/homelab/tailscale-enrolled" in join_lines
            and not re.search(r"(?m)^ExecStart(=|Pre=|Post=).*(--advertise-tags|--operator)", join)
        )
        _check(
            reporter,
            "the join renders smorespi, the operator's key and the enrollment marker",
            join_ok,
        )

        bind = _read(plane / "firewall-tailscale.service").splitlines()
        bind_ok = (
            "ExecStart=/usr/libexec/firewall-bind tailscale" in bind
            and "After=firewalld.service tailscaled.service tailscale-up.service" in bind
            and "ConditionPathExists=/var/lib/homelab/tailscale-enrolled" in bind
        )
        _check(
            reporter,
            "the bind unit runs the helper for the tailscale zone after the join",
            bind_ok,
        )

        update = _read(plane / "image-update.service")
        update_lines = update.splitlines()
        timer = _read(plane / "image-update.timer")
        timer_lines = timer.splitlines()
        update_ok = (
            "ExecStart=/usr/bin/bootc upgrade" in update_lines
            and not re.search(
                r"(?m)^ExecStart(=|Pre=|Post=).*(--apply|--reboot|/usr/bin/reboot|systemctl reboot)",
                update,
            )
            and any(re.match(r"^OnCalendar=Sun ", line) for line in timer_lines)
            and "Persistent=true" in timer_lines
            and "RandomizedDelaySec=15m" in timer_lines
            and "systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer"
            in containerfile
            and "image-update.timer" in containerfile
            and "tangd.socket tailscaled.service tailscale-up.service" in containerfile
        )
        _check(
            reporter,
            "the update unit only stages a deployment, and the build enables it while "
            "masking both updaters",
            update_ok,
        )


def _check_greenboot(reporter: Reporter, root: Path, containerfile: str) -> None:
    assertion = _read(root / "units/platform/state/greenboot/assertions.d/tang/10-health.sh")
    _check(
        reporter,
        "greenboot's tang assertion defines assertions() and checks the advert once keys exist",
        bool(
            assertion
            and re.search(r"(?m)^assertions\(\)", assertion)
            and re.search(r"(?m)^check_name=", assertion)
            and re.search(r"(?m)^budget=", assertion)
            and "no keys staged yet" in assertion
            and "tang-show-keys 7654" in assertion
            and "/etc/homelab/expected-thumbprint" in assertion
        ),
        "units/platform/state/greenboot/assertions.d/tang/10-health.sh",
    )
    _check(
        reporter,
        "the Containerfile installs the greenboot runner at "
        "/etc/greenboot/check/required.d/10-health.sh",
        "units/platform/state/greenboot/required.d/10-health.sh" in containerfile
        and "/etc/greenboot/check/required.d/10-health.sh" in containerfile,
    )


def _check_policy(reporter: Reporter, root: Path, containerfile: str) -> None:
    containers = root / "units/platform/state/containers"
    row = "the host rejects by default and trusts only the homelab repository under the tang key"
    try:
        base = json.loads((containers / "policy.json").read_text(encoding="utf-8"))
        table = json.loads((containers / "policy.d/tang.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        reporter.fail(row, str(error))
        return
    transports = base.get("transports", {}) if isinstance(base, dict) else {}
    rendered = (
        {
            **base,
            "transports": {"docker": table, **transports}
            if isinstance(transports, dict)
            else {"docker": table},
        }
        if isinstance(base, dict)
        else {}
    )
    default = rendered.get("default") if isinstance(rendered, dict) else None
    docker = rendered.get("transports", {}).get("docker", {}) if isinstance(rendered, dict) else {}
    ok = (
        all(_first_key_path(table, repo) == POLICY_KEY_PATH for repo in REPO_NAMES)
        and isinstance(default, list)
        and bool(default)
        and isinstance(default[0], dict)
        and default[0].get("type") == "reject"
        and isinstance(docker, dict)
        and "" not in docker
        and "policy.d/tang.json" in containerfile
        and "/etc/containers/policy.json" in containerfile
        and POLICY_KEY_PATH in containerfile
    )
    _check(reporter, row, ok)


def _check_build_assertions(reporter: Reporter, containerfile: str) -> None:
    required = (
        "grep -qxF 'ListenStream=' /etc/systemd/system/tangd.socket.d/10-port.conf",
        '<port port="7654" protocol="tcp"/>',
        '! grep -qF \'<port port="7654" protocol="tcp"/>\' /etc/firewalld/zones/tailscale.xml',
        "test -x /usr/bin/tailscaled",
        "test -x /usr/libexec/expected-thumbprint",
        "test -x /usr/libexec/firewall-bind",
        "test -x /usr/libexec/homelab/venv/bin/python",
        "test -x /usr/libexec/homelab/python/current/bin/python3.14",
        "test ! -e /etc/homelab/tailscale-authkey",
        "test -z \"$(find /var/db/tang -name '*.jwk' -print -quit)\"",
        "test -e /etc/systemd/system/timers.target.wants/image-update.timer",
        "test -e /usr/lib/systemd/system/image-update.service",
        "ExecStart=/usr/bin/bootc upgrade",
        "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey",
        "deploy-page@.service",
        "bootc-fetch-apply-updates.timer",
        'policy["default"][0]["type"] == "reject"',
    )
    missing = [needle for needle in required if needle not in containerfile]
    _check(
        reporter,
        "the image build asserts the boot contract, shared runtime and rendered units",
        not missing,
        "\n".join(f"missing: {needle}" for needle in missing),
    )


def _check_runtime(reporter: Reporter, root: Path, containerfile: str) -> None:
    _check(
        reporter,
        "the Containerfile consumes the shared python-base runtime and builds the workspace venv",
        bool(
            "ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest" in containerfile
            and "FROM ${PYTHON_BASE_IMAGE} AS python-runtime" in containerfile
            and "uv sync --frozen --package homelab-tang --no-dev --no-editable" in containerfile
            and "UV_PROJECT_ENVIRONMENT=/usr/libexec/homelab/venv" in containerfile
            and "COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python"
            in containerfile
            and "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
            in containerfile
            and "PATH=/usr/libexec/homelab/venv/bin:/usr/libexec/homelab/python/current/bin"
            in containerfile
        ),
    )
    shim = _read(root / "units/hosts/tang/state/rootfs/usr/libexec/firewall-bind")
    non_comment = [
        line for line in shim.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]
    _check(
        reporter,
        "the boot shims and validation exec the installed venv Python",
        bool(
            shim.startswith("#!/bin/sh\n")
            and non_comment
            == ['exec /usr/libexec/homelab/venv/bin/python -m homelab.tang.firewall_bind "$@"']
            and "/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli expected-thumbprint"
            in containerfile
            and "/usr/libexec/homelab/venv/bin/python /run/build/units/render_units.py"
            in containerfile
            and "PYTHONPATH=/usr/lib/homelab/tooling-src" not in containerfile
            and not re.search(r"(?m)^RUN python3 ", containerfile)
        ),
    )


def _check_publish(reporter: Reporter, root: Path, containerfile: str) -> None:
    del containerfile
    name = "the caller is a thin trigger that asks the shared definition for tang"
    workflow = root / ".github/workflows/publish-tang-image.yml"
    if not workflow.is_file():
        reporter.fail(name, f"{workflow} is missing")
        return
    text = _read(workflow)
    _check(
        reporter,
        name,
        bool(
            re.search(r"(?m)^\s+image: tang$", text)
            and "uses: ./.github/workflows/publish-bootc.yml" in text
        ),
    )

    scope_name = "the caller delegates the trigger and the boot set still derives"
    try:
        checkout_proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        checkout_proc = None
    checkout = (
        checkout_proc.stdout.strip() if checkout_proc and checkout_proc.returncode == 0 else ""
    )
    if not checkout or Path(checkout).resolve() != root.resolve():
        reporter.skip(scope_name, f"no checkout at {root}: the derivation reads git")
        return
    env = os.environ.copy()
    tooling_src = str(root / "units/tooling/src")
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{tooling_src}{os.pathsep}{existing}" if existing else tooling_src
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "homelab.tooling.cli",
                "publish-scope",
                "--host",
                "tang",
                "--check",
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        reporter.fail(scope_name, str(error))
        return
    _check(reporter, scope_name, proc.returncode == 0, (proc.stdout + proc.stderr).strip())


def run_checks(root: Path, reporter: Reporter) -> None:
    containerfile = _read(root / "units/hosts/tang/image/Containerfile")
    _check_pins(reporter, root)
    _check_containerfile(reporter, root, containerfile)
    _check_image_content(reporter, root, containerfile)
    _check_rootfs(reporter, root)
    _check_ignition(reporter, root)
    _check_plane(reporter, root, containerfile)
    _check_greenboot(reporter, root, containerfile)
    _check_policy(reporter, root, containerfile)
    _check_build_assertions(reporter, containerfile)
    _check_runtime(reporter, root, containerfile)
    _check_publish(reporter, root, containerfile)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="homelab.tang.check",
        description="Run the tang host unit's static checks.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root to check (default: derived from this module's location)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root is not None else _default_root()
    reporter = Reporter()
    run_checks(root, reporter)
    print(reporter.summary())
    return 0 if reporter.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
