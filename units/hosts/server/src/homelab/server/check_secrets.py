"""Password, secret-delivery and health-list assertions (ported from secrets.sh)."""

from __future__ import annotations

import re

from .check import Context, Report

CF = "units/hosts/server/image/Containerfile"
ROOTFS = "units/hosts/server/state/rootfs"
SYSTEMD = "units/hosts/server/state/systemd"
MATERIA = "units/materia/state/components"
DEPLOY_UNITS = f"{ROOTFS}/usr/share/homelab/deploy-units.txt"

SELF_SKIPPING = {
    "tailscale-up.service",
    "access-bootstrap.service",
    "sysext-first-boot.service",
}
UNLISTED_WHY = {
    "cryptsetup-hdd.service",
    "tailscale-ssh-off.service",
    "nvidia-cdi.service",
    "selinux-nvidia-map.service",
    "boot-rw.service",
    "boot-counter.service",
    "boot-counter-arm.service",
    "var-lib-restic-ssd.mount",
    "var-lib-restic-hdd.mount",
    "zfs-ready@raw-files.service",
    "zfs-ready@raw-photos.service",
    "zfs-ready@raw-books.service",
    "zfs-ready@raw-music.service",
    "zfs-ready@raw-wallpapers.service",
    "zfs-ready@raw-email.service",
    "zfs-ready@raw-calendar.service",
    "zfs-ready@raw-github.service",
    "zfs-ready@cache.service",
    "cache-quota.service",
    # sysext-boot is a day-one no-op on this host because it configures no
    # layers; a layer fault cannot be fixed by rolling back the bootc image.
    "sysext-boot.service",
}


def _libexec_programs_from_text(text: str) -> set[str]:
    found: set[str] = set()
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        for match in re.finditer(r"/usr/libexec/[A-Za-z0-9._-]*[A-Za-z0-9_-]", line):
            found.add(match.group(0).rsplit("/", 1)[1])
    return found


def _libexec_programs(ctx: Context, paths: list[str]) -> set[str]:
    found: set[str] = set()
    for relative in paths:
        target = ctx.path(relative)
        if not target.exists():
            continue
        files = (
            [target]
            if target.is_file()
            else [child for child in sorted(target.rglob("*")) if child.is_file()]
        )
        for file in files:
            if "check" in file.parts:
                continue
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            found.update(_libexec_programs_from_text(text))
    return found


def _wildcard_hits(ctx: Context) -> list[str]:
    hits: list[str] = []
    for relative in (SYSTEMD, ROOTFS):
        for file in ctx.iter_files(relative):
            try:
                lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            rel = file.relative_to(ctx.root).as_posix()
            for number, line in enumerate(lines, 1):
                if not re.search(r"\b0\.0\.0\.0\b|\[::\]", line):
                    continue
                if "PublishPort=127.0.0.1" in line:
                    continue
                rendered = f"{rel}:{number}:{line}"
                if re.search(r":[0-9]+:(?:Exec|Environment)=", rendered):
                    if not any(candidate.startswith("Network=host") for candidate in lines):
                        continue
                hits.append(rendered)
    return hits


def _local_unit_file(ctx: Context, unit: str) -> bool:
    if ctx.is_file(f"{SYSTEMD}/{unit}"):
        return True
    if ctx.plane_dir.joinpath(unit).is_file():
        return True
    match = re.fullmatch(r"([^@]+)@(.+)\.service", unit)
    if match:
        base = match.group(1)
        if ctx.is_file(f"{SYSTEMD}/{base}@.service"):
            return True
        if ctx.plane_dir.joinpath(f"{base}@.service").is_file():
            return True
    return False


def _secret_tmpfs_ok(ctx: Context) -> list[str]:
    missing: list[str] = []
    for relative in ("units/hosts/server/state",):
        for file in ctx.iter_files(relative):
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "type=mount" not in text:
                continue
            if "Tmpfs=/run/secrets" not in text and "--tmpfs /run/secrets" not in text:
                missing.append(file.relative_to(ctx.root).as_posix())
    return missing


def run(ctx: Context, report: Report) -> None:
    manifest = f"{ROOTFS}/usr/share/homelab/secrets.manifest"
    report.check(
        "the account hash is a boot-bundle manifest value",
        ctx.has_re(
            manifest,
            r"^smores-password-hash\.yaml[ \t]+boot-secrets[ \t]+hosts\.server\.smores\.password_hash[ \t]+root[ \t]+root[ \t]+0400[ \t]+value$",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the restic password is a boot-bundle manifest value",
        ctx.has_re(
            manifest,
            r"^restic-password\.yaml[ \t]+boot-secrets[ \t]+hosts\.server\.restic\.password[ \t]+root[ \t]+root[ \t]+0400[ \t]+value$",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the host R2 pair is a boot-bundle manifest env document",
        ctx.has_re(
            manifest,
            r"^r2-credentials\.yaml[ \t]+boot-secrets[ \t]+hosts\.server\.r2[ \t]+root[ \t]+root[ \t]+0400[ \t]+env$",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the tailscale key is a boot-bundle manifest document",
        ctx.has_re(
            manifest,
            r"^tailscale\.yaml[ \t]+boot-secrets[ \t]+hosts\.server\.tailscale[ \t]+root[ \t]+root[ \t]+0400[ \t]+document$",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the renderer reads the hash from ciphertext",
        ctx.has(
            "units/materia/state/secrets/vault.yml",
            "units/tooling/src/homelab/tooling/render_ignition.py",
        ),
    )
    report.check(
        "the boot-bundle tooling projects the indexed boot leaves",
        ctx.nonempty("units/tooling/src/homelab/tooling/boot_secrets.py")
        and ctx.has("boot-secrets", "units/tooling/src/homelab/tooling/boot_secrets.py"),
    )
    operator_pattern = "units/hosts/server/state/ignition/operator/smores-password-hash"
    required_elsewhere = False
    for relative in ("units", "docs"):
        target = ctx.rel(relative)
        if not target.exists():
            continue
        for file in target.rglob("*"):
            if not file.is_file():
                continue
            posix = file.as_posix()
            if "/src/homelab/server/" in posix or "/tests/" in posix:
                continue
            try:
                if operator_pattern in file.read_text(encoding="utf-8"):
                    required_elsewhere = True
                    break
            except (OSError, UnicodeDecodeError):
                continue
        if required_elsewhere:
            break
    report.check("the operator hash file is required nowhere", not required_elsewhere)

    password_unit = f"{SYSTEMD}/user-password.service"
    report.check("the password unit exists", ctx.nonempty(password_unit))
    report.check("image enables user-password.service", ctx.has("user-password.service", CF))
    report.check(
        "the password unit requires the decrypt unit",
        ctx.has_line_re(password_unit, r"^Requires=.*sops-decrypt\.service"),
    )
    report.check(
        "the password unit is ordered after the decrypt unit",
        ctx.has_line_re(password_unit, r"^After=.*sops-decrypt\.service"),
    )
    report.check(
        "the password unit is skipped without its ciphertext",
        ctx.has(
            "ConditionPathExists=/run/homelab/secrets/smores-password-hash.yaml",
            password_unit,
        ),
    )
    report.check(
        "the password unit runs the installed guard",
        ctx.has("ExecStart=/usr/libexec/user-password", password_unit),
    )
    report.check(
        "the image installs the password guard without the retired seed",
        ctx.has(
            "for command in access-lockdown sops-decrypt selinux-policy-converge user-password data-health; do",
            CF,
        )
        and ctx.lacks("secrets-seed", CF),
    )
    report.check(
        "the server image bakes no runtime vault or secrets index",
        ctx.lacks("units/materia/state/secrets/vault.yml", CF)
        and ctx.lacks("/etc/homelab/secrets/vault.yml", CF)
        and ctx.lacks("secrets.index.json", CF)
        and ctx.lacks("/usr/libexec/secrets-index", CF),
    )
    report.check(
        "the boot decrypt reads the host-staged age bundle and manifest",
        ctx.has(
            'BOOT_BUNDLE_PATH = "/var/lib/homelab/boot-secrets"',
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        )
        and ctx.has(
            'BOOT_MANIFEST_PATH = "/usr/share/homelab/secrets.manifest"',
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        )
        and ctx.has(
            'age_key = _env("SMORTRESS_AGE_KEY", "/var/lib/homelab/age/keys.txt")',
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        )
        and ctx.has(
            '[age_bin, "--decrypt", "--identity", age_key, src]',
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        ),
    )
    report.check(
        "the boot decrypt unit runs only the bundle decrypt",
        ctx.has("ExecStart=/usr/libexec/sops-decrypt", f"{SYSTEMD}/sops-decrypt.service")
        and ctx.lacks("secrets-seed", f"{SYSTEMD}/sops-decrypt.service"),
    )
    report.check(
        "the password unit carries no usermod of its own",
        not re.search(r"usermod|chpasswd", ctx.directive_text(password_unit)),
    )
    report.check(
        "the guard applies the hash through chpasswd",
        ctx.has(
            '["chpasswd", "-e"]', "units/boot-helper/src/homelab/boot_helper/server_services.py"
        ),
    )
    report.check(
        "the hash never reaches argv",
        ctx.lacks("usermod -p", "units/boot-helper/src/homelab/boot_helper/server_services.py"),
    )
    report.check(
        "the guard changes only smores",
        ctx.has(
            'account = "smores"', "units/boot-helper/src/homelab/boot_helper/server_services.py"
        ),
    )
    report.check(
        "the guard refuses a non-sha512crypt value",
        ctx.has(
            "does not hold a sha512crypt hash",
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        ),
    )
    zone = f"{ROOTFS}/etc/firewalld/zones/tailscale.xml"
    report.check("firewall binds tailscale0", ctx.has('<interface name="tailscale0"/>', zone))
    report.check("firewall permits ssh only on that zone", ctx.has('<service name="ssh"/>', zone))
    report.check(
        "no wildcard listener address in units or rootfs",
        not _wildcard_hits(ctx),
        "; ".join(_wildcard_hits(ctx)),
    )

    static_quadlets = [
        path.relative_to(ctx.root).as_posix()
        for pattern in (
            "units/hosts/server/state/quadlet/*.container",
            "units/hosts/server/state/quadlet/*.network",
        )
        for path in ctx.glob(pattern)
    ]
    report.check(
        "the application Quadlets are all Materia components",
        not static_quadlets,
        "static: " + " ".join(static_quadlets),
    )
    missing_tmpfs = _secret_tmpfs_ok(ctx)
    report.check(
        "a mounted secret has a /run/secrets tmpfs in every delivery",
        not missing_tmpfs,
        " ".join(missing_tmpfs),
    )
    report.check("the image copies no quadlet", ctx.lacks("units/hosts/server/state/quadlet/", CF))
    report.check("image enables boot-counter-arm.service", ctx.has("boot-counter-arm.service", CF))

    arm_unit = "boot-counter-arm.service"
    report.check("the counter arm unit exists", bool(ctx.plane_text(arm_unit).strip()))
    report.check(
        "the counter arm runs after greenboot's healthcheck",
        ctx.plane_has(arm_unit, "greenboot-healthcheck.service")
        and any(
            line.startswith("After=") and "greenboot-healthcheck.service" in line
            for line in ctx.plane_text(arm_unit).splitlines()
        ),
    )
    report.check(
        "the counter arm needs a green healthcheck",
        any(
            line.startswith("Requires=") and "greenboot-healthcheck.service" in line
            for line in ctx.plane_text(arm_unit).splitlines()
        ),
    )
    report.check(
        "the counter arm runs after a writable /boot",
        any(
            line.startswith("After=") and "boot-rw.service" in line
            for line in ctx.plane_text(arm_unit).splitlines()
        ),
    )
    report.check(
        "the counter arm sets the success flag and the counter",
        ctx.plane_line(
            arm_unit,
            "ExecStart=/usr/bin/grub2-editenv /boot/grub2/grubenv set boot_success=1 boot_counter=3",
        ),
    )
    report.check(
        "the counter arm clears the GRUB default",
        ctx.plane_line(
            arm_unit,
            "ExecStartPost=/usr/bin/grub2-editenv /boot/grub2/grubenv unset default",
        ),
    )

    comment_fixture = "# /usr/libexec/ghost-helper was retired with the old plane\n"
    report.check(
        "a comment naming /usr/libexec/<name> is not a dependency",
        not _libexec_programs_from_text(comment_fixture),
    )
    report.check(
        "a real /usr/libexec/<name> reference is still a dependency",
        _libexec_programs_from_text("ExecStart=/usr/libexec/ghost-helper\n") == {"ghost-helper"},
    )
    shim_lines = [line for line in ctx.lines(CF) if "for command in " in line]
    tooling_shim_commands = " " + " ".join(shim_lines) + " " if shim_lines else ""
    program_paths = [SYSTEMD, ROOTFS, "units/hosts/server/state/scripts"]
    programs = _libexec_programs(ctx, program_paths)
    for program in sorted(programs):
        rootfs_program = f"{ROOTFS}/usr/libexec/{program}"
        if ctx.is_file(rootfs_program):
            report.check(
                f"the image ships /usr/libexec/{program}",
                ctx.executable(rootfs_program),
            )
        elif ctx.has(f"/usr/libexec/{program}", CF):
            report.ok(f"the image installs /usr/libexec/{program}")
        elif ctx.has(f"/usr/libexec/{program}", "units/agents/agent-runtime/image/Containerfile"):
            report.ok(f"the runtime image installs /usr/libexec/{program}")
        elif bool(tooling_shim_commands) and re.search(
            rf"[ \t]{re.escape(program)}([ \t]|;)", tooling_shim_commands
        ):
            report.ok(f"the image installs /usr/libexec/{program} as a tooling shim")
        elif ctx.has(f"units/hosts/server/state/scripts/{program}.sh", CF):
            report.ok(f"the image installs /usr/libexec/{program} from the host tree")
        elif ctx.has(f"scripts/{program} /usr/libexec/{program}", CF):
            report.ok(f"the image installs /usr/libexec/{program} from the boot-helper module")
        else:
            report.check(
                f"the image installs /usr/libexec/{program}",
                False,
                f"no installed shim, rootfs file or image script provides {program}",
            )

    script_paths = [
        *[
            path.relative_to(ctx.root).as_posix()
            for pattern in (
                "units/hosts/server/state/scripts/*.sh",
                "units/hosts/server/state/scripts/*/*.sh",
            )
            for path in ctx.glob(pattern)
            if path.is_file()
        ]
    ]
    for program in script_paths:
        report.check(
            f"{program} is committed executable",
            ctx.tracked_mode(program) == "100755",
            ctx.tracked_mode(program) or "untracked",
        )
    report.check(
        "the loop installs every staged helper 0755",
        ctx.has('install -m 0755 "$f" "/usr/libexec/$(basename "${f%.sh}")"', CF),
    )
    report.check(
        "the image ships the static deploy-page shell helper only",
        ctx.has(
            "COPY units/platform/state/modules/boot-helper-runtime/scripts/deploy-page /usr/libexec/deploy-page",
            CF,
        )
        and ctx.lacks("secrets-index", CF)
        and ctx.lacks("homelab.tooling.cli", CF),
    )

    for unit in ("boot-counter-arm.service", "image-update.timer"):
        report.check(f"image enables {unit}", ctx.has(unit, CF))
    report.check(
        "notifications is a boot-bundle manifest document",
        ctx.has_re(
            manifest,
            r"^notifications\.yaml[ \t]+boot-secrets[ \t]+hosts\.server\.notifications[ \t]+root[ \t]+root[ \t]+0400[ \t]+document$",
            flags=re.MULTILINE,
        ),
    )

    report.check("the deploy wait list's unit file ships in the image", ctx.nonempty(DEPLOY_UNITS))
    report.check("the unit list is shipped by the rootfs copy", ctx.has(f"COPY {ROOTFS}/ /", CF))
    report.check(
        "the deploy wait list requires the decrypt step",
        ctx.has_line("sops-decrypt.service", DEPLOY_UNITS),
    )
    report.check(
        "the deploy wait list requires the pool", ctx.has_line("zpool.service", DEPLOY_UNITS)
    )
    report.check(
        "the deploy wait list requires no update unit (their secret is seeded after the first deploy)",
        not any(
            re.match(r"^image-update\.(service|timer)[ \t]*$", line)
            for line in ctx.lines(DEPLOY_UNITS)
            if not line.startswith("#")
        ),
    )
    unit_lines = []
    for line in ctx.lines(DEPLOY_UNITS):
        if re.match(r"^[ \t]*#", line):
            continue
        fields = line.split()
        if fields:
            unit_lines.append(fields[0])
    for unit in unit_lines:
        pattern = rf"(^|[ \t]){re.escape(unit)}([ \t]|;)"
        report.check(
            f"the health list lists only units the image enables: {unit}",
            re.search(pattern, ctx.containerfile_text(), re.MULTILINE) is not None,
        )
        unit_path = f"{SYSTEMD}/{unit}"
        if ctx.is_file(unit_path) and ctx.has_re(
            unit_path,
            r"^[ \t]*ConditionPathExists[ \t]*=[ \t]*!",
            flags=re.MULTILINE,
        ):
            report.fail(f"the health list lists no unit that skips itself: {unit}")
        else:
            report.ok(f"the health list lists no unit that skips itself: {unit}")

    enabled = ctx.image_enabled_units()
    report.check(
        "the enable parser finds the units the image enables",
        "sops-decrypt.service" in enabled,
    )
    report.check("the enable parser reads a non-empty unit set", bool(enabled))
    for unit in SELF_SKIPPING:
        if unit not in enabled:
            report.fail(
                f"the self-skipping names are enabled units: {unit} "
                "(stale exemption: the enable block does not name it, so drop the entry)"
            )
    consulted: set[str] = set()
    for unit in sorted(enabled):
        if not unit.endswith((".service", ".mount", ".socket")):
            continue
        if not _local_unit_file(ctx, unit):
            continue
        if unit in SELF_SKIPPING:
            continue
        consulted.add(unit)
        if ctx.has_line(unit, DEPLOY_UNITS) or unit in UNLISTED_WHY:
            report.ok(f"the health list accounts for the enabled unit: {unit}")
        else:
            report.fail(
                f"the health list omits a long-running unit the image enables: {unit} "
                "(list it if it is a serving signal, else add it to unlisted_why with a reason)"
            )
    for unit in UNLISTED_WHY:
        if unit not in enabled:
            report.fail(
                f"the unlisted reasons name a unit the image enables: {unit} "
                "(stale exemption: the enable block does not name it, so drop the entry)"
            )
    for unit in UNLISTED_WHY:
        if unit not in consulted:
            report.fail(
                f"the unlisted reasons are consulted: {unit} "
                "(never consulted: the loop drops this unit before the list/allow decision, "
                "so the reason is read by nothing)"
            )
    report.check(
        "a hung PID 1 reboots",
        ctx.has(
            "RuntimeWatchdogSec=1min",
            f"{ROOTFS}/etc/systemd/system.conf.d/10-watchdog.conf",
        ),
    )
    report.check(
        "no panic reboot without a counter",
        not ctx.exists(f"{ROOTFS}/etc/sysctl.d/10-panic.conf"),
    )
