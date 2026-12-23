"""Static checks for the laptop image and host unit.

No container build, no registry, no credentials: everything here reads files.
The root defaults to this package's owning unit directory (``units/hosts/laptop``);
``--root DIR`` points it at a fixture copy of that unit root.

    python3 -m homelab.laptop.check
    python3 -m homelab.laptop.check --root /path/to/units/hosts/laptop
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

from homelab.tooling.home_layout import home

TILDE_HOME = "~" + "/"
PAM_SUDO_EXPECTED = [
    "auth required                   pam_faillock.so preauth deny=5 unlock_time=300",
    (
        "auth [success=2 default=ignore] pam_u2f.so authfile=/etc/u2f_mappings "
        "cue userpresence=1 pinverification=0"
    ),
    "auth [success=1 default=ignore] pam_unix.so try_first_pass",
    "auth [default=die]              pam_faillock.so authfail deny=5 unlock_time=300",
    "auth sufficient                 pam_faillock.so authsucc deny=5 unlock_time=300",
    "account    include system-auth",
    "password   include system-auth",
    "session    optional pam_keyinit.so revoke",
    "session    required  pam_limits.so",
    "session    include system-auth",
]

SUDOERS_GATE_EXPECTED = [
    "Defaults timestamp_timeout=30",
    "Defaults timestamp_type=tty",
    "Defaults log_subcmds",
]

SHIM_FILES = [
    "state/rootfs/usr/libexec/bootc-update-reminder",
    "state/rootfs/usr/libexec/dp-edid-reprobe",
    "state/rootfs/usr/libexec/firewall-zones",
    "state/rootfs/usr/bin/homelab-tooling",
    "state/rootfs/usr/bin/start-session",
    "state/scripts/sysext-update.sh",
]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def directives(text: str) -> list[str]:
    """Config lines without comments or blanks."""

    return [
        line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]


def has_line(text: str, expected: str) -> bool:
    return expected in text.splitlines()


def line_number(text: str, pattern: str) -> int:
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        if re.search(pattern, line):
            return number
    return 0


def parse_shell_env(text: str) -> dict[str, str] | None:
    """Parse the literal KEY=VALUE shell env files used by pins and host facts."""

    values: dict[str, str] = {}
    variable = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", line)
        if match is None:
            return None
        key, value = match.group(1), match.group(2).strip()
        quote = ""
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            quote = value[0]
            value = value[1:-1]
        if quote != "'":
            pieces: list[str] = []
            position = 0
            for reference in variable.finditer(value):
                name = reference.group(1) or reference.group(2)
                if name not in values:
                    return None
                pieces.append(value[position : reference.start()])
                pieces.append(values[name])
                position = reference.end()
            pieces.append(value[position:])
            value = "".join(pieces)
        values[key] = value
    return values


def load_env(path: Path) -> dict[str, str] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return parse_shell_env(text)


class Context:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.repo = root.parents[2] if len(root.parents) > 2 else root.parent
        self.passed = 0
        self.failed = 0

    def unit(self, rel: str) -> Path:
        return self.root / rel

    def repo_path(self, rel: str) -> Path:
        return self.repo / rel

    def text(self, rel: str) -> str:
        target = self.unit(rel)
        if rel == "image/Containerfile" and not target.is_file():
            try:
                from homelab.tooling.modules import render_host_text

                return render_host_text(self.repo, "laptop")
            except Exception:
                old = self.repo / "units/hosts/laptop/image/Containerfile"
                if old.is_file():
                    return _read(old)
                return ""
        return _read(target)

    def repo_text(self, rel: str) -> str:
        return _read(self.repo_path(rel))

    def exists(self, rel: str) -> bool:
        return self.unit(rel).exists()

    def record(self, condition: bool, label: str, detail: str = "") -> None:
        if condition:
            self.passed += 1
            print(f"ok   {label}")
            return
        self.failed += 1
        print(f"FAIL {label}")
        if detail:
            for line in detail.splitlines():
                print(f"     {line}")


DESKTOP_LAYER = "laptop-desktop-runtime"
SESSION_LAYER = "laptop-session-apps"
CREDENTIAL_LAYER = "laptop-credential-apps"
NETWORK_LAYER = "laptop-network"
LAYER_NAMES = (DESKTOP_LAYER, SESSION_LAYER, CREDENTIAL_LAYER, NETWORK_LAYER)


def _layer_rel(layer: str, *parts: str) -> str:
    return "/".join(("state/sysext/layers", layer, *parts))


def _layer_manifest(ctx: Context, layer: str) -> dict[str, object]:
    try:
        data = tomllib.loads(ctx.text(_layer_rel(layer, "manifest.toml")))
    except (tomllib.TOMLDecodeError, AttributeError):
        return {}
    return data if isinstance(data, dict) else {}


def _layer_packages(ctx: Context, layer: str) -> list[str]:
    return sorted(
        line.strip()
        for line in ctx.text(_layer_rel(layer, "packages.txt")).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )


def _layer_payload(ctx: Context, layer: str) -> str:
    return ctx.text(_layer_rel(layer, "payload.tsv"))


def _manifest_units(manifest: dict[str, object], key: str) -> list[str]:
    raw = manifest.get(key, [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, str)]


def _walk_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(child for child in sorted(path.rglob("*")) if child.is_file())
        elif path.is_file():
            files.append(path)
    return files


def _contains_any(paths: list[Path], pattern: str) -> list[str]:
    regex = re.compile(pattern)
    hits: list[str] = []
    for path in _walk_files(paths):
        if regex.search(_read(path)):
            hits.append(str(path))
    return hits


def check_boot(ctx: Context) -> None:
    seed = "state/rootfs/usr/share/homelab/grub/custom.cfg"
    tmpfiles = ctx.text("state/rootfs/usr/lib/tmpfiles.d/homelab.conf")
    containerfile = ctx.text("image/Containerfile")
    condition = (
        has_line(
            tmpfiles,
            "C /boot/grub2/custom.cfg 0644 - - - /usr/share/homelab/grub/custom.cfg",
        )
        and has_line(ctx.text(seed), "set timeout_style=hidden")
        and has_line(ctx.text(seed), "set timeout=0")
        and "usr/lib/bootupd/grub2-static/configs.d/41_custom.cfg" in containerfile
    )
    ctx.record(
        condition,
        "the hidden boot menu rides on bootupd's 41_custom and is seeded only when absent",
    )


def check_containerfile(ctx: Context) -> None:
    containerfile = ctx.text("image/Containerfile")
    lines = containerfile.splitlines()
    froms = [line for line in lines if line.startswith("FROM ")]

    ctx.record(
        has_line(containerfile, "FROM ${BASE_IMAGE}"),
        "Containerfile builds from the base argument",
    )
    expected_froms = {
        "FROM ${PYTHON_BASE_IMAGE} AS python-runtime",
        "FROM ${BASE_IMAGE}",
    }
    ctx.record(
        len(froms) == 2 and set(froms) == expected_froms,
        "Containerfile has one bootc base stage plus the shared python-runtime stage",
        "\n".join(froms),
    )
    ctx.record(
        not re.search(r"(^|[^/-])dnf\s", containerfile, re.MULTILINE),
        "Containerfile uses dnf5, not dnf",
    )
    ctx.record(
        "bootc container lint" in containerfile,
        "Containerfile runs bootc container lint",
    )
    ctx.record(
        not re.search(r"curl .*\|\s*(ba)?sh", containerfile),
        "Containerfile never pipes curl into a shell",
    )
    ctx.record(
        has_line(containerfile, "ARG BASE_DIGEST"),
        "the Containerfile takes the resolved base digest as a build arg",
        "without it the build has no digest to record",
    )
    ctx.record(
        'org.opencontainers.image.base.name="${BASE_IMAGE}"' in containerfile
        and 'org.opencontainers.image.base.digest="${BASE_DIGEST}"' in containerfile,
        "the Containerfile labels its base name and digest",
    )
    ctx.record(
        "*@sha256:*)" in containerfile and "quay.io/fedora/fedora-bootc:latest)" in containerfile,
        "the build refuses a base digest and a latest tag",
    )

    python_base_declared = re.search(
        r"^ARG PYTHON_BASE_IMAGE=.*python-base", containerfile, re.MULTILINE
    )
    ctx.record(
        python_base_declared is not None
        and has_line(containerfile, "FROM ${PYTHON_BASE_IMAGE} AS python-runtime"),
        "the image consumes the published shared python-base runtime",
    )
    ctx.record(
        "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable" in containerfile
        and "COPY --from=python-runtime /usr/libexec/homelab/python /usr/libexec/homelab/python"
        in containerfile
        and "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
        in containerfile
        and "site-packages/homelab/boot_helper" in containerfile
        and "find /usr/libexec/homelab/venv -name 'check*.py'" in containerfile
        and "site-packages/homelab/tooling" in containerfile,
        "the boot-helper closure is built in the python-runtime stage and copied into the image",
    )
    ctx.record(
        re.search(r"^ENV PATH=.*usr/libexec/homelab/venv/bin", containerfile, re.MULTILINE)
        is not None
        and not ctx.exists("state/rootfs/usr/bin/homelab-tooling")
        and "test ! -e /usr/bin/homelab-tooling" in containerfile
        and "homelab.tooling.cli" not in containerfile
        and "homelab.laptop.check" not in containerfile,
        "the image sets the helper venv on PATH and ships no homelab-tooling shim",
    )
    ctx.record(
        "/usr/lib/homelab/tooling-src" not in containerfile and "PYTHONPATH=" not in containerfile,
        "the image carries no tooling source tree or PYTHONPATH assumption",
    )

    build_program = ctx.repo_text("units/tooling/src/homelab/tooling/images.py")
    ctx.record(
        'f"docker://{base_image}"' in build_program
        and 'f"BASE_DIGEST={base_digest}"' in build_program,
        "the build program resolves the base digest and passes it",
    )

    publish_workflow = ctx.repo_text(".github/workflows/publish.yml")
    bootc_workflow = ctx.repo_text(".github/workflows/publish-bootc.yml")
    planner = ctx.repo_text("units/tooling/src/homelab/tooling/ci_plan.py")
    caller_ok = (
        "units/hosts/laptop/state/pins.env" in planner
        and "BASE_IMAGE" in planner
        and '"skopeo"' in planner
        and "{{.Digest}}" in planner
        and "plan-publish" in publish_workflow
        and "uses: ./.github/workflows/publish-bootc.yml" in publish_workflow
        and "base_digest: ${{ matrix.base_digest }}" in publish_workflow
        and "BASE_DIGEST: ${{ inputs.base_digest }}" in bootc_workflow
        and "BASE_DIGEST=$BASE_DIGEST" in bootc_workflow
        and "GITHUB_ENV" in bootc_workflow
        and re.search(
            r"laptop\)[^\n]*pins\.env[^\n]*base=\$BASE_IMAGE",
            bootc_workflow,
        )
        is not None
        and 'build-image "$IMAGE"' in bootc_workflow
    )
    ctx.record(
        caller_ok,
        "the umbrella publish plan resolves this host's base and the shared definition "
        "builds through it",
        "the publish plan or publish-bootc.yml stopped resolving this host's base and "
        "building through the one program",
    )

    ctx.record(
        "render_host_text(repo, host)" in build_program
        and "stage_build_context" in build_program
        and "tempfile.TemporaryDirectory" in build_program
        and "str(containerfile)" in build_program,
        "the build program renders the host into a temporary build context",
        "build-image must render from modules into a temporary context; "
        "no rendered Containerfile is checked in",
    )

    ignore_text = ctx.repo_text(".containerignore")
    ctx.record(
        has_line(ignore_text, "units/tofu/state/.terraform"),
        "the repository-root build context ignores units/tofu/state/.terraform",
        f"{ctx.repo_path('.containerignore')} is missing or does not exclude the tofu "
        "provider cache",
    )

    code_lines = "\n".join(line for line in lines if not line.lstrip().startswith("#")).lower()
    removed_packages = re.search(
        r"(^|\s)(imagemagick|jq|syncthing|wl-clipboard|fuse|fuse-libs|zellij)(\s|;|\\)",
        code_lines,
        re.MULTILINE,
    )
    ctx.record(
        removed_packages is None
        and "test ! -e /usr/bin/wl-copy" in containerfile
        and "test ! -e /usr/bin/wl-paste" in containerfile
        and "test ! -e /usr/lib64/libfuse.so.2" in containerfile
        and "test ! -e /usr/bin/fusermount" in containerfile
        and not ctx.exists(_layer_rel(SESSION_LAYER, "zellij.env")),
        "the bootc image carries none of the moved user tools, the AppImage FUSE2 pair, or the old Zellij layer pin",
        removed_packages.group(0) if removed_packages is not None else "",
    )

    tmpfiles = ctx.text("state/rootfs/usr/lib/tmpfiles.d/homelab.conf")
    flatpak_ok = (
        re.search(r"^[ \t]+(?:.* )?flatpak[ ;\\]", containerfile, re.MULTILINE) is not None
        and has_line(tmpfiles, "d /var/lib/flatpak 0755 root root -")
        and "test -x /usr/bin/flatpak" in containerfile
        and "rm -f /usr/share/polkit-1/rules.d/org.freedesktop.Flatpak.rules" in containerfile
        and "org.freedesktop.Flatpak.SystemHelper.service" in containerfile
        and "flatpak-system-helper.service" in containerfile
        and r"grep -rlq 'org\.freedesktop\.Flatpak' /usr/share/polkit-1/rules.d" in containerfile
        and "readlink /etc/systemd/system/flatpak-system-helper.service" in containerfile
    )
    ctx.record(
        flatpak_ok,
        "the image installs Flatpak, declares its state directory and disables "
        "system-scope installs",
    )

    moved_gui = re.search(
        r"rpmfusion|steam|discord|krita|vlc|transmission|evince|thunderbird|thunar|tumbler",
        code_lines,
    )
    ctx.record(
        moved_gui is None,
        "the image carries no RPM Fusion setup or moved native GUI apps",
    )
    moved_stack = re.search(
        r"noctalia|umbriel-nightly|xdg-desktop-portal-umbriel|ghostty|luciole|adw-gtk3-theme|"
        r"pipewire|wireplumber|alsa-ucm|speech-dispatcher|mesa-dri-drivers|libva-intel-media-driver|"
        r"default-fonts-core-sans|gsettings-desktop-schemas|gnome-keyring|libsecret|"
        r"gtk4-layer-shell|ncurses-term|gvfs|udisks2|power-profiles-daemon|thermald|upower|"
        r"libinput|xdg-user-dirs|xdg-utils|xwayland-satellite|xorg-x11-server-xwayland|"
        r"dbus-tools|terra-release|terra-gpg-keys|download --arch=\"\$\(uname -m\)\".*--resolve",
        code_lines,
    )
    ctx.record(
        moved_stack is None
        and "COPY units/hosts/laptop/state/sysext/packages.txt" not in containerfile,
        "the bootc image carries none of the desktop/session/credential/network runtime "
        "stack or the old Terra closure transaction",
        moved_stack.group(0) if moved_stack is not None else "",
    )
    ctx.record(
        "test -x /usr/bin/notify-send" in containerfile
        and "test ! -e /usr/bin/wl-copy" in containerfile
        and "test ! -e /usr/bin/wl-paste" in containerfile,
        "the reminder notifier stays in the image and the clipboards are not bootc packages",
    )


def check_display(ctx: Context) -> None:
    unit = ctx.text("state/rootfs/usr/lib/systemd/system/dp-edid-reprobe.service")
    dropin = ctx.text(
        "state/rootfs/usr/lib/systemd/system/greetd.service.d/10-dp-edid-reprobe.conf"
    )
    containerfile = ctx.text("image/Containerfile")
    boot_probe = (
        has_line(unit, "ExecStart=/usr/libexec/dp-edid-reprobe")
        and has_line(unit, "Type=oneshot")
        and has_line(unit, "Before=greetd.service")
        and has_line(unit, "WantedBy=graphical.target")
        and re.search(r"^[A-Za-z]+=.*systemd-udev-settle", unit, re.MULTILINE) is None
        and has_line(dropin, "Wants=dp-edid-reprobe.service")
        and has_line(dropin, "After=dp-edid-reprobe.service")
        and re.search(r"^ +dp-edid-reprobe\.service \\$", containerfile, re.MULTILINE) is not None
    )
    ctx.record(
        boot_probe,
        "the DP EDID re-probe is a boot oneshot that greetd always waits for",
    )

    shim = ctx.unit("state/rootfs/usr/libexec/dp-edid-reprobe")
    shim_text = _read(shim)
    reprobe_ok = (
        shim.is_file()
        and os.access(shim, os.X_OK)
        and shim_text.startswith("#!/bin/sh\n")
        and "homelab.laptop.dp_edid_reprobe" not in shim_text
        and "venv/bin/python" not in shim_text
        and "EDID_HEADER=00ffffffffffff00" in shim_text
        and "printf 'detect\\n'" in shim_text
        and "still has no EDID" in shim_text
        and "exit 1" in shim_text
    )
    ctx.record(
        reprobe_ok,
        "the re-probe writes detect only without a valid EDID and fails loudly",
    )


def check_escalation(ctx: Context) -> None:
    sudo_pam = "state/rootfs/etc/pam.d/sudo"
    sudo_text = ctx.text(sudo_pam)
    actual = directives(sudo_text)
    ctx.record(
        actual == PAM_SUDO_EXPECTED and len(actual) == 10,
        "the shipped sudo PAM stack is the design's directives",
        "\n".join(actual) if actual != PAM_SUDO_EXPECTED else "",
    )

    preauth = line_number(sudo_text, r"pam_faillock\.so preauth")
    u2f_line = line_number(sudo_text, r"pam_u2f\.so")
    unix_line = line_number(sudo_text, r"pam_unix\.so")
    authfail = line_number(sudo_text, r"pam_faillock\.so authfail")
    authsucc = line_number(sudo_text, r"pam_faillock\.so authsucc")
    order_ok = (
        all((preauth, u2f_line, unix_line, authfail, authsucc))
        and preauth < u2f_line < unix_line < authfail < authsucc
    )
    ctx.record(
        order_ok,
        "preauth, touch, password, authfail and authsucc run in that order",
        f"preauth={preauth or 'none'} u2f={u2f_line or 'none'} "
        f"password={unix_line or 'none'} authfail={authfail or 'none'} "
        f"authsucc={authsucc or 'none'}",
    )

    lines = sudo_text.splitlines()
    u2f_skip = 0
    unix_skip = 0
    if 0 < u2f_line <= len(lines):
        skip_match = re.search(r"success=[0-9]+", lines[u2f_line - 1])
        if skip_match:
            u2f_skip = int(skip_match.group(0).split("=", 1)[1])
    if 0 < unix_line <= len(lines):
        skip_match = re.search(r"success=[0-9]+", lines[unix_line - 1])
        if skip_match:
            unix_skip = int(skip_match.group(0).split("=", 1)[1])
    jumps_ok = (
        u2f_skip > 0
        and unix_skip > 0
        and authsucc > 0
        and u2f_line + u2f_skip + 1 == authsucc
        and unix_line + unix_skip + 1 == authsucc
    )
    ctx.record(
        jumps_ok,
        "the touch and password rows jump to authsucc, not past it or short of it",
        f"u2f: line={u2f_line or 'none'} success={u2f_skip or 'none'}; "
        f"password: line={unix_line or 'none'} success={unix_skip or 'none'}; "
        f"authsucc: line={authsucc or 'none'}",
    )

    ctx.record(
        unix_line > 0 and authfail == unix_line + 1,
        "authfail is the row immediately after pam_unix",
        f"password={unix_line or 'none'} authfail={authfail or 'none'}: "
        "a failed password must land on the tally",
    )

    ctx.record(
        has_line(
            sudo_text,
            "auth [success=2 default=ignore] pam_u2f.so authfile=/etc/u2f_mappings "
            "cue userpresence=1 pinverification=0",
        ),
        "a tap alone reaches authsucc, and a failed tap falls through to the password",
        "a bare sufficient here would terminate dispatch and authsucc would never clear the tally",
    )
    ctx.record(
        has_line(
            sudo_text,
            "auth [success=1 default=ignore] pam_unix.so try_first_pass",
        ),
        "a correct password reaches authsucc and a wrong one lands on authfail",
        "success=1 is what keeps a good password out of authfail's default=die",
    )
    ctx.record(
        "pinverification=0" in sudo_text
        and "userpresence=1" in sudo_text
        and "pinverification=1" not in sudo_text,
        "sudo asks for a touch and never for the FIDO2 PIN",
        "pinverification=0 keeps the disk keyslot's PIN budget out of sudo's reach",
    )
    ctx.record(
        not any("nouserok" in line for line in directives(sudo_text)),
        "a key with no credential falls through to the password instead of skipping",
        "nouserok turns a missing credential into PAM_IGNORE instead of a reported failure",
    )
    ctx.record(
        has_line(
            sudo_text,
            "auth sufficient                 pam_faillock.so authsucc deny=5 unlock_time=300",
        ),
        "authsucc carries the same deny and unlock_time as preauth and authfail",
        "a bare authsucc stops clearing the tally at three rows",
    )
    ctx.record(
        has_line(sudo_text, "account    include system-auth")
        and has_line(sudo_text, "password   include system-auth")
        and has_line(sudo_text, "session    optional pam_keyinit.so revoke")
        and has_line(sudo_text, "session    required  pam_limits.so")
        and has_line(sudo_text, "session    include system-auth"),
        "the sudo stack keeps the stock account, password and session phases",
    )
    ctx.record(
        re.search(r"pam_permit|pam_userdb|sudopin|pam_oath", sudo_text) is None,
        "the sudo stack asks for a touch or a password, nothing else",
    )

    gate = ctx.repo_text("units/platform/state/sudoers/10-human-gate")
    ctx.record(
        directives(gate) == SUDOERS_GATE_EXPECTED,
        "the shipped sudoers drop-in is the design's directives",
    )

    mappings = ctx.unit("state/rootfs/etc/u2f_mappings")
    mappings_text = _read(mappings)
    mapping_lines = mappings_text.splitlines()
    credential = re.compile(r"^[A-Za-z0-9_+/=-]{20,},[A-Za-z0-9_+/=-]{40,}(,[A-Za-z0-9_+-]*){0,3}$")
    mapping_ok = False
    if (
        len(mapping_lines) == 1
        and mapping_lines[0].startswith("smores:")
        and "+pin" not in mappings_text
    ):
        credentials = mapping_lines[0].removeprefix("smores:").split(":")
        mapping_ok = len(credentials) >= 2 and all(
            credential.fullmatch(item) is not None for item in credentials
        )
    if mapping_ok:
        try:
            mode = mappings.stat().st_mode
            mapping_ok = not (mode & 0o022)
        except OSError:
            mapping_ok = False
    ctx.record(
        mapping_ok,
        "the shipped mapping is smores' per-key credentials, no +pin, group/other not writable",
        "units/hosts/laptop/state/rootfs/etc/u2f_mappings is missing or malformed: plug in "
        "one 5C Nano at a time and run pamu2fcfg -u smores for the first and "
        "pamu2fcfg -n -u smores for each further key, then join them with ':' "
        '(units/hosts/laptop/runbook.md, "The key for sudo, polkit and the lock screen")',
    )

    containerfile = ctx.text("image/Containerfile")
    ctx.record(
        "chmod 0440 /etc/sudoers.d/10-human-gate" in containerfile and "visudo -c" in containerfile,
        "the build sets the drop-in's mode and proves it parses",
    )
    ctx.record(
        "grep -rqE '^[^#]*NOPASSWD' /etc/sudoers /etc/sudoers.d" in containerfile,
        "the build refuses a sudoers rule that grants NOPASSWD",
    )
    sops_env = ctx.repo_text("units/platform/state/sudoers/20-sops-env")
    ctx.record(
        "chmod 0440 /etc/sudoers.d/10-human-gate /etc/sudoers.d/20-sops-env" in containerfile
        and any(line.startswith("Defaults env_delete += ") for line in sops_env.splitlines()),
        "the sops env drop-in is installed and drops every identity source",
    )

    shipped_paths = [
        ctx.unit("image/fragments"),
        ctx.repo_path("units/platform/state/modules"),
        ctx.unit("state/pins.env"),
        ctx.unit("state/rootfs"),
        ctx.unit("README.md"),
        ctx.unit("runbook.md"),
    ]
    nopasswd_hits: list[str] = []
    for path in _walk_files(shipped_paths):
        for number, line in enumerate(_read(path).splitlines(), 1):
            if "NOPASSWD" in line and "NOPASSWD' /etc/sudoers" not in line:
                nopasswd_hits.append(f"{path}:{number}")
    ctx.record(
        not nopasswd_hits,
        "nothing in the tree grants NOPASSWD",
        "\n".join(nopasswd_hits),
    )

    crypt_roots = [
        ctx.unit("image/fragments"),
        ctx.repo_path("units/platform/state/modules"),
        ctx.unit("state/rootfs"),
        ctx.unit("README.md"),
        ctx.unit("runbook.md"),
    ]
    crypt_files = [
        path
        for path in _walk_files(crypt_roots + [ctx.unit("state")])
        if path.name.startswith("sudopin") or path.name.endswith(".gdbm")
    ]
    crypt_ok = (
        not _contains_any(crypt_roots, r"\$6\$")
        and not _contains_any(crypt_roots, r"pam_userdb|gdbmtool")
        and not crypt_files
    )
    ctx.record(
        crypt_ok,
        "no PIN database, no crypt hash and no pam_userdb anywhere in the tree",
    )

    runbook = ctx.text("runbook.md")
    rotation_ok = (
        "state/rootfs/etc/u2f_mappings" in runbook
        and "pamu2fcfg -n -u smores" in runbook
        and "bootc upgrade" in runbook
        and re.search(r"gdbmtool|sudopin", runbook) is None
    )
    ctx.record(
        rotation_ok,
        "the laptop runbook rotates the shipped mapping instead of building a PIN database",
    )
    gate_runbook_ok = (
        "sudo -k; sudo true" in runbook
        and "faillock --user smores --reset" in runbook
        and "unplugged" in runbook
    )
    ctx.record(
        gate_runbook_ok,
        "the laptop runbook proves the tap-or-password gate and its recovery",
    )


def check_onepassword(ctx: Context) -> None:
    pins_text = ctx.text("state/pins.env")
    onepassword_path = _layer_rel(CREDENTIAL_LAYER, "1password.env")
    onepassword_text = ctx.text(onepassword_path)
    images_program = ctx.repo_text("units/tooling/src/homelab/tooling/images.py")
    pin_ok = (
        bool(onepassword_text.strip())
        and "ONEPASSWORD_" not in pins_text
        and "ONEPASSWORD_" not in images_program
        and re.search(
            r"^ONEPASSWORD_VERSION=[0-9]+\.[0-9]+\.[0-9]+$", onepassword_text, re.MULTILINE
        )
        is not None
        and re.search(
            r"^ONEPASSWORD_RPM_URL=https://downloads\.1password\.com/linux/rpm/stable/"
            r"x86_64/1password-[0-9]+\.[0-9]+\.[0-9]+\.x86_64\.rpm$",
            onepassword_text,
            re.MULTILINE,
        )
        is not None
        and re.search(r"^ONEPASSWORD_SHA256_AMD64=[0-9a-f]{64}$", onepassword_text, re.MULTILINE)
        is not None
        and re.search(
            r"^ONEPASSWORD_KEY_URL=https://downloads\.1password\.com/linux/keys/"
            r"1password\.asc$",
            onepassword_text,
            re.MULTILINE,
        )
        is not None
    )
    ctx.record(
        pin_ok,
        "the 1Password RPM is pinned in the sysext env, not the image's pins",
        "the app is not an image package: its version, URL, sha256 and key URL belong in "
        "units/hosts/laptop/state/sysext/layers/laptop-credential-apps/1password.env",
    )

    zen_text = ctx.text(_layer_rel(CREDENTIAL_LAYER, "zen.env"))
    zen_version_match = re.search(r"^ZEN_VERSION=(.*)$", zen_text, re.MULTILINE)
    zen_url_match = re.search(r"^ZEN_URL=(.*)$", zen_text, re.MULTILINE)
    zen_version = zen_version_match.group(1).strip() if zen_version_match else ""
    zen_url = zen_url_match.group(1).strip() if zen_url_match else ""
    zen_ok = (
        re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+[a-z]?", zen_version) is not None
        and zen_url.startswith("https://github.com/zen-browser/desktop/releases/download/")
        and zen_url.endswith(f"/{zen_version}/zen.linux-x86_64.tar.xz")
        and re.search(r"^ZEN_SHA256_AMD64=[0-9a-f]{64}$", zen_text, re.MULTILINE) is not None
        and "ZEN_" not in pins_text
    )
    ctx.record(
        zen_ok,
        "the Zen tarball is version-, URL- and hash-pinned in the extension",
        "the extension pin lives in "
        "units/hosts/laptop/state/sysext/layers/laptop-credential-apps/zen.env; "
        "pins.env keeps image pins only",
    )

    containerfile = ctx.text("image/Containerfile")
    code_lines = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    ctx.record(
        re.search(
            r"1password-.*\.x86_64\.rpm|ONEPASSWORD_|dnf5 .*install .*1password",
            code_lines,
        )
        is None,
        "the image installs no 1Password vendor RPM",
    )
    ctx.record(
        "test ! -e /opt/1Password" in containerfile
        and "test ! -e /usr/bin/1password" in containerfile
        and "test ! -L /usr/bin/1password" in containerfile
        and "test ! -e /usr/bin/1password-mcp" in containerfile
        and "test ! -L /usr/bin/1password-mcp" in containerfile
        and "test ! -e /etc/yum.repos.d/1password.repo" in containerfile,
        "the build proves the 1Password app and its auto-update repo are not in the image",
    )

    recipe = ctx.repo_path("units/platform/state/sysext/onepassword-payload.sh")
    recipe_text = _read(recipe)
    recipe_ok = (
        recipe.is_file()
        and os.access(recipe, os.X_OK)
        and "rpm-payload.sh" in recipe_text
        and 'chmod 4755 "$app/chrome-sandbox"' in recipe_text
        and 'chgrp onepassword "$app/1Password-BrowserSupport"' in recipe_text
        and 'chmod g+s "$app/1Password-BrowserSupport"' in recipe_text
        and 'chgrp onepassword-mcp "$app/1password-mcp"' in recipe_text
        and 'chmod g+s "$app/1password-mcp"' in recipe_text
        and 'ln -sfn /opt/1Password/1password "$extract/usr/bin/1password"' in recipe_text
        and 'ln -sfn /opt/1Password/1password-mcp "$extract/usr/bin/1password-mcp"' in recipe_text
        and 'ln -sfn /opt/1Password/1password-mcp "$app/onepassword-mcp"' in recipe_text
    )
    ctx.record(
        recipe_ok,
        "the sysext recipe reproduces the RPM post-install symlinks, sandbox and helper groups",
    )

    recipe_check = False
    if recipe.is_file() and os.access(recipe, os.X_OK):
        try:
            proc = subprocess.run(
                [str(recipe), "--config", str(ctx.unit(onepassword_path)), "--check"],
                capture_output=True,
                text=True,
                check=False,
            )
            recipe_check = proc.returncode == 0
        except OSError:
            recipe_check = False
    ctx.record(
        recipe_check,
        "the sysext payload recipe accepts the pinned 1Password config",
    )

    workflow = ctx.repo_text(".github/workflows/publish-sysext.yml")
    workflow_ok = (
        "groupadd --gid 1500 onepassword" in workflow
        and "groupadd --gid 1501 onepassword-mcp" in workflow
        and 'test "$(stat -c %a "$payload/opt/1Password/chrome-sandbox")" = 4755' in workflow
        and 'test "$(stat -c %G "$payload/opt/1Password/1Password-BrowserSupport")" = onepassword'
        in workflow
        and 'test "$(stat -c %G "$payload/opt/1Password/1password-mcp")" = onepassword-mcp'
        in workflow
        and 'test "$(readlink "$payload/usr/bin/1password")" = /opt/1Password/1password' in workflow
        and 'test "$(readlink "$payload/usr/bin/1password-mcp")" = /opt/1Password/1password-mcp'
        in workflow
    )
    ctx.record(
        workflow_ok,
        "the sysext publish proves the payload's groups, modes and symlinks",
    )

    sysusers = ctx.text("state/rootfs/usr/lib/sysusers.d/onepassword.conf")
    ctx.record(
        has_line(sysusers, "g onepassword 1500")
        and has_line(sysusers, "g onepassword-mcp 1501")
        and "getent group onepassword >/dev/null || groupadd --gid 1500 onepassword"
        in containerfile
        and "getent group onepassword-mcp >/dev/null || groupadd --gid 1501 onepassword-mcp"
        in containerfile,
        "the image declares the 1Password groups at fixed GIDs above 1000",
        "a system-range GID (<1000) makes the app reject the browser helper with "
        "PipeAuthError(NoCreds); 1500/1501 clear smores' GID 1000",
    )

    zen_payload = ctx.repo_path("units/platform/state/sysext/zen-payload.sh")
    zen_payload_text = _read(zen_payload)
    zen_recipe_ok = (
        zen_payload.is_file()
        and os.access(zen_payload, os.X_OK)
        and "ZEN_URL" in zen_payload_text
        and "ZEN_SHA256_AMD64" in zen_payload_text
        and "sha256sum" in zen_payload_text
        and "tar -xJpf" in zen_payload_text
        and "payload/opt/zen" in zen_payload_text
        and "ln -sfn /opt/zen/zen" in zen_payload_text
        and "for size in 16 32 48 64 128" in zen_payload_text
        and "usr/share/icons/hicolor/${size}x${size}/apps/zen.png" in zen_payload_text
        and "/opt/zen/distribution/policies.json" in zen_payload_text
    )
    ctx.record(
        zen_recipe_ok,
        "the extension payload unpacks the hash-verified Zen under /opt with its "
        "launcher, icons and policy",
    )
    zen_workflow_ok = (
        "units/platform/state/sysext/zen-payload.sh" in workflow
        and re.search(r'--config "\$SOURCE_DIR/zen\.env"', workflow) is not None
    )
    ctx.record(
        zen_workflow_ok,
        "the sysext publish stages the pinned Zen payload",
    )

    image_zen_ok = (
        re.search(
            r"ZEN_VERSION|ZEN_URL|ZEN_SHA256|github\.com/zen-browser|/opt/zen|/usr/bin/zen",
            code_lines,
        )
        is None
        and re.search(r"^ZEN_", images_program, re.MULTILINE) is None
    )
    ctx.record(
        image_zen_ok,
        "the image carries no Zen tarball install",
        "Zen, its launcher, desktop entry, icons, policy and manifests belong to the "
        "runtime extension",
    )

    polkit_pam = ctx.text("state/rootfs/etc/pam.d/polkit-1")
    u2f_line = line_number(polkit_pam, r"pam_u2f\.so")
    include_line = line_number(polkit_pam, r"^auth +include +system-auth$")
    polkit_pam_ok = (
        len(re.findall(r"pam_u2f\.so", polkit_pam)) == 1
        and re.search(
            r"^auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings "
            r"cue userpresence=1 pinverification=0$",
            polkit_pam,
            re.MULTILINE,
        )
        is not None
        and u2f_line > 0
        and include_line > 0
        and u2f_line < include_line
    )
    ctx.record(
        polkit_pam_ok,
        "polkit's PAM stack asks for the mapped key touch before the password",
        "1Password's system-authentication unlock reads /etc/pam.d/polkit-1",
    )

    policy = ctx.text("state/rootfs/usr/share/polkit-1/actions/com.1password.1Password.policy")
    ctx.record(
        'action id="com.1password.1Password.unlock"' in policy
        and "<allow_active>auth_self</allow_active>" in policy
        and policy.count('org.freedesktop.policykit.owner">unix-user:smores<') == 2,
        "the 1Password polkit policy names smores as the CLI and SSH-agent owner",
    )

    browsers = ctx.text("state/rootfs/etc/1password/custom_allowed_browsers")
    ctx.record(
        has_line(browsers, "zen") and has_line(browsers, "zen-bin"),
        "1Password's allowlist names both Zen process names",
    )

    payload = _layer_payload(ctx, CREDENTIAL_LAYER)
    manifests = [
        "usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json",
        "usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json",
    ]
    manifest_ok = True
    for rel in manifests:
        manifest_text = ctx.text(_layer_rel(CREDENTIAL_LAYER, rel))
        if (
            '"path": "/opt/1Password/1Password-BrowserSupport"' not in manifest_text
            or '"allowed_extensions": ["{d634138d-c276-4fc8-924b-40a0ea21d284}"]'
            not in manifest_text
            or f"units/hosts/laptop/state/sysext/layers/{CREDENTIAL_LAYER}/{rel}\t/{rel}"
            not in payload
        ):
            manifest_ok = False
    rootfs_manifests = [
        path
        for path in _walk_files([ctx.unit("state/rootfs")])
        if path.name == "com.1password.1password.json"
    ]
    ctx.record(
        manifest_ok and not rootfs_manifests,
        "the extension ships the native-messaging manifests Zen reads for the app "
        "binary and extension",
        "the manifest names /opt/1Password/1Password-BrowserSupport and "
        "{d634138d-c276-4fc8-924b-40a0ea21d284}",
    )

    desktop = ctx.text(_layer_rel(CREDENTIAL_LAYER, "usr/share/applications/zen.desktop"))
    ctx.record(
        has_line(desktop, "Exec=/usr/bin/zen %u")
        and has_line(desktop, "StartupWMClass=zen")
        and has_line(desktop, "Icon=zen")
        and (
            f"units/hosts/laptop/state/sysext/layers/{CREDENTIAL_LAYER}/"
            "usr/share/applications/zen.desktop\t/usr/share/applications/zen.desktop"
        )
        in payload,
        "the extension ships the native Zen desktop entry launching from /usr/bin",
    )

    zen_policy = ctx.text(_layer_rel(CREDENTIAL_LAYER, "zen/distribution/policies.json"))
    ctx.record(
        re.search(
            r'"installation_mode"\s*:\s*"force_installed"',
            zen_policy,
        )
        is not None
        and '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' in zen_policy
        and "https://addons.mozilla.org/" in zen_policy,
        "the Zen force-install policy names the 1Password extension",
    )
    ctx.record(
        re.search(r"ONEPASSWORD_|ZEN_", images_program) is None,
        "the one build program carries only image pins, not the sysext app pins",
    )

    runbook = ctx.text("runbook.md")
    runbook_ok = (
        "Unlock using system authentication" in runbook
        and "Keep 1Password in the system tray" in runbook
        and "YubiKey" in runbook
        and "zen" in runbook
        and "layers/laptop-credential-apps/1password.env" in runbook
    )
    ctx.record(
        runbook_ok,
        "the runbook carries the sign-in, tray, system-auth, sysext pin and Zen steps",
        "the system-unlock secret is memory-only; without Keep 1Password in the system "
        "tray, locking quits the app and the key is discarded",
    )
    config = ctx.text(_layer_rel(SESSION_LAYER, "usr/share/umbriel/config.toml"))
    ctx.record(
        '"Mod+Shift+Space" = { action = "spawn /usr/bin/1password --quick-access", '
        "repeat = false }" in config,
        "the fallback Umbriel config binds native Quick Access",
    )
    ctx.record(
        "Inserting the key while" in runbook
        and "the lock screen is already showing may not take effect until the next lock" in runbook
        and "`/opt/1Password/1password --silent`" in runbook
        and "`/usr/bin/1password --quick-access`" in runbook,
        "the runbook documents autostart, Quick Access and the lock-screen residual",
    )


def check_pins(ctx: Context) -> None:
    pins = load_env(ctx.unit("state/pins.env"))
    ctx.record(pins is not None, "pins.env sources")
    if pins is None:
        pins = {}
    base = pins.get("BASE_IMAGE", "")
    fedora = pins.get("FEDORA_VERSION", "")
    ctx.record(
        re.fullmatch(r"quay\.io/fedora/fedora-bootc:[0-9]+", base) is not None,
        "BASE_IMAGE is the fedora-bootc release tag",
        base,
    )
    ctx.record(
        "@sha256:" not in base and not base.endswith(":latest"),
        "BASE_IMAGE is neither digest-pinned nor a latest tag",
        base,
    )
    ctx.record(
        bool(fedora) and base == f"quay.io/fedora/fedora-bootc:{fedora}",
        "BASE_IMAGE tracks the FEDORA_VERSION release",
        f"FEDORA_VERSION={fedora or 'none'} BASE_IMAGE={base}",
    )

    installer_path = "units/tooling/src/homelab/tooling/ci_tools.py"
    installer = ctx.repo_text(installer_path)
    platform_pins = ctx.repo_text("units/platform/state/pins.env")
    bootc_workflow = ctx.repo_text(".github/workflows/publish-bootc.yml")
    pins_text = ctx.text("state/pins.env")
    ci_pins_ok = (
        re.search(r"^COSIGN_", pins_text, re.MULTILINE) is None
        and re.search(r"^COSIGN_SHA256=", platform_pins, re.MULTILINE) is not None
        and re.search(r"^COSIGN_ARM64_SHA256=", platform_pins, re.MULTILINE) is not None
        and "uses: ./.github/actions/install-ci-tools" in bootc_workflow
        and "units/platform/state/pins.env" in installer
        and '_need_pin(pins, "COSIGN_SHA256")' in installer
        and '_need_pin(pins, "COSIGN_ARM64_SHA256")' in installer
    )
    ctx.record(
        ci_pins_ok,
        "the CI-only pins come from units/platform/state/pins.env",
        "pins.env repeats a COSIGN_ pin, or the publish path stopped taking cosign from "
        f"{installer_path}",
    )

    extra_pins = set(pins) - {"FEDORA_VERSION", "BASE_IMAGE"}
    ctx.record(
        not extra_pins
        and not ctx.exists(_layer_rel(SESSION_LAYER, "zellij.env"))
        and re.search(r"^ZELLIJ_", pins_text, re.MULTILINE) is None,
        "the laptop pins file and session layer carry only the base tag, with no stale release pin",
        "extra pins: " + ", ".join(sorted(extra_pins)) if extra_pins else "",
    )

    facts = ctx.repo_text("units/platform/state/hosts.d/laptop.env")
    ctx.record(
        re.search(r"^BASE_IMAGE=", pins_text, re.MULTILINE) is not None
        and re.search(r"^IMAGE_REPO=", facts, re.MULTILINE) is not None,
        "the laptop names its base and repository",
        "BASE_IMAGE must be in state/pins.env and IMAGE_REPO in "
        "units/platform/state/hosts.d/laptop.env",
    )


def check_services(ctx: Context) -> None:
    containerfile = ctx.text("image/Containerfile")
    tmpfiles = ctx.text("state/rootfs/usr/lib/tmpfiles.d/homelab.conf")
    syncthing_ok = (
        re.search(r"^ +(.* )?syncthing[ ;]", containerfile, re.MULTILINE) is None
        and "systemctl --global enable syncthing.service" not in containerfile
        and "/var/srv/files" not in tmpfiles
    )
    ctx.record(
        syncthing_ok,
        "syncthing is absent from the bootc image and global enablements, and the image declares no file root",
    )

    zone = ctx.text("state/rootfs/usr/share/homelab/firewalld/zones/public.xml")
    tailnet_zone = ctx.text("state/rootfs/usr/share/homelab/firewalld/zones/tailnet.xml")
    unit = ctx.repo_text("units/platform/state/systemd/units/firewall-zones.service.in")
    zone_ok = (
        '<port port="22000" protocol="tcp"/>' in zone
        and '<port port="22000" protocol="udp"/>' in zone
        and '<service name="ssh"/>' not in zone
        and '<service name="mdns"/>' in zone
        and '<service name="dhcpv6-client"/>' in zone
    )
    ctx.record(
        zone_ok,
        "the laptop's public zone opens Syncthing's ports and omits ssh from wired/wireless LAN",
    )
    tailnet_zone_ok = (
        tailnet_zone.count("<source ") == 1
        and '<source address="100.64.0.0/10"/>' in tailnet_zone
        and tailnet_zone.count("<service ") == 1
        and '<service name="ssh"/>' in tailnet_zone
        and "<port " not in tailnet_zone
        and "<interface " not in tailnet_zone
        and "<rule" not in tailnet_zone
    )
    ctx.record(
        tailnet_zone_ok,
        "the tailnet zone admits only ssh from Tailscale's IPv4 range without binding tailscale0",
    )

    shim = ctx.unit("state/rootfs/usr/libexec/firewall-zones")
    shim_text = _read(shim)
    install_ok = (
        shim.is_file()
        and os.access(shim, os.X_OK)
        and shim_text.startswith("#!/bin/sh\n")
        and "homelab.laptop.firewall_zones" not in shim_text
        and "venv/bin/python" not in shim_text
        and "for zone in public tailnet" in shim_text
        and "source=/usr/share/homelab/firewalld/zones/$zone.xml" in shim_text
        and "destination=/etc/firewalld/zones/$zone.xml" in shim_text
        and "chmod 0644" in shim_text
        and has_line(unit, "Before=firewalld.service")
        and has_line(unit, "WantedBy=firewalld.service")
        and has_line(unit, "ExecStart=/usr/libexec/firewall-zones")
        and "COPY .rendered/systemd/ /usr/lib/systemd/system/" in containerfile
        and "render_units.py" not in containerfile
        and "firewall-zones.service" in containerfile
        and "test -s /usr/share/homelab/firewalld/zones/tailnet.xml" in containerfile
    )
    ctx.record(
        install_ok,
        "the zones are installed before firewalld starts, and the image enables that unit",
    )

    zone_hits: list[str] = []
    firewalld_dir = ctx.unit("state/rootfs/usr/share/homelab/firewalld")
    if firewalld_dir.is_dir():
        for path in _walk_files([firewalld_dir]):
            if 'interface name="tailscale0"' in _read(path):
                zone_hits.append(str(path))
    ctx.record(
        not zone_hits,
        "no shipped zone binds tailscale0, which Tailscale's own rules own",
    )

    operator = ctx.text(
        _layer_rel(NETWORK_LAYER, "usr/lib/systemd/system/tailscale-operator.service")
    )
    tailscaled_dropins = ctx.unit("state/rootfs/usr/lib/systemd/system/tailscaled.service.d")
    network_manifest = _layer_manifest(ctx, NETWORK_LAYER)
    network_enables = _manifest_units(network_manifest, "enable_units")
    operator_ok = (
        has_line(operator, "Type=oneshot")
        and has_line(operator, "ExecStart=/usr/bin/tailscale set --operator=smores")
        and has_line(operator, "ConditionPathExists=/var/lib/tailscale/tailscaled.state")
        and has_line(operator, "After=tailscaled.service")
        and has_line(operator, "Wants=tailscaled.service")
        and has_line(operator, "WantedBy=multi-user.target")
        and re.search(r"^(Restart|PartOf)=", operator, re.MULTILINE) is None
        and not any(
            "ExecStartPost=.*tailscale set --operator" in _read(path)
            for path in _walk_files([tailscaled_dropins])
        )
        and "multi-user.target:tailscale-operator.service" in network_enables
        and "multi-user.target:tailscaled.service" in network_enables
        and re.search(r"^ +tailscale-(operator|scaled)\.service \\$", containerfile, re.MULTILINE)
        is None
    )
    ctx.record(
        operator_ok,
        "the Tailscale operator grant is a state-gated network-layer oneshot, enabled from its manifest",
    )

    desktop_packages = _layer_packages(ctx, DESKTOP_LAYER)
    xdg_ok = (
        "xdg-user-dirs" in desktop_packages
        and "xdg-utils" in desktop_packages
        and re.search(r"(^|\s)xdg-user-dirs(\s|$)", containerfile) is None
        and re.search(r"(^|\s)xdg-utils(\s|$)", containerfile) is None
    )
    ctx.record(
        xdg_ok,
        "the desktop runtime layer declares the Tailnet widget's xdg helpers",
    )

    runbook = ctx.text("runbook.md")
    ctx.record(
        "sudo tailscale up --operator=smores" in runbook
        and "sudo tailscale set --operator=smores" in runbook,
        "the runbook grants operator on first join and on an existing host",
    )
    ctx.record(
        "dev.mise.syncthing.service" in runbook and "mise bootstrap" in runbook,
        "the runbook documents the mise-managed Syncthing user service",
    )


def check_sshd(ctx: Context) -> None:
    containerfile = ctx.text("image/Containerfile")
    code = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    service_ok = (
        re.search(r"(^|\s)openssh-server(\s|;|\\)", code, re.MULTILINE) is not None
        and re.search(r"^ +sshd\.service \\$", code, re.MULTILINE) is not None
        and "test -e /etc/systemd/system/multi-user.target.wants/sshd.service" in code
        and "test -x /usr/sbin/sshd" in code
    )
    ctx.record(
        service_ok,
        "the laptop installs openssh-server and enables sshd.service at multi-user",
    )

    dropin = ctx.text("state/rootfs/etc/ssh/sshd_config.d/05-tailnet-ssh.conf")
    active = [line.strip() for line in directives(dropin)]
    expected = [
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
        "PubkeyAuthentication yes",
        "AllowUsers root",
        "AuthorizedKeysFile /etc/ssh/authorized_keys.d/warpgate",
        "X11Forwarding no",
        "AllowAgentForwarding no",
        "AllowTcpForwarding no",
        "AllowStreamLocalForwarding no",
        "PermitUserRC no",
        "MaxAuthTries 10",
        "LoginGraceTime 60",
    ]
    match_tail = [
        "Match Address 127.0.0.1,::1",
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
    ]
    dropin_ok = (
        bool(dropin)
        and all(line in active for line in expected)
        and active[-len(match_tail) :] == match_tail
        and not any(re.match(r"^ListenAddress\b", line, re.I) for line in active)
        and not any(
            re.match(
                r"^(PasswordAuthentication|KbdInteractiveAuthentication|PermitEmptyPasswords)\s+yes$",
                line,
                re.I,
            )
            for line in active
        )
        and not any(re.match(r"^PermitRootLogin\s+yes$", line, re.I) for line in active)
        and [line for line in active if line.lower().startswith("allowusers")]
        == ["AllowUsers root"]
        and "05-" in dropin
        and "first-obtained-value" in dropin
    )
    ctx.record(
        dropin_ok,
        "the shipped sshd drop-in allows root only by Warpgate's key and denies password/loopback overrides",
    )

    key_text = ctx.repo_text("units/platform/state/ssh/authorized-keys.d/warpgate")
    key_lines = key_text.splitlines()
    key_ok = (
        len(key_lines) == 1
        and re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}(\s.*)?", key_lines[0]) is not None
        and "PRIVATE KEY" not in key_text
        and "sk-" not in key_text
    )
    build_needles = [
        "COPY units/platform/state/ssh/authorized-keys.d/warpgate /etc/ssh/authorized_keys.d/warpgate",
        "COPY units/platform/state/ssh/authorized-keys.d/warpgate /run/build/warpgate.pub",
        "chown root:root /etc/ssh/authorized_keys.d/warpgate",
        "chmod 0644 /etc/ssh/sshd_config.d/05-tailnet-ssh.conf /etc/ssh/authorized_keys.d/warpgate",
        'sshd -t -o HostKey="$tmp/hostkey"',
        "cmp -s /run/build/warpgate.pub /etc/ssh/authorized_keys.d/warpgate",
        "test -s /etc/ssh/authorized_keys.d/warpgate",
        "! grep -qvE '^ssh-ed25519 [A-Za-z0-9+/]+[=]{0,2}([[:space:]].*)?$' /etc/ssh/authorized_keys.d/warpgate",
        'test "$(wc -l < /etc/ssh/authorized_keys.d/warpgate)" -eq 1',
        "! grep -q 'PRIVATE KEY' /etc/ssh/authorized_keys.d/warpgate",
        "! grep -q 'sk-' /etc/ssh/authorized_keys.d/warpgate",
        "! grep -rqEi '^[[:space:]]*ListenAddress[[:space:]]' /etc/ssh/sshd_config.d",
        "for addr in 203.0.113.7 127.0.0.1",
        'sshd -T -o HostKey="$tmp/hostkey" -C "user=root,host=localhost,addr=$addr"',
        "for expected in 'passwordauthentication no' "
        "'kbdinteractiveauthentication no' 'permitemptypasswords no' "
        "'pubkeyauthentication yes' 'allowusers root' "
        "'authorizedkeysfile /etc/ssh/authorized_keys.d/warpgate' 'x11forwarding no' "
        "'allowagentforwarding no' 'allowtcpforwarding no' 'allowstreamlocalforwarding no' "
        "'permituserrc no' 'maxauthtries 10' 'logingracetime 60'",
        "grep -qxE 'permitrootlogin (prohibit-password|without-password)'",
        "listeners=$(sshd -T -o HostKey=\"$tmp/hostkey\" | awk '{ print tolower($0) }')",
        "test \"$(printf '%s\\n' \"$listeners\" | grep -c '^listenaddress ')\" -eq 2",
        "printf '%s\\n' \"$listeners\" | grep -qx 'listenaddress \\[::\\]:22'",
        "printf '%s\\n' \"$listeners\" | grep -qx 'listenaddress 0\\.0\\.0\\.0:22'",
    ]
    build_ok = (
        key_ok
        and all(needle in containerfile for needle in build_needles)
        and containerfile.count("awk '{ print tolower($0) }'") == 2
        and "authorized-keys.d/smores" not in code
    )
    ctx.record(
        build_ok,
        "the laptop image ships only the shared Warpgate public key for root and proves effective sshd policy at build time",
    )


def check_session(ctx: Context) -> None:
    config_link = ctx.unit("state/rootfs/etc/umbriel/config.toml")
    link_ok = (
        config_link.is_symlink()
        and os.readlink(config_link) == "/usr/share/umbriel/config.toml"
        and ctx.exists(_layer_rel(SESSION_LAYER, "usr/share/umbriel/config.toml"))
        and ctx.unit("state/rootfs/etc/greetd/config.toml").is_file()
        and not ctx.unit("state/rootfs/etc/greetd/config.toml").is_symlink()
        and not ctx.exists(_layer_rel(SESSION_LAYER, "usr/share/greetd/config.toml"))
        and ctx.unit("state/rootfs/usr/bin/start-session").is_file()
        and os.access(ctx.unit("state/rootfs/usr/bin/start-session"), os.X_OK)
    )
    ctx.record(
        link_ok,
        "the Umbriel config is the session layer's; the login contract is the image's",
    )

    config = ctx.text(_layer_rel(SESSION_LAYER, "usr/share/umbriel/config.toml"))
    ctx.record(
        'autostart = ["noctalia"]' in config,
        "the fallback Umbriel config leaves 1Password to its own XDG autostart",
    )

    shim_text = ctx.text("state/rootfs/usr/bin/start-session")
    session_env_ok = (
        shim_text.startswith("#!/bin/sh\n")
        and "homelab.laptop.session" not in shim_text
        and "venv/bin/python" not in shim_text
        and "XDG_DATA_HOME" in shim_text
        and "XDG_DATA_DIRS" in shim_text
        and "/usr/local/share:/usr/share" in shim_text
        and "flatpak/exports/share" in shim_text
        and "/var/lib/flatpak/exports/share" in shim_text
        and "/usr/bin/start-umbriel" in shim_text
        and "/bin/sh -l" in shim_text
    )
    ctx.record(
        session_env_ok,
        "the session wrapper exposes the dotfiles and Flatpak desktop entries",
    )
    ctx.record(
        "spawn ghostty" in config
        and "spawn zen" in config
        and "spawn luciole" in config
        and "wezterm" not in config,
        "the fallback session opens its apps",
    )

    containerfile = ctx.text("image/Containerfile")
    code = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    ctx.record(
        re.search(r"(^|\s)(imagemagick|jq)(\s|;|\\)", code, re.MULTILINE | re.IGNORECASE) is None
        and re.search(r"(^|\s)wl-clipboard(\s|;|\\)", code, re.MULTILINE) is None,
        "the image carries no ImageMagick, jq or wl-clipboard packages",
    )
    ctx.record(
        re.search(
            r"tuned-ppd|playerctl|brightnessctl|grim|slurp|gvfs-mtp|"
            r"iwlwifi-mvm-firmware|rsync|alsa-utils|foot|tuigreet",
            containerfile,
        )
        is None,
        "no package the session never calls",
    )

    desktop_manifest = _layer_manifest(ctx, DESKTOP_LAYER)
    desktop_packages = _layer_packages(ctx, DESKTOP_LAYER)
    desktop_user_units = _manifest_units(desktop_manifest, "enable_user_units")
    pulse_ok = (
        all(
            name in desktop_packages
            for name in ("pipewire", "wireplumber", "pipewire-alsa", "pipewire-pulseaudio")
        )
        and "sockets.target:pipewire-pulse.socket" in desktop_user_units
        and "sockets.target:pipewire.socket" in desktop_user_units
        and "default.target:wireplumber.service" in desktop_user_units
        and re.search(r"\bpipewire\b", code) is None
    )
    ctx.record(
        pulse_ok,
        "the desktop runtime layer carries PipeWire, its PulseAudio front end and preset links",
    )
    speech_ok = (
        all(
            name in desktop_packages
            for name in (
                "speech-dispatcher",
                "speech-dispatcher-espeak-ng",
                "speech-dispatcher-utils",
            )
        )
        and "sockets.target:speech-dispatcher.socket" in desktop_user_units
        and "speech-dispatcher" not in code
    )
    ctx.record(
        speech_ok,
        "the desktop runtime layer gives the browser a speech-dispatcher to talk to",
    )
    vaapi_ok = (
        all(
            name in desktop_packages
            for name in (
                "mesa-dri-drivers",
                "mesa-libEGL",
                "libglvnd-egl",
                "libva-intel-media-driver",
            )
        )
        and "libva-intel-media-driver" not in code
    )
    ctx.record(
        vaapi_ok,
        "the desktop runtime layer ships the mesa and iHD VA-API stack Xe needs",
    )
    ctx.record(
        re.search(r"^ +(.* )?wl-clipboard[ ;]", containerfile, re.MULTILINE) is None
        and "test ! -e /usr/bin/wl-copy" in containerfile
        and "test ! -e /usr/bin/wl-paste" in containerfile,
        "the Wayland clipboard tools are mise user tools, not image packages",
    )

    packages = ctx.text(_layer_rel(SESSION_LAYER, "packages.txt"))
    package_names = sorted(
        line.strip()
        for line in packages.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    session_manifest = _layer_manifest(ctx, SESSION_LAYER)
    pair_ok = (
        "umbriel-nightly" in package_names
        and "xdg-desktop-portal-umbriel-nightly" in package_names
        and "noctalia" in package_names
        and session_manifest.get("capability") == "/usr/bin/start-umbriel"
        and "COPY units/hosts/laptop/state/sysext/packages.txt" not in containerfile
        and re.search(r"^ +(.* )?umbriel-nightly[ ;]", containerfile, re.MULTILINE) is None
        and "test -x /usr/bin/umbriel" not in containerfile
        and re.search(r"^ +niri[ ;]", containerfile, re.MULTILINE) is None
    )
    ctx.record(
        pair_ok,
        "the session layer carries the Umbriel pair and Noctalia while the image carries none",
    )
    ghostty_ok = (
        "ghostty" in package_names
        and "ghostty-terminfo" in package_names
        and "gtk4-layer-shell" in desktop_packages
        and "ncurses-term" in desktop_packages
        and desktop_manifest.get("closure") is True
        and re.search(r"^ +(.* )?gtk4-layer-shell[ ;]", containerfile, re.MULTILINE) is None
        and re.search(r"^ +(.* )?ncurses-term[ ;]", containerfile, re.MULTILINE) is None
        and "test -x /usr/bin/ghostty" not in containerfile
    )
    ctx.record(
        ghostty_ok,
        "the backup terminal rides the session layer with its closure in the desktop runtime layer",
    )

    expected_packages = sorted(
        [
            "adw-gtk3-theme",
            "ghostty",
            "ghostty-terminfo",
            "luciole",
            "noctalia",
            "umbriel-nightly",
            "xdg-desktop-portal-umbriel-nightly",
        ]
    )
    lusiole_ok = (
        package_names == expected_packages
        and "gvfs" in desktop_packages
        and "udisks2" in desktop_packages
        and re.search(r"^ +(.* )?gvfs udisks2", containerfile, re.MULTILINE) is None
        and re.search(
            r"^ +(.* )?(luciole|adw-gtk3-theme)[ ;]",
            containerfile,
            re.MULTILINE,
        )
        is None
    )
    ctx.record(
        lusiole_ok,
        "the session layer carries Luciole, the GTK3 dark base and Noctalia while GUI apps are Flatpaks",
    )
    ctx.record(
        'rm -f /tmp/deps/"$pkg"-[0-9]*.rpm' not in containerfile
        and "COPY units/hosts/laptop/state/sysext/packages.txt" not in containerfile
        and "terra-release" not in code
        and "terra-gpg-keys" not in code,
        "the bootc image no longer resolves or deletes the Terra package closure",
    )

    runbook = ctx.text("runbook.md")
    fresh_install_ok = (
        "## 10. Fresh-install Flatpak cutover and verification" in runbook
        and "flatpak remotes --user" in runbook
        and "flatpak list --app --user" in runbook
        and "systemctl --user list-timers dev.mise.flatpak-update-timer.timer" in runbook
        and "systemctl --user status dev.mise.flatpak-update-timer.timer" in runbook
        and "systemctl --user status dev.mise.flatpak-update.service" in runbook
        and "flatpak run io.github.kolunmi.Bazaar" in runbook
        and "xdg-mime query default inode/directory" in runbook
        and "xdg-mime query default x-scheme-handler/mailto" in runbook
        and "xdg-mime query default text/calendar" in runbook
        and "xdg-mime query default x-scheme-handler/webcal" in runbook
        and "org.freedesktop.impl.portal.FileChooser=luciole;gtk" in runbook
        and "fastmail-caldav-password" in runbook
        and "flatpak info --show-permissions ai.opencode.opencode" in runbook
        and "flatpak run ai.opencode.opencode" in runbook
        and "flatpak-spawn --host" in runbook
    )
    ctx.record(
        fresh_install_ok,
        "the runbook carries the fresh-install Flatpak verification",
    )

    rule = ctx.text(_layer_rel(DESKTOP_LAYER, "usr/lib/udev/rules.d/90-hide-loop-volumes.rules"))
    desktop_payload = _layer_payload(ctx, DESKTOP_LAYER)
    ctx.record(
        bool(rule)
        and 'KERNEL=="loop*"' in rule
        and 'ENV{DM_UUID}=="CRYPT-VERITY-*"' in rule
        and 'ENV{UDISKS_IGNORE}="1"' in rule
        and "/usr/lib/udev/rules.d/90-hide-loop-volumes.rules" in desktop_payload
        and desktop_manifest.get("udev_reload") is True
        and "udevadm control --reload" in runbook
        and "udevadm trigger" in runbook,
        "the image's loop volumes are hidden from Luciole by the desktop layer's udev rule, "
        "which the updater reloads and the runbook documents",
    )
    dbus_ok = (
        "dbus-tools" in desktop_packages
        and re.search(r"^ +(.* )?dbus-tools[ ;]", containerfile, re.MULTILINE) is None
        and "test -x /usr/bin/dbus-update-activation-environment" not in containerfile
    )
    ctx.record(
        dbus_ok,
        "the desktop runtime layer ships the D-Bus tool start-umbriel's environment import runs",
    )

    greetd = ctx.text("state/rootfs/etc/greetd/config.toml")
    ctx.record(
        not ctx.exists("state/rootfs/usr/lib/sysusers.d/greeter.conf") and "agreety" not in greetd,
        "no greeter user: the disk unlock is the only authentication",
    )
    greetd_ok = (
        has_line(greetd, "[initial_session]")
        and has_line(greetd, "[default_session]")
        and greetd.splitlines().count('user = "smores"') == 2
        and greetd.splitlines().count('command = "start-session"') == 2
    )
    ctx.record(
        greetd_ok,
        "both greetd sessions are the autologin; no greeter",
    )
    splash = ctx.text(
        "state/rootfs/usr/lib/systemd/system/plymouth-quit.service.d/10-retain-splash.conf"
    )
    ctx.record(
        directives(splash)
        == [
            "[Service]",
            "ExecStart=",
            "ExecStart=-/usr/bin/plymouth quit --retain-splash",
        ],
        "plymouth-quit keeps the splash frame until Umbriel paints",
    )


def check_shell(ctx: Context) -> None:
    shell_files: list[Path] = []
    state_dir = ctx.unit("state")
    if state_dir.is_dir():
        for path in sorted(state_dir.rglob("*")):
            if not path.is_file():
                continue
            # The sysext recipe scripts are documented by their recipe and run
            # through the repository shell linters, not the shim README list.
            if path.relative_to(state_dir).parts[0] == "sysext":
                continue
            # Host dotfiles payloads are user-domain scripts documented by the
            # dotfiles engine README, not machine runtime scripts.
            if path.relative_to(state_dir).parts[0] == "dotfiles":
                continue
            try:
                first = path.read_text(encoding="utf-8").splitlines()[:1]
            except (OSError, UnicodeDecodeError):
                continue
            if first and re.fullmatch(r"#!/bin/(ba)?sh", first[0]):
                shell_files.append(path)

    readme = ctx.text("README.md")
    documented = all(str(path.relative_to(ctx.root)) in readme for path in shell_files)
    ctx.record(
        bool(shell_files) and documented,
        "the README documents every remaining shell file and its reason",
    )

    shellcheck = "shellcheck"
    available = False
    try:
        version = subprocess.run(
            [shellcheck, "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        available = version.returncode == 0
    except OSError:
        available = False
    if not available:
        print("skip shellcheck (not installed)")
        return
    proc = subprocess.run(
        [shellcheck, "-x", *(str(path) for path in shell_files)],
        capture_output=True,
        text=True,
        check=False,
    )
    ctx.record(
        proc.returncode == 0,
        "shellcheck",
        (proc.stdout + proc.stderr).strip(),
    )


def check_signing(ctx: Context) -> None:
    public_key = ctx.repo_path("units/platform/state/containers/cosign.pub")
    ctx.record(
        "BEGIN PUBLIC KEY" in _read(public_key),
        "cosign.pub is a PEM public key",
        f"{public_key} is missing or not PEM",
    )

    policy: object = None
    renderer = ctx.repo_path("units/platform/state/containers/render-policy.sh")
    try:
        proc = subprocess.run(
            [str(renderer), "laptop"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            policy = json.loads(proc.stdout)
    except (OSError, json.JSONDecodeError):
        policy = None

    def at(document: object, *keys: object) -> object:
        current = document
        for key in keys:
            if isinstance(current, dict) and key in current:
                current = current[key]
            elif isinstance(current, list) and isinstance(key, int):
                if not 0 <= key < len(current):
                    return None
                current = current[key]
            else:
                return None
        return current

    rendered = policy is not None
    ctx.record(
        rendered,
        "units/platform/state/containers renders this host's policy.json",
        f"{renderer} laptop produced nothing",
    )
    if rendered:
        ctx.record(
            at(policy, "default", 0, "type") == "reject",
            "policy.json rejects by default",
        )
        ctx.record(
            at(
                policy,
                "transports",
                "docker",
                "ghcr.io/smores56/homelab/laptop",
                0,
                "signedIdentity",
                "type",
            )
            == "matchRepository",
            "policy.json scopes the signing key to this repository",
        )
        transports = at(policy, "transports")
        ctx.record(
            isinstance(transports, dict)
            and all(isinstance(value, dict) for value in transports.values()),
            "policy.json transport values are objects",
            "each transport maps a repository name to requirements",
        )
        ctx.record(
            at(
                policy,
                "transports",
                "docker",
                "ghcr.io/smores56/homelab/laptop",
                0,
                "keyPath",
            )
            == "/etc/pki/containers/homelab.pub",
            "policy.json points at the shipped public key",
        )
        ctx.record(
            at(
                policy,
                "transports",
                "docker",
                "ghcr.io/smores56/homelab-platform/laptop",
                0,
                "keyPath",
            )
            == "/etc/pki/containers/homelab.pub",
            "policy.json keeps the old repository for rollback",
        )
        ctx.record(
            at(
                policy,
                "transports",
                "docker",
                "ghcr.io/smores56/homelab",
                0,
                "keyPath",
            )
            == "/etc/pki/containers/homelab.pub",
            "policy.json trusts signed homelab images including the agent runtime",
        )
        ctx.record(
            at(policy, "transports", "docker", "ghcr.io/stryan/materia", 0, "type")
            == "insecureAcceptAnything",
            "policy.json allows the Materia controller image",
        )
        ctx.record(
            at(
                policy,
                "transports",
                "docker",
                "cr.agentgateway.dev/agentgateway",
                0,
                "type",
            )
            == "insecureAcceptAnything",
            "policy.json allows the pinned agentgateway images",
        )

    registries_path = "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml"
    registries = ctx.repo_text(registries_path)
    ctx.record(
        "use-sigstore-attachments: true" in registries,
        "registries.d enables sigstore attachments for the image repository",
    )
    facts = ctx.repo_text("units/platform/state/hosts.d/laptop.env")
    image_repo_match = re.search(r"^IMAGE_REPO=(.+)$", facts, re.MULTILINE)
    laptop_repo = image_repo_match.group(1).strip().strip("\"'") if image_repo_match else ""
    scopes = [
        line.strip()[:-1]
        for line in registries.splitlines()
        if re.fullmatch(r"  [^ ].*:", line) and line.strip().endswith(":")
    ]
    covered = any(laptop_repo == scope or laptop_repo.startswith(f"{scope}/") for scope in scopes)
    ctx.record(
        covered,
        "registries.d covers the laptop repository",
        f"{laptop_repo} is outside every docker scope in {ctx.repo_path(registries_path)}",
    )


def check_sysext(ctx: Context) -> None:
    containerfile = ctx.text("image/Containerfile")
    ctx.record(
        has_line(
            containerfile,
            "COPY units/platform/state/containers/sysext-verity.pem "
            "/usr/lib/verity.d/homelab-sysext.crt",
        )
        and has_line(
            containerfile,
            "COPY units/platform/state/sysext/10-signed.conf "
            "/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
        )
        and has_line(containerfile, "COPY .rendered/systemd/ /usr/lib/systemd/system/")
        and has_line(
            containerfile,
            "COPY .rendered/sysext/layers.toml /usr/share/homelab/sysext/layers.toml",
        )
        and "render_units.py" not in containerfile,
        "the image ships the merge's trust anchor, rendered units and layer config",
    )
    dropin = ctx.repo_text("units/platform/state/sysext/10-signed.conf")
    ctx.record(
        has_line(
            dropin,
            "ExecStart=/usr/bin/systemd-sysext refresh --image-policy=root=signed",
        ),
        "the boot merge names the signed-only policy",
    )

    stage_only_ok = (
        "units/platform/state/systemd/units/ /run/build/units/" not in containerfile
        and (
            "grep -qxF 'ExecStart=/usr/bin/bootc upgrade' "
            "/usr/lib/systemd/system/image-update.service"
        )
        in containerfile
        and "grep -qE '^ExecStart(=|Pre=|Post=).*(--apply|bootc switch|skopeo)'" in containerfile
    )
    ctx.record(
        stage_only_ok,
        "the laptop renders its own template set and its update only stages",
    )

    facts = ctx.repo_text("units/platform/state/hosts.d/laptop.env")
    first_boot = ctx.repo_text("units/platform/state/systemd/units/sysext-first-boot.service.in")
    manifests = {layer: _layer_manifest(ctx, layer) for layer in LAYER_NAMES}
    session_module = ctx.text("src/homelab/laptop/session.py")
    boot_fetch_ok = (
        has_line(facts, "SYSEXT_REQUIRED=/usr/bin/start-umbriel")
        and has_line(first_boot, "ConditionPathExists=!{{SYSEXT_REQUIRED}}")
        and has_line(first_boot, "Before=greetd.service")
        and "timeout --kill-after=30 300 /usr/libexec/sysext-update --first-boot" in first_boot
        and has_line(first_boot, "TimeoutStartSec=360")
        and has_line(first_boot, "ExecStartPost=/usr/bin/test -e {{SYSEXT_REQUIRED}}")
        and "starting a login shell" in session_module
        and 'command = [shell, "-l"]' in session_module
        and all(manifests[layer].get("required") is True for layer in LAYER_NAMES)
    )
    ctx.record(
        boot_fetch_ok,
        "the boot fetch covers all four required layers, is bounded before greetd, "
        "and start-session falls back to a login shell",
    )

    bootc_workflow = ctx.repo_text(".github/workflows/publish-bootc.yml")
    no_baseline_ok = (
        "build/baseline" not in containerfile
        and "build/baseline" not in bootc_workflow
        and "baseline.sh" not in bootc_workflow
        and "inputs.image == 'edge'" not in bootc_workflow
    )
    ctx.record(
        no_baseline_ok,
        "no image ships a baseline and CI signs none",
    )

    shim = ctx.repo_path("units/platform/state/sysext/sysext-update.sh")
    shim_text = _read(shim)
    updater_ok = (
        re.search(r"^ *sysext-boot\.service( |\\)", containerfile, re.MULTILINE) is not None
        and has_line(
            containerfile,
            "COPY units/platform/state/sysext/sysext-update.sh /usr/libexec/sysext-update",
        )
        and 'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"'
        in shim_text
        and "homelab.tooling.cli" not in shim_text
        and "/usr/lib/homelab/tooling-src" not in containerfile
        and "PYTHONPATH=" not in containerfile
        and shim.is_file()
        and os.access(shim, os.X_OK)
    )
    ctx.record(
        updater_ok,
        "the image ships and enables the updater that merges the plane",
    )
    ctx.record(
        re.search(r"^[ \t]+.*[ \t]systemd-container([ \t]|\\)", containerfile, re.MULTILINE)
        is not None,
        "the image carries systemd-dissect for the updater",
    )

    layer_manifests_ok = (
        all(
            ctx.exists(_layer_rel(layer, "manifest.toml"))
            and manifests[layer].get("name") == layer
            and manifests[layer].get("required") is True
            and isinstance(manifests[layer].get("capability"), str)
            and str(manifests[layer].get("capability", "")).startswith("/")
            for layer in LAYER_NAMES
        )
        and manifests[SESSION_LAYER].get("requires") == [DESKTOP_LAYER]
        and manifests[CREDENTIAL_LAYER].get("requires") == [DESKTOP_LAYER]
    )
    ctx.record(
        layer_manifests_ok,
        "all four laptop layer manifests exist, are required, and declare their capability and dependencies",
    )

    updater = ctx.repo_text("units/boot-helper/src/homelab/boot_helper/sysext_update.py")
    desktop_manifest = manifests[DESKTOP_LAYER]
    network_manifest = manifests[NETWORK_LAYER]
    scriptlet_ok = (
        desktop_manifest.get("sysusers") is True
        and desktop_manifest.get("tmpfiles") is True
        and desktop_manifest.get("udev_reload") is True
        and desktop_manifest.get("closure") is True
        and bool(_manifest_units(desktop_manifest, "enable_units"))
        and bool(_manifest_units(desktop_manifest, "enable_user_units"))
        and network_manifest.get("tmpfiles") is True
        and bool(_manifest_units(network_manifest, "enable_units"))
        and "systemd-sysusers" in updater
        and "systemd-tmpfiles" in updater
        and "udevadm" in updater
        and "enable_user_units" in updater
        and "EXTENSION_RELOAD_OR_RESTART_UNITS" in updater
    )
    ctx.record(
        scriptlet_ok,
        "the runtime layers declare explicit sysusers, tmpfiles, udev-reload, preset "
        "enablement and unit lifecycle effects for the updater to apply",
    )

    rpm_payload = ctx.repo_text("units/platform/state/sysext/rpm-payload.sh")
    build_recipe = ctx.repo_text("units/platform/state/sysext/build.sh")
    label_ok = (
        "cpio -idm" in rpm_payload
        and "cp -a --" in rpm_payload
        and '"$self_dir/label.sh"' in build_recipe
        and build_recipe.index('"$self_dir/label.sh"') < build_recipe.index("--make-ddi=sysext")
    )
    ctx.record(
        label_ok,
        "RPM extraction preserves setuid/setgid modes and every layer is SELinux-labeled before packing",
    )

    workflow = ctx.repo_text(".github/workflows/publish-sysext.yml")
    caller = ctx.repo_text(".github/workflows/publish.yml")
    publish_ok = (
        "plan-publish" in caller
        and "uses: ./.github/workflows/publish-sysext.yml" in caller
        and "host: ${{ matrix.host }}" in caller
        and "layer: ${{ matrix.layer }}" in caller
        and "--closure-dir" in workflow
        and "--image-packages" in workflow
        and 'layer.py" image-packages' in workflow
        and "CLOSURE=$CLOSURE" in workflow
        and "zellij-payload.sh" not in workflow
        and "zellij.env" not in workflow
        and all(
            f"units/platform/state/sysext/{name}" in workflow
            for name in (
                "onepassword-payload.sh",
                "zen-payload.sh",
                "tailscale-payload.sh",
            )
        )
    )
    ctx.record(
        publish_ok,
        "the publish workflow builds every layer and stages each layer's pinned releases and shared closure",
    )

    onepassword_workflow_ok = (
        bool(ctx.text(_layer_rel(CREDENTIAL_LAYER, "1password.env")).strip())
        and "units/platform/state/sysext/onepassword-payload.sh" in workflow
        and re.search(r'--config "/repo/\$SOURCE_REL/1password\.env"', workflow) is not None
        and 'roots+=("$payload/opt")' in workflow
    )
    ctx.record(
        onepassword_workflow_ok,
        "the credential layer carries the pinned 1Password RPM payload under /opt",
    )


def check_tailscale(ctx: Context) -> None:
    pins = load_env(ctx.unit(_layer_rel(NETWORK_LAYER, "tailscale.env")))
    version = (pins or {}).get("TAILSCALE_VERSION", "")
    sha = (pins or {}).get("TAILSCALE_SHA256_AMD64", "")
    pin_ok = (
        pins is not None
        and re.fullmatch(r"1\.(10[6-9]|[2-9][0-9])\.[0-9]+", version) is not None
        and re.fullmatch(r"[0-9a-f]{64}", sha) is not None
        and (load_env(ctx.unit("state/pins.env")) or {}).get("TAILSCALE_VERSION") is None
    )
    ctx.record(
        pin_ok,
        "the Tailscale pin is >=1.106, carries a tarball hash and lives in the network layer",
        f"{version} {sha}" if not pin_ok else "",
    )
    containerfile = ctx.text("image/Containerfile")
    code = "\n".join(
        line for line in containerfile.splitlines() if not line.lstrip().startswith("#")
    )
    manifest = _layer_manifest(ctx, NETWORK_LAYER)
    network_payload = _layer_payload(ctx, NETWORK_LAYER)
    network_packages = _layer_packages(ctx, NETWORK_LAYER)
    tailscaled = ctx.text(_layer_rel(NETWORK_LAYER, "usr/lib/systemd/system/tailscaled.service"))
    tmpfiles = ctx.text(_layer_rel(NETWORK_LAYER, "usr/lib/tmpfiles.d/homelab-laptop-network.conf"))
    recipe = ctx.repo_path("units/platform/state/sysext/tailscale-payload.sh")
    recipe_text = _read(recipe)
    workflow = ctx.repo_text(".github/workflows/publish-sysext.yml")
    layer_ok = (
        network_packages == ["tailscale"]
        and "units/platform/state/sysext/tailscale-payload.sh" in workflow
        and '--config "$SOURCE_DIR/tailscale.env"' in workflow
        and recipe.is_file()
        and os.access(recipe, os.X_OK)
        and "TAILSCALE_VERSION" in recipe_text
        and "TAILSCALE_SHA256_AMD64" in recipe_text
        and "sha256sum" in recipe_text
        and "install -m 0755" in recipe_text
    )
    ctx.record(
        layer_ok,
        "the network layer carries only Tailscale and stages its pinned tarball into /usr/bin",
    )
    units_ok = (
        manifest.get("capability") == "/usr/bin/tailscale"
        and manifest.get("tmpfiles") is True
        and "multi-user.target:tailscaled.service" in _manifest_units(manifest, "enable_units")
        and "multi-user.target:tailscale-operator.service"
        in _manifest_units(manifest, "enable_units")
        and "/usr/lib/systemd/system/tailscaled.service" in network_payload
        and "/usr/lib/systemd/system/tailscale-operator.service" in network_payload
        and "/usr/lib/tmpfiles.d/homelab-laptop-network.conf" in network_payload
        and "TS_DEBUG_FIREWALL_MODE=nftables" in tailscaled
        and "After=network-pre.target systemd-resolved.service firewalld.service" in tailscaled
        and "StateDirectory=tailscale" in tailscaled
        and "d /var/lib/tailscale 0700 root root -" in tmpfiles
        and not ctx.exists("state/rootfs/usr/lib/systemd/system/tailscaled.service")
        and not ctx.exists("state/rootfs/usr/lib/systemd/system/tailscale-operator.service")
        and not ctx.exists("state/rootfs/usr/lib/systemd/system/tailscaled.service.d")
        and not any(
            "tailscale" in line.lower()
            and "tailscale.xml" not in line
            and "tailscale-up.service" not in line
            and "tailscale-authkey" not in line
            and "tailscale-enrolled" not in line
            for line in code.splitlines()
        )
        and re.search(r"TAILSCALE_|tailscale_\$\{TAILSCALE_VERSION\}", code) is None
    )
    ctx.record(
        units_ok,
        "the network layer owns tailscaled and the operator unit with nftables/firewalld integration, "
        "explicit enablement and state tmpfiles, and the image carries none of it",
    )


def check_unlock(ctx: Context) -> None:
    login = ctx.text("state/rootfs/etc/pam.d/login")
    sudo_text = ctx.text("state/rootfs/etc/pam.d/sudo")
    login_ok = (
        len(re.findall(r"pam_u2f\.so", login)) == 1
        and re.search(
            r"^auth +sufficient +pam_u2f\.so authfile=/etc/u2f_mappings "
            r"cue userpresence=1 pinverification=1$",
            login,
            re.MULTILINE,
        )
        is not None
    )
    ctx.record(
        login_ok,
        "login's one u2f line asks for the key and its PIN",
        "pinverification=1 is what keeps a docked token from unlocking the machine alone",
    )
    ctx.record(
        "authfile=/etc/u2f_mappings" in login and "authfile=/etc/u2f_mappings" in sudo_text,
        "login and escalation read the same shipped FIDO2 mapping",
        "one mapping is what makes the login durable across rebuilds",
    )
    u2f_line = line_number(login, r"pam_u2f\.so")
    password_line = line_number(login, r"^auth +substack +system-auth$")
    ctx.record(
        u2f_line > 0 and password_line > 0 and u2f_line < password_line,
        "the u2f line runs ahead of the password stack",
    )
    util_linux_ok = all(
        has_line(login, line)
        for line in (
            "account    required     pam_nologin.so",
            "password   include      system-auth",
            "session    required     pam_selinux.so open",
            "session    required     pam_namespace.so",
            "-session   optional     pam_ck_connector.so",
        )
    )
    ctx.record(
        util_linux_ok,
        "the shipped login stack keeps util-linux's lines",
    )
    ctx.record(
        not ctx.exists("state/rootfs/etc/pam.d/greetd")
        and not ctx.exists("state/rootfs/etc/pam.d/greetd-greeter"),
        "the greeter's PAM service is left to greetd",
    )
    containerfile = ctx.text("image/Containerfile")
    ctx.record(
        re.search(r"^ +pam-u2f pamu2fcfg", containerfile, re.MULTILINE) is not None
        and "test -f /usr/lib64/security/pam_u2f.so" in containerfile,
        "the image installs pam-u2f and pamu2fcfg and proves the module is there",
    )
    build_mapping_ok = (
        "test -s /etc/u2f_mappings" in containerfile
        and "stat -c %U:%G /etc/u2f_mappings" in containerfile
        and "stat -c %a /etc/u2f_mappings" in containerfile
        and "grep -qE '^[^#:]+:[^:]*,.*' /etc/u2f_mappings" in containerfile
        and "! grep -qF '+pin' /etc/u2f_mappings" in containerfile
    )
    ctx.record(
        build_mapping_ok,
        "the build proves the shipped mapping is root-owned 0644, populated and PIN-free",
    )
    ctx.record(
        re.search(r"^ +(pcsc-lite|pcscd|opensc) ", containerfile, re.MULTILINE) is None,
        "no PC/SC or smartcard stack enters the image",
    )
    runbook = ctx.text("runbook.md")
    ctx.record(
        "systemd-cryptenroll --fido2-device=auto --fido2-with-client-pin=yes" in runbook
        and "pamu2fcfg -n -u smores" in runbook,
        "the laptop runbook carries the token enrolment commands",
    )
    ctx.record(
        "diff /usr/etc/u2f_mappings /etc/u2f_mappings" in runbook,
        "the laptop runbook says to reconcile the runtime mapping after an upgrade",
    )
    ctx.record(
        "burns one of its attempts" in runbook,
        "the laptop runbook warns that a wrong lock-screen PIN spends a token attempt",
        "the lock screen's PIN prompt goes to the token; only a failed pam_u2f reaches "
        "the password",
    )


def check_updates(ctx: Context) -> None:
    facts = ctx.repo_text("units/platform/state/hosts.d/laptop.env")
    containerfile = ctx.text("image/Containerfile")
    update_path_ok = (
        has_line(facts, 'PLANE_UPGRADE_ARGS=""')
        and has_line(facts, 'PLANE_ONCALENDAR="daily"')
        and has_line(facts, "PLANE_TIMER_PERSISTENT=true")
        and re.search(r"^ +image-update\.timer \\$", containerfile, re.MULTILINE) is not None
        and "systemctl mask bootc-fetch-apply-updates.timer rpm-ostreed-automatic.timer"
        in containerfile
        and (
            "grep -qxF 'ExecStart=/usr/bin/bootc upgrade' "
            "/usr/lib/systemd/system/image-update.service"
        )
        in containerfile
        and "test -e /etc/systemd/system/timers.target.wants/image-update.timer" in containerfile
        and "test -L /etc/systemd/system/bootc-fetch-apply-updates.timer" in containerfile
        and not ctx.exists(
            "state/rootfs/usr/lib/systemd/system/bootc-fetch-apply-updates.service.d"
        )
        and not ctx.exists("state/rootfs/usr/lib/systemd/system/bootc-fetch-apply-updates.timer.d")
    )
    ctx.record(
        update_path_ok,
        "the daily window is this host's fact, its render stages, and the vendor updater is masked",
        "the enabled timer, the rendered ExecStart and the vendor mask are the update "
        "path; one of them is gone",
    )

    reminder_unit = ctx.text("state/rootfs/usr/lib/systemd/user/bootc-update-reminder.service")
    reminder_shim = ctx.unit("state/rootfs/usr/libexec/bootc-update-reminder")
    shim_text = _read(reminder_shim)
    reminder_unit_ok = (
        has_line(reminder_unit, "Type=oneshot")
        and has_line(reminder_unit, "ExecStart=/usr/libexec/bootc-update-reminder")
        and re.search(r"^Description=.*image-update", reminder_unit, re.MULTILINE) is not None
        and has_line(reminder_unit, "WantedBy=default.target")
        and reminder_shim.is_file()
        and os.access(reminder_shim, os.X_OK)
        and shim_text.startswith("#!/bin/sh\n")
        and "rpm-ostree status --json" in shim_text
        and "notify-send --app-name=bootc" in shim_text
        and "MARKER_NAME=bootc-update-pending" in shim_text
        and "homelab.laptop.bootc_update_reminder" not in shim_text
        and "venv/bin/python" not in shim_text
        and re.search(
            r"^ +systemctl --global enable bootc-update-reminder\.service;",
            containerfile,
            re.MULTILINE,
        )
        is not None
        and re.search(r"^ +(.* )?libnotify[ ;]", containerfile, re.MULTILINE) is not None
        and "test -x /usr/bin/notify-send" in containerfile
    )
    ctx.record(
        reminder_unit_ok,
        "the reminder names the unit that stages, and is a user unit enabled globally",
        "a per-user preset cannot work: a bootc build has no logged-in user, and "
        "greetd's autologin session has no login shell for /etc/profile.d",
    )

    other_writers = [
        str(path)
        for path in _walk_files([ctx.unit("state/rootfs"), ctx.unit("src/homelab/laptop")])
        if "bootc-update-pending" in _read(path)
        and path
        not in (
            reminder_shim,
            ctx.unit("src/homelab/laptop/bootc_update_reminder.py"),
            ctx.unit("src/homelab/laptop/check.py"),
        )
    ]
    reminder_logic_ok = (
        "rpm-ostree status --json" in shim_text
        and "jq -r" in shim_text
        and "notify-send --app-name=bootc" in shim_text
        and "MARKER_NAME=bootc-update-pending" in shim_text
        and 'REBOOT_COMMAND="sudo systemctl reboot"' in shim_text
        and not other_writers
    )
    ctx.record(
        reminder_logic_ok,
        "the marker is read from rpm-ostree every session, and only the reminder writes it",
        f"other writers={other_writers or 'none'}",
    )
    runbook = ctx.text("runbook.md")
    readme = ctx.text("README.md")
    ctx.record(
        f"{TILDE_HOME}.local/state/bootc-update-pending" in runbook
        and f"{TILDE_HOME}.local/state/bootc-update-pending" in readme,
        "the docs name the marker path the reminder writes",
    )


def check_materia_host(ctx: Context) -> None:
    """The laptop is a full Materia host: controller, keys and agent component."""

    containerfile = ctx.text("image/Containerfile")
    modules = [
        line.strip()
        for line in ctx.text("image/modules.txt").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    manifest = ctx.repo_text("units/materia/state/MANIFEST.toml")
    component = ctx.repo_text("units/materia/state/components/agent-laptop/MANIFEST.toml")
    component_root = ctx.repo_path("units/materia/state/components/agent-laptop")
    resources = (
        [path.relative_to(component_root).as_posix() for path in _walk_files([component_root])]
        if component_root.is_dir()
        else []
    )
    host_manifest_ok = (
        "[Hosts.smorespro]" in manifest
        and 'Components = ["principals", "agent-laptop"]' in manifest
        and "agent-laptop" in component
        and "materia-runtime" in modules
        and "container-policy" in modules
        and "boot-secrets" not in modules
        and "tailnet" not in modules
    )
    ctx.record(
        host_manifest_ok,
        "smorespro is a Materia host with agent-laptop and no boot-vault/tailnet module",
        f"modules={modules}",
    )

    required_resources = {
        "MANIFEST.toml",
        "agent-laptop-setup.service",
        "agent-laptop-setup.sh",
        "templates/coding/AGENTS.md",
        "templates/coding/agent-coding.container.txt",
        "templates/coding/mise-agent.toml",
        "templates/coding/opencode.json",
        "templates/coding/shell/opencode/bash",
        "agent-laptop-agentgateway.container",
        "agent-laptop-agentgateway-egress.container",
        "agent-laptop-tools.network",
        "agent-laptop-tools-egress.network",
        "agent-laptop-egress.network",
        "gateway/agents.yaml",
        "gateway/agents-egress.yaml",
    }
    resources_ok = required_resources <= set(resources)
    server_only = [
        name
        for name in resources
        if any(
            token in name.lower()
            for token in ("assistant", "llama", "agent-model", "agent-collect", "browser")
        )
    ]
    secrets_declared = 'Secrets = ["agent-laptop-coding-password"]' in component
    config_ok = (
        '"type": "remote"'
        in ctx.repo_text(
            "units/materia/state/components/agent-laptop/templates/coding/opencode.json"
        )
        and "agent-tools.stonecat-jazz.ts.net/mcp"
        in ctx.repo_text(
            "units/materia/state/components/agent-laptop/templates/coding/opencode.json"
        )
        and 'mcp.tool.name == "search"'
        in ctx.repo_text("units/materia/state/components/agent-laptop/gateway/agents.yaml")
        and "agent-tools.stonecat-jazz.ts.net:443"
        in ctx.repo_text("units/materia/state/components/agent-laptop/gateway/agents-egress.yaml")
    )
    ctx.record(
        resources_ok and not server_only and secrets_declared and config_ok,
        "agent-laptop is laptop-tailored with rootless agent-coding seeding, coding password and secret-free MCP gateways",
        f"missing={sorted(required_resources - set(resources))} server_only={server_only}",
    )

    service = ctx.text("state/systemd/materia-update.service")
    timer = ctx.text("state/systemd/materia-update.timer")
    tailscale_up = ctx.text("state/systemd/tailscale-up.service")
    tmpfiles = ctx.text("state/rootfs/usr/lib/tmpfiles.d/homelab.conf")
    fragment = ctx.repo_text(
        "units/platform/state/modules/materia-runtime/fragments/laptop.Containerfile"
    )
    controller_ok = (
        "MATERIA_HOSTNAME=smorespro" in service
        and "MATERIA_SOURCE_SUBPATH=units/materia/state" in service
        and "MATERIA_SOURCE__URL=https://github.com/smores56/homelab" in service
        and "MATERIA_ROLLBACK__KIND=service" in service
        and "MATERIA_ATTRIBUTES=sops" in service
        and "MATERIA_SOPS__BASE_DIR=secrets" in service
        and "MATERIA_SOPS__VAULTS=vault.yml" in service
        and "SOPS_AGE_KEY_FILE=/run/materia-age/keys.txt" in service
        and "--volume /var/lib/homelab/age:/run/materia-age:ro" in service
        and "MATERIA_SCRIPTS_DIR=/var/lib/materia/scripts" in service
        and "Requires=podman.socket" in service
        and "After=network-online.target" in service
        and "Wants=network-online.target" in service
        and "ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete" in service
        and "TimeoutStartSec=900" in service
        and "WantedBy=multi-user.target" in service
        and "OnFailure=" not in service
        and "deploy-page" not in service
        and "Before=greetd.service" not in service
        and "Before=graphical.target" not in service
        and "OnCalendar=*-*-* 05:00:00 America/New_York" in timer
        and "RandomizedDelaySec=300" in timer
        and "Persistent=true" in timer
        and "Unit=materia-update.service" in timer
        and "WantedBy=timers.target" in timer
        and "LoadCredential=tailscale-authkey:/etc/homelab/tailscale-authkey" in tailscale_up
        and "ConditionPathExists=/etc/homelab/tailscale-authkey" in tailscale_up
        and "ConditionPathExists=!/var/lib/homelab/tailscale-enrolled" in tailscale_up
        and "After=network-online.target sysext-boot.service sysext-first-boot.service tailscaled.service firewalld.service"
        in tailscale_up
        and "ExecStartPre=/usr/bin/install -d -m 0700 /var/lib/homelab" in tailscale_up
        and "--hostname=smorespro" in tailscale_up
        and "--ssh=false" in tailscale_up
        and "ExecStartPost=/usr/bin/touch /var/lib/homelab/tailscale-enrolled" in tailscale_up
        and "Before=greetd.service" not in tailscale_up
    )
    ctx.record(
        controller_ok,
        "the Materia controller pulls the central vault after network and failure cannot block the local shell",
        "service/timer/tailscale-up ordering or provisioning keys drifted",
    )

    image_ok = (
        "policycoreutils podman" in containerfile
        and "COPY units/hosts/laptop/state/systemd/ /usr/lib/systemd/system/" in containerfile
        and "test -x /usr/bin/podman" in containerfile
        and "test -f /usr/lib/systemd/system/materia-update.service" in containerfile
        and "test -e /etc/systemd/system/multi-user.target.wants/materia-update.service"
        in containerfile
        and "test -e /etc/systemd/system/timers.target.wants/materia-update.timer" in containerfile
        and "test -L /etc/systemd/system/sockets.target.wants/podman.socket" in containerfile
        and "test -f /etc/selinux/targeted/policy/policy.35" in containerfile
        and "test ! -e /var/lib/homelab/age/keys.txt" in containerfile
        and "test ! -e /etc/homelab/tailscale-authkey" in containerfile
        and "semanage fcontext -N -a -t bin_t '/var/lib/materia/scripts(/.*)?'" in fragment
        and "semodule -N --refresh" in fragment
        and "semanage fcontext -l" in fragment
        and has_line(tmpfiles, "d /var/lib/materia 0700 root root -")
        and has_line(tmpfiles, "d /var/lib/materia/scripts 0755 root root -")
        and has_line(tmpfiles, "Z /var/lib/materia/scripts - - - -")
        and has_line(tmpfiles, "d /var/lib/homelab 0700 root root -")
        and has_line(tmpfiles, "d /var/lib/homelab/age 0700 root root -")
    )
    ctx.record(
        image_ok,
        "the laptop bootc image carries Podman socket, controller units, SELinux labels and tmpfiles state dirs",
    )

    policy_path = ctx.repo_path("units/platform/state/containers/policy.d/laptop.json")
    policy_ok = False
    try:
        policy = json.loads(_read(policy_path))
        docker = policy["transports"]["docker"] if "transports" in policy else policy
        policy_ok = (
            docker["ghcr.io/stryan/materia"] == [{"type": "insecureAcceptAnything"}]
            and docker["cr.agentgateway.dev/agentgateway"] == [{"type": "insecureAcceptAnything"}]
            and docker["ghcr.io/smores56/homelab"][0]["keyPath"]
            == "/etc/pki/containers/homelab.pub"
        )
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        policy_ok = False
    ctx.record(
        policy_ok,
        "the laptop container policy trusts Materia, the agentgateway image and signed homelab images",
    )

    secret_pattern = r"AGE-SECRET-KEY-|tskey-auth-|BEGIN [A-Z ]*PRIVATE KEY"
    secret_hits = _contains_any(
        [
            ctx.unit("state/rootfs"),
            ctx.unit("state/systemd"),
            ctx.unit("image/fragments"),
        ],
        secret_pattern,
    )
    component_secret_hits = (
        _contains_any([component_root], r"AGE-SECRET-KEY-|tskey-auth-|BEGIN [A-Z ]*PRIVATE KEY")
        if component_root.is_dir()
        else []
    )
    no_image_secrets = (
        not secret_hits
        and not component_secret_hits
        and not ctx.exists("state/rootfs/var/lib/homelab/age/keys.txt")
        and not ctx.exists("state/rootfs/etc/homelab/tailscale-authkey")
        and "test ! -e /var/lib/homelab/age/keys.txt" in containerfile
        and "test ! -e /etc/homelab/tailscale-authkey" in containerfile
        and "test ! -e /var/lib/homelab/tailscale-enrolled" in containerfile
    )
    ctx.record(
        no_image_secrets,
        "no machine age identity, tailscale auth key, private key or first-sync marker enters the image",
        "\n".join(secret_hits + component_secret_hits),
    )

    runbook = ctx.text("runbook.md")
    readme = ctx.text("README.md")
    docs_ok = (
        "Materia host" in runbook
        and "/var/lib/homelab/age/keys.txt" in runbook
        and "sudo install -m 0600 -o root -g root" in runbook
        and "/etc/homelab/tailscale-authkey" in runbook
        and "sudo systemctl start materia-update.service" in runbook
        and "sudo systemctl restart tailscale-up.service" in runbook
        and "/var/lib/materia/first-sync.complete" in runbook
        and "sudo journalctl -b -u materia-update.service --no-pager" in runbook
        and "sudo git -C /var/lib/materia/source rev-parse HEAD" in runbook
        and "sudo test -f /var/lib/materia/components/agent-laptop/MANIFEST.toml" in runbook
        and "does not block the local shell" in runbook
        and "drift" in runbook.lower()
        and "Materia host" in readme
        and "/var/lib/homelab/age/keys.txt" in readme
        and "/etc/homelab/tailscale-authkey" in readme
        and "/var/lib/materia/first-sync.complete" in readme
        and "agent-laptop" in readme
    )
    ctx.record(
        docs_ok,
        "the laptop runbook and README document Materia provisioning, first sync, health and drift checks",
    )


def check_home_layout(ctx: Context) -> None:
    runbook = ctx.text("runbook.md")
    normalized = (
        f"sudo usermod --home {home('smores')} smores" in runbook
        and f"sudo usermod --home {home('agent')} agent" in runbook
        and re.search(r"\busermod\b[^\n]*\s(?:-m|--move-home)(?=\s|$)", runbook) is None
        and "homelab-tooling home-layout check smores" in runbook
    )
    ctx.record(normalized, "the laptop runbook normalizes the owner home without moving it")


def check_publish_scope(ctx: Context) -> None:
    try:
        top = subprocess.run(
            ["git", "-C", str(ctx.repo), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        top = None
    if top is None or top.returncode != 0:
        print(
            "skip the caller delegates the trigger and the boot set still derives "
            f"(no checkout at {ctx.repo}: the derivation reads git)"
        )
        return
    try:
        checkout = Path(top.stdout.strip()).resolve()
    except OSError:
        checkout = Path("")
    if checkout != ctx.repo.resolve():
        print(
            "skip the caller delegates the trigger and the boot set still derives "
            f"(no checkout at {ctx.repo}: the derivation reads git)"
        )
        return
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "publish-scope",
            "--host",
            "laptop",
            "--check",
        ],
        cwd=ctx.repo,
        capture_output=True,
        text=True,
        check=False,
    )
    detail = (proc.stdout + proc.stderr).strip()
    ctx.record(
        proc.returncode == 0,
        "the caller delegates the trigger and the boot set still derives",
        detail,
    )


SECTIONS: tuple[Callable[[Context], None], ...] = (
    check_boot,
    check_containerfile,
    check_display,
    check_escalation,
    check_onepassword,
    check_pins,
    check_services,
    check_sshd,
    check_session,
    check_shell,
    check_signing,
    check_sysext,
    check_tailscale,
    check_unlock,
    check_updates,
    check_materia_host,
    check_home_layout,
)


def default_root() -> Path:
    return Path(__file__).resolve().parents[3]


def run(*, root: Path | None = None) -> int:
    unit_root = default_root() if root is None else root
    ctx = Context(unit_root)
    for section in SECTIONS:
        section(ctx)
    check_publish_scope(ctx)
    print(f"\n{ctx.passed} passed, {ctx.failed} failed")
    return 0 if ctx.failed == 0 else 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root: Path | None = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--root":
            if index + 1 >= len(args):
                print("usage: python3 -m homelab.laptop.check [--root DIR]", file=sys.stderr)
                return 2
            root = Path(args[index + 1]).resolve()
            index += 2
        elif arg in ("-h", "--help"):
            print("usage: python3 -m homelab.laptop.check [--root DIR]")
            return 0
        else:
            print(
                f"homelab.laptop.check: unknown argument: {arg}\n"
                "usage: python3 -m homelab.laptop.check [--root DIR]",
                file=sys.stderr,
            )
            return 2
    return run(root=root)


if __name__ == "__main__":
    raise SystemExit(main())
