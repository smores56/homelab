"""Access, storage, backup and boot-contract assertions (ported from access.sh)."""

from __future__ import annotations

import re

from .check import CheckError, Context, Report

CF = "units/hosts/server/image/Containerfile"
ROOTFS = "units/hosts/server/state/rootfs"
SYSTEMD = "units/hosts/server/state/systemd"
SCRIPTS = "units/hosts/server/state/scripts"
IGNITION = "units/hosts/server/state/ignition/smortress.bu"
MATERIA = "units/materia/state/components"

LEGACY_RESTIC_PATHS = (
    "units/hosts/server/state/scripts/restic-backup.sh",
    "units/hosts/server/state/scripts/restic-plane-common.sh",
    "units/hosts/server/state/scripts/restic-verify.sh",
    "units/hosts/server/state/scripts/restic-init.sh",
    "units/hosts/server/state/scripts/restic-restore-drill.sh",
    "units/hosts/server/state/scripts/restic-feeds-drill.sh",
    "units/hosts/server/state/scripts/run-lifecycle.sh",
    "units/hosts/server/state/systemd/restic-backup@.service",
    "units/hosts/server/state/systemd/restic-backup-ssd.timer",
    "units/hosts/server/state/systemd/restic-backup-hdd.timer",
    "units/hosts/server/state/systemd/restic-backup-r2.timer",
    "units/hosts/server/state/systemd/restic-verify.service",
    "units/hosts/server/state/systemd/restic-verify.timer",
    "units/hosts/server/state/systemd/restic-init.service",
    "units/hosts/server/state/systemd/run-lifecycle@.service",
)


def _readiness_instance(ctx: Context, key: str) -> str:
    return ctx.storage_layout("readiness_instance", key)


def _hash_found(ctx: Context) -> bool:
    pattern = re.compile(r"\$6\$[./A-Za-z0-9]{8,}\$")
    for relative in (
        "units/hosts/server/state",
        "units/hosts/server/image",
        "units/platform/state",
        "units/secrets/state",
        "units/agents/agent-runtime/image",
        "units/agents/assistant/image",
    ):
        target = ctx.rel(relative)
        if not target.exists():
            continue
        for file in ctx.iter_files(relative):
            try:
                text = file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if pattern.search(text):
                return True
    return False


def _private_material_found(ctx: Context) -> bool:
    patterns = (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(r"AGE-SECRET-KEY-1[A-Z0-9]{10,}"),
        re.compile(r"tskey-[A-Za-z0-9]{20,}"),
    )
    for relative in (
        "units/hosts/server/state",
        "units/hosts/server/image",
        "units/platform/state",
        "units/secrets/state",
        "units/materia/state",
        ".github",
        "docs",
        "units/agents/agent-runtime/image",
        "units/agents/assistant/image",
    ):
        target = ctx.rel(relative)
        if not target.exists():
            continue
        for file in ctx.iter_files(relative):
            try:
                text = file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if any(pattern.search(text) for pattern in patterns):
                return True
    return False


def _lenient_has(ctx: Context, relative: str, needle: str) -> bool:
    """Check optional external paths without failing a fixture tree."""

    if not ctx.exists(relative):
        return True
    return ctx.has(needle, relative)


def _write_findings(
    ctx: Context,
    report: Report,
    paths: list[str],
    name: str | None = None,
) -> None:
    existing = [path for path in paths if ctx.exists(path)]
    if not existing:
        return
    completed = ctx.tooling("storage-layout", "unit_write_findings", *existing)
    if completed.returncode != 0:
        raise CheckError((completed.stdout + completed.stderr).strip())
    for line in completed.stdout.splitlines():
        if line.strip():
            report.fail(name or line.strip())


def _script_write_findings(ctx: Context, report: Report) -> None:
    if not ctx.exists(SCRIPTS):
        return
    completed = ctx.tooling("storage-layout", "script_write_findings", SCRIPTS)
    if completed.returncode != 0:
        raise CheckError((completed.stdout + completed.stderr).strip())
    for line in completed.stdout.splitlines():
        if line.strip():
            report.fail(line.strip())


def _dataset_mount_findings(ctx: Context, report: Report) -> None:
    directories = [
        *ctx.glob_rel("units/hosts/server/state/quadlet"),
        *(
            path.relative_to(ctx.root).as_posix()
            for path in ctx.glob("units/materia/state/components/*")
            if path.is_dir()
        ),
    ]
    for directory in directories:
        completed = ctx.tooling("storage-layout", "dataset_mount_findings", directory)
        if completed.returncode != 0:
            raise CheckError((completed.stdout + completed.stderr).strip())
        for line in completed.stdout.splitlines():
            if line.strip():
                report.fail(line.strip())


def _policy(ctx: Context, report: Report) -> None:
    policy = ctx.render_policy()
    docker = policy.get("transports", {}).get("docker", {})
    report.check(
        "policy rejects by default", policy.get("default", [{}])[0].get("type") == "reject"
    )
    report.check("no docker transport-wide accept", docker.get("") is None)
    report.check("firewalld is enabled in the image", ctx.has("firewalld.service", CF))
    report.check(
        "policy trusts the smortress key by path",
        docker.get("ghcr.io/smores56/homelab", [{}])[0].get("keyPath")
        == "/etc/pki/containers/homelab.pub",
    )
    report.check(
        "policy keeps the old repository for rollback",
        docker.get("ghcr.io/smores56/homelab-platform", [{}])[0].get("keyPath")
        == "/etc/pki/containers/homelab.pub",
    )
    report.check(
        "signature attachments enabled for our repo",
        ctx.has(
            "use-sigstore-attachments: true",
            "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml",
        ),
    )
    cosign_pub = "units/platform/state/containers/cosign.pub"
    if ctx.is_file(cosign_pub):
        report.check("operator public key is PEM", ctx.has("BEGIN PUBLIC KEY", cosign_pub))
    else:
        print(
            "warn units/platform/state/containers/cosign.pub is not provisioned yet "
            '(units/hosts/server/runbook.md, "Sign and publish the image")'
        )


def _quadlets(ctx: Context, report: Report, mount_to_instance: dict[str, str]) -> None:
    quadlets = [
        *ctx.glob("units/hosts/server/state/quadlet/*.container"),
        *ctx.glob(f"{MATERIA}/*/*.container"),
    ]
    report.check("at least one Quadlet pattern exists", bool(quadlets))
    for quadlet_path in quadlets:
        relative = quadlet_path.relative_to(ctx.root).as_posix()
        for line in ctx.lines(relative):
            if line.startswith("Image="):
                ref = line.removeprefix("Image=")
                report.check(
                    f"{relative} image is a table reference",
                    ctx.tooling("quadlet-images", "app-image-matches", ref).returncode == 0,
                    ref,
                )
        for line in ctx.lines(relative):
            if not line.startswith("PublishPort="):
                continue
            port = line.removeprefix("PublishPort=")
            if re.fullmatch(r"(127\.0\.0\.1|\[::1\]):[0-9]+:[0-9]+(/tcp|/udp)?", port):
                report.ok(f"{relative} publishes on loopback: {port}")
            elif (
                "0.0.0.0" in port
                or "[::]" in port
                or port.startswith("::")
                or re.match(r"^[0-9]+:[0-9]+", port) is not None
            ):
                report.fail(f"{relative} publishes a wildcard or unspecified address: {port}")
            elif re.match(
                r"^100\.(6[4-9]|[7-9][0-9]|1[0-2][0-7])\.[0-9]{1,3}\.[0-9]{1,3}:[0-9]+:[0-9]+",
                port,
            ) or re.match(r"^\[fd7a:115c:a1e0:[0-9a-f:]*\]:[0-9]+:[0-9]+", port):
                report.ok(f"{relative} publishes on a Tailscale address: {port}")
            else:
                report.fail(
                    f"{relative} publishes outside loopback and the Tailscale ranges: {port}"
                )
        if any(line.startswith("Volume=/run/homelab/secrets") for line in ctx.lines(relative)):
            report.check(
                f"{relative} requires the decrypt unit",
                ctx.has_line_re(relative, r"^Requires=.*sops-decrypt\.service"),
            )
            report.check(
                f"{relative} starts after the decrypt unit",
                ctx.has_line_re(relative, r"^After=.*sops-decrypt\.service"),
            )
        if any(line.startswith("Secret=") for line in ctx.lines(relative)):
            report.check(
                f"{relative} mounts only Materia vault secrets",
                all(
                    re.match(r"^Secret=materia-[A-Za-z0-9-]+(,|$)", line)
                    for line in ctx.lines(relative)
                    if line.startswith("Secret=")
                ),
            )
            report.check(
                f"{relative} no longer requires quadlet-secrets",
                ctx.lacks("quadlet-secrets.service", relative),
            )
        volumes = sorted(
            {
                line.removeprefix("Volume=").split(":", 1)[0]
                for line in ctx.lines(relative)
                if line.startswith("Volume=")
            }
        )
        for volume in volumes:
            instance = mount_to_instance.get(volume)
            if not instance:
                continue
            report.check(
                f"{relative} requires zfs-ready@{instance}",
                ctx.has_line_re(relative, rf"^Requires=.*zfs-ready@{re.escape(instance)}\.service"),
            )
        for volume in volumes:
            if volume == "/var/lib/cache" or volume.startswith("/var/lib/cache/"):
                report.check(
                    f"{relative} requires zfs-ready@cache",
                    ctx.has_line_re(relative, r"^Requires=.*zfs-ready@cache\.service"),
                )


def _backup(ctx: Context, report: Report) -> None:
    backup_services = [
        path.relative_to(ctx.root).as_posix()
        for path in ctx.glob(f"{MATERIA}/*/*-backup-*.service")
        if path.is_file()
    ]
    backup_profiles = [
        path.relative_to(ctx.root).as_posix()
        for path in ctx.glob(f"{MATERIA}/*/profiles.toml")
        if path.is_file()
    ]
    report.check("Materia generates backup services", bool(backup_services))
    report.check("Materia generates backup profiles", bool(backup_profiles))
    for profile_file in backup_profiles:
        report.check(
            f"{profile_file} initializes only a missing repository",
            ctx.has("initialize = true", profile_file),
        )
        report.check(
            f"{profile_file} reads the boot password file",
            ctx.has('password-file = "/run/homelab/secrets/restic-password.yaml"', profile_file),
        )
        report.check(f"{profile_file} prunes after backup", ctx.has("prune = true", profile_file))
        report.check(
            f"{profile_file} checks after backup", ctx.has("check-after = true", profile_file)
        )
        report.check(
            f"{profile_file} uses a rotating data subset check",
            ctx.has('read-data-subset = "1/30"', profile_file),
        )
        report.check(
            f"{profile_file} never copies between repositories", ctx.lacks(".copy]", profile_file)
        )
    for service_unit in backup_services:
        report.check(
            f"{service_unit} creates the restic cache",
            ctx.has("CacheDirectory=restic", service_unit),
        )
        report.check(f"{service_unit} mounts no host root", ctx.lacks("--privileged", service_unit))
        report.check(
            f"{service_unit} cannot gain privileges",
            ctx.has("--security-opt no-new-privileges", service_unit),
        )
        report.check(f"{service_unit} drops capabilities", ctx.has("--cap-drop=all", service_unit))
        report.check(
            f"{service_unit} requires the decrypt unit",
            ctx.has_line_re(service_unit, r"^Requires=.*sops-decrypt\.service"),
        )
        report.check(
            f"{service_unit} snapshots before the backup",
            ctx.has("ExecStartPre=/usr/sbin/zfs snapshot", service_unit),
        )
        report.check(
            f"{service_unit} destroys the snapshot after",
            ctx.has("ExecStopPost=-/usr/sbin/zfs destroy", service_unit),
        )
        report.check(
            f"{service_unit} pages a failed backup",
            ctx.has("OnFailure=deploy-page@%n.service", service_unit),
        )
    _write_findings(ctx, report, backup_services)


def _ignition(ctx: Context, report: Report) -> None:
    report.check(
        "ignition sets both image references",
        ctx.count_lines("@DERIVED_IMAGE@", IGNITION) >= 2,
    )
    report.check(
        "ignition uses the unverified first stage",
        ctx.has("ostree-unverified-registry:@DERIVED_IMAGE@", IGNITION),
    )
    report.check(
        "ignition uses the signed second stage",
        ctx.has("ostree-image-signed:docker://@DERIVED_IMAGE@", IGNITION),
    )
    report.check("root unlock is Tang+TPM2 threshold 2", ctx.has("threshold: 2", IGNITION))
    report.check("root clevis enables tpm2", ctx.has("tpm2: true", IGNITION))
    report.check("root clevis configures Tang", ctx.has("url: '@TANG_URL@'", IGNITION))
    report.check(
        "root clevis pins the Tang thumbprint", ctx.has("thumbprint: '@TANG_THUMBPRINT@'", IGNITION)
    )
    report.check("ignition carries no LUKS key file", ctx.lacks("key_file:", IGNITION))
    report.check(
        "ignition carries no root recovery passphrase",
        ctx.lacks("ROOT_RECOVERY_PASSPHRASE", IGNITION),
    )
    report.check(
        "ignition carries no data recovery passphrase",
        ctx.lacks("DATA_RECOVERY_PASSPHRASE", IGNITION),
    )
    report.check("ignition labels the root LUKS volume", ctx.has("label: luks-root", IGNITION))
    report.check(
        "ignition does not format the data partition",
        ctx.lacks("device: /dev/disk/by-partlabel/luks-data", IGNITION),
    )
    report.check(
        "ignition still creates the data partition", ctx.has("- label: luks-data", IGNITION)
    )
    report.check("ignition has no mutable git checkout", ctx.lacks("git clone", IGNITION))
    report.check(
        "ignition installs the verification policy",
        ctx.has("/etc/containers/policy.json", IGNITION),
    )
    report.check(
        "ignition creates the autorebase marker directory",
        ctx.has("/etc/ucore-autorebase", IGNITION),
    )
    report.check(
        "stage 1 runs only before the marker",
        ctx.has("ConditionPathExists=!/etc/ucore-autorebase/unverified", IGNITION),
    )
    report.check(
        "stage 2 runs only after stage 1",
        ctx.has("ConditionPathExists=/etc/ucore-autorebase/unverified", IGNITION),
    )
    report.check("ignition has no git pull", ctx.lacks("git pull", IGNITION))


def _secrets(ctx: Context, report: Report) -> None:
    manifest = f"{ROOTFS}/usr/share/homelab/secrets.manifest"
    vault = "units/materia/state/secrets/vault.yml"
    server_services = "units/boot-helper/src/homelab/boot_helper/server_services.py"
    report.check("the central vault is committed ciphertext", ctx.nonempty(vault))
    report.check(
        "the central vault is SOPS-encrypted",
        ctx.has_re(vault, r"^sops:", flags=re.MULTILINE),
    )
    report.check("the central vault is ciphertext", ctx.has("ENC[", vault))
    report.check("the central vault has no plaintext canary", ctx.lacks("sops-decrypt-ok", vault))
    report.check(
        "the boot bundle renderer exists",
        ctx.nonempty("units/tooling/src/homelab/tooling/boot_secrets.py"),
    )
    for line in ctx.lines(manifest):
        if re.match(r"^[ \t]*(#|$)", line):
            continue
        tokens = line.split()
        if len(tokens) >= 7:
            name, bundle = tokens[0], tokens[1]
            report.check(f"{name} names the boot bundle", bundle == "boot-secrets")
    report.check(
        "the boot decrypt reads the host-staged encrypted bundle",
        ctx.has('BOOT_BUNDLE_PATH = "/var/lib/homelab/boot-secrets"', server_services)
        and ctx.has('"SMORTRESS_BOOT_SECRETS",', server_services)
        and ctx.has('_env("SMORTRESS_SECRETS_SRC", BOOT_BUNDLE_PATH)', server_services),
    )
    report.check(
        "the boot decrypt uses the staged machine age identity",
        ctx.has(
            'age_key = _env("SMORTRESS_AGE_KEY", "/var/lib/homelab/age/keys.txt")',
            server_services,
        ),
    )
    report.check(
        "the boot decrypt invokes age on the staged ciphertext",
        ctx.has('[age_bin, "--decrypt", "--identity", age_key, src]', server_services),
    )
    report.check(
        "the boot decrypt reads the bootc-owned manifest",
        ctx.has('BOOT_MANIFEST_PATH = "/usr/share/homelab/secrets.manifest"', server_services)
        and ctx.has('_env("HOMELAB_SECRETS_MANIFEST", BOOT_MANIFEST_PATH)', server_services),
    )
    report.check(
        "the decrypt unit runs only the bundle decrypt",
        ctx.has("ExecStart=/usr/libexec/sops-decrypt", f"{SYSTEMD}/sops-decrypt.service")
        and ctx.lacks("secrets-seed", f"{SYSTEMD}/sops-decrypt.service"),
    )
    report.check(
        "the image bakes neither the central vault nor the runtime secrets index",
        ctx.lacks("units/materia/state/secrets/vault.yml", CF)
        and ctx.lacks("/etc/homelab/secrets/vault.yml", CF)
        and ctx.lacks("secrets.index.json", CF)
        and ctx.lacks("/usr/libexec/secrets-index", CF)
        and ctx.lacks("/usr/libexec/secrets-seed", CF),
    )
    report.check("the manifest ships at the bootc-owned path", ctx.nonempty(manifest))
    report.check(
        "no manifest ships under /etc", not ctx.exists(f"{ROOTFS}/etc/homelab/secrets.manifest")
    )
    report.check(
        "the build makes the manifest world-readable",
        ctx.has(
            "chmod 0644 /etc/pki/containers/homelab.pub /usr/share/homelab/secrets.manifest",
            CF,
        ),
    )
    report.check(
        "the GitHub token is retired from the boot manifest",
        ctx.lacks("agent-github-token.yaml", manifest),
    )
    report.check(
        "the GitHub token is declared by the host-jobs component",
        ctx.has('Secrets = ["host-jobs-github-token"]', f"{MATERIA}/host-jobs/MANIFEST.toml"),
    )
    completed = ctx.tooling("materia-vault", "check")
    report.check(
        "the Materia vault declarations and consumers are isolated",
        completed.returncode == 0,
        (completed.stdout + completed.stderr).strip(),
    )


def run(ctx: Context, report: Report) -> None:
    sudo_keys = f"{ROOTFS}/etc/ssh/sudo_authorized_keys"
    report.check("the image ships the sudo key file", ctx.exists(sudo_keys))
    sudo_lines = ctx.lines(sudo_keys)
    report.check(
        "every sudo key line is an sk-ssh-ed25519 line",
        all(
            re.match(r"^sk-ssh-ed25519@openssh\.com [A-Za-z0-9+/]+[=]{0,2}(\s.*)?$", line)
            for line in sudo_lines
        ),
    )
    report.check(
        "no sudo key line carries the no-touch-required option",
        all("no-touch-required" not in line for line in ctx.lines(sudo_keys)),
    )
    report.check(
        "the build refuses a missing sudo key file",
        ctx.has("test -e /etc/ssh/sudo_authorized_keys", CF),
    )
    report.check(
        "the sudo key file is installed 0600",
        ctx.has("chmod 0600 /etc/ssh/sudo_authorized_keys", CF),
    )

    cils = sorted(path.name for path in ctx.glob(f"{ROOTFS}/usr/share/selinux/**/*.cil"))
    report.check("the one local policy module is the model map", cils == ["homelab.cil"])
    home_read = f"{ROOTFS}/usr/share/selinux/homelab/homelab.cil"
    report.check(
        "the local policy lets sshd-session read home_root_t for agent forwarding",
        all(
            ctx.has(rule, home_read)
            for rule in (
                "(allow sshd_session_t home_root_t (dir (getattr search open read lock ioctl)))",
                "(allow sshd_session_t home_root_t (lnk_file (getattr read)))",
            )
        ),
    )
    report.check(
        "no policy loader unit ships", not ctx.exists(f"{SYSTEMD}/selinux-sudo-rssh.service")
    )
    report.check(
        "no policy loader script ships",
        not ctx.exists("units/hosts/server/state/scripts/selinux-sudo-rssh-load.sh"),
    )
    report.check("the image wires no policy loader", ctx.lacks("selinux-sudo-rssh", CF))
    report.check(
        "the module unit converges rather than installs",
        ctx.has(
            "ExecStart=/usr/libexec/selinux-policy-converge module",
            f"{SYSTEMD}/selinux-nvidia-map.service",
        ),
    )
    report.check(
        "no SELinux port-label unit ships",
        not ctx.exists(f"{SYSTEMD}/selinux-caddy-proxy.service"),
    )
    report.check(
        "the Syncthing GUI proxy runs unconfined without a port label",
        ctx.has_line(
            "SecurityLabelDisable=true", f"{MATERIA}/syncthing/syncthing-gui-proxy.container"
        )
        and ctx.has_line("Network=host", f"{MATERIA}/syncthing/syncthing-gui-proxy.container"),
    )
    report.check(
        "the image copies the tiny boot-helper runtime for the converge helper",
        ctx.has(
            "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv", CF
        )
        and ctx.has("exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli", CF),
    )
    report.check(
        "the image installs the converge helper shim",
        ctx.has(
            "for command in access-lockdown sops-decrypt selinux-policy-converge user-password data-health; do",
            CF,
        ),
    )
    report.check(
        "the converge helper is present",
        ctx.nonempty("units/boot-helper/src/homelab/boot_helper/server_services.py"),
    )
    report.check(
        "no boot unit writes the policy store unconditionally",
        not any(
            re.search(
                r"^Exec[A-Za-z]*=.*(semodule[ \t]+(-i|-r)([ \t]|$)|semanage[ \t]+port[ \t]+(-a|-m)([ \t]|$))",
                line,
            )
            for file in ctx.iter_files(SYSTEMD)
            for line in file.read_text(encoding="utf-8", errors="replace").splitlines()
        ),
    )
    report.check(
        "the enrollment script is gone",
        not ctx.exists("units/hosts/server/state/scripts/enroll-yubikey-totp.sh"),
    )
    totp_excludes = [
        "units/hosts/server/src/homelab/server/**",
        "units/hosts/server/tests/**",
        "units/hosts/server/image/**",
        "units/hosts/laptop/src/**",
        "units/hosts/laptop/tests/**",
    ]
    report.check(
        "no TOTP artifact is left anywhere",
        not ctx.git_grep_exists(
            ["pam_oath", "users.oath", "HOTP/T30"],
            excludes=totp_excludes,
        ),
    )
    report.check(
        "no sysusers entry creates the retired tenant",
        not ctx.exists(f"{ROOTFS}/etc/sysusers.d/apps.conf"),
    )
    report.check(
        "the storage table names no tenant dataset",
        ctx.lacks("state/apps", "units/boot-helper/src/homelab/boot_helper/storage.py"),
    )
    report.check(
        "the storage table names no tenant owner",
        ctx.lacks("apps:apps", "units/boot-helper/src/homelab/boot_helper/storage.py"),
    )
    report.check(
        "the image enables no tenant readiness instance", ctx.lacks("zfs-ready@state-apps", CF)
    )
    report.check(
        "the deploy wait list names no tenant readiness instance",
        ctx.lacks("zfs-ready@state-apps", f"{ROOTFS}/usr/share/homelab/deploy-units.txt"),
    )
    tracked_excl = ctx.tracked([".", ":(exclude)units/dotfiles/**"])
    report.check(
        "no PIN database or usersfile is tracked",
        not any(re.search(r"sudopin|users\.oath|\.db$", path) for path in tracked_excl),
    )
    report.check(
        "no sha512crypt hash is tracked in the image or ignition tree",
        not _hash_found(ctx),
    )
    _policy(ctx, report)
    report.check(
        "no private key, age identity or tailscale key in the tree",
        not _private_material_found(ctx),
    )
    tracked_ignition = [
        path
        for path in ctx.tracked()
        if path.endswith(".ign") or path.startswith("units/hosts/server/state/ignition/operator/")
    ]
    report.check("no rendered Ignition or operator value is tracked", not tracked_ignition)

    pool = ctx.storage_layout("pool")
    mount_to_instance: dict[str, str] = {}
    for key in ctx.storage_lines("array", "dataset_order"):
        instance = _readiness_instance(ctx, key)
        for alias in ctx.storage_lines("mountpoint_aliases", key):
            mount_to_instance[alias] = instance
    _quadlets(ctx, report, mount_to_instance)
    _dataset_mount_findings(ctx, report)
    _write_findings(
        ctx,
        report,
        [
            *([path for path in ("units/hosts/server/state/quadlet",) if ctx.exists(path)]),
            "units/hosts/server/state/systemd",
            str(ctx.plane_dir),
        ],
    )
    _script_write_findings(ctx, report)

    report.check(
        "readiness unit exists",
        ctx.has("ExecStart=/usr/libexec/zfs-ready %i", f"{SYSTEMD}/zfs-ready@.service"),
    )
    ready_instances: set[str] = {
        _readiness_instance(ctx, key) for key in ctx.storage_lines("array", "dataset_order")
    }
    ready_instances.update(ctx.storage_lines("array", "lifecycle_ready"))
    for unit in ctx.glob_rel("units/hosts/server/state/systemd/*.service"):
        for name in sorted(set(re.findall(r"zfs-ready@([A-Za-z0-9_-]+)", ctx.text(unit)))):
            report.check(
                f"{unit} requires zfs-ready@{name}, a table instance",
                name in ready_instances,
            )
    report.check("image enables the cache readiness probe", ctx.has("zfs-ready@cache.service", CF))
    report.check("image enables the cache quota unit", ctx.has("cache-quota.service", CF))
    report.check("no unit runs from /usr/local", ctx.lacks("/usr/local/libexec", SYSTEMD))
    for path in LEGACY_RESTIC_PATHS:
        report.check(f"the retired restic plane is gone: {path}", not ctx.exists(path))
    for key in ctx.storage_lines("array", "dataset_order"):
        instance = _readiness_instance(ctx, key)
        report.check(
            f"image enables zfs-ready@{instance}", ctx.has(f"zfs-ready@{instance}.service", CF)
        )
    report.check(
        "decrypt unit is ordered after local-fs",
        ctx.has("After=local-fs.target", f"{SYSTEMD}/sops-decrypt.service"),
    )
    report.check("the image scrubs the table's pool", ctx.has(f"zfs-scrub-weekly@{pool}.timer", CF))
    report.check(
        "the data check reads the table's pool",
        ctx.has(
            f"zpool list -H -o health {pool}",
            "units/platform/state/greenboot/check/wanted.d/10-data.sh",
        ),
    )
    report.check(
        "zpool unit follows the data cryptsetup unit",
        ctx.has("After=systemd-cryptsetup@data.service", f"{SYSTEMD}/zpool.service"),
    )
    report.check(
        "zpool unit requires the data formatting oneshot",
        ctx.has("Requires=data-init.service", f"{SYSTEMD}/zpool.service"),
    )
    report.check(
        "the data formatting oneshot runs before the pool",
        ctx.has("Before=zpool.service", f"{SYSTEMD}/data-init.service"),
    )
    report.check(
        "the data formatting oneshot is installed",
        ctx.has("ExecStart=/usr/libexec/init-data-luks", f"{SYSTEMD}/data-init.service"),
    )
    report.check("the image enables the data formatting oneshot", ctx.has("data-init.service", CF))
    report.check(
        "the image installs the data formatting helper",
        ctx.has("exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli", CF)
        and ctx.has(
            "storage-layout init-zpool zfs-ready apply-cache-quota init-data-luks open-hdd fix-crypttab",
            CF,
        ),
    )
    report.check(
        "the data key is generated on the host",
        ctx.has("os.urandom(64)", "units/boot-helper/src/homelab/boot_helper/storage_luks.py"),
    )
    report.check(
        "the data key is root-only",
        ctx.has('"chmod", "0400"', "units/boot-helper/src/homelab/boot_helper/storage_luks.py"),
    )
    report.check(
        "the data partition is formatted by the oneshot",
        ctx.has('"luksFormat"', "units/boot-helper/src/homelab/boot_helper/storage_luks.py"),
    )
    report.check(
        "the data crypttab entry stays out of the initramfs",
        ctx.lacks("x-initrd.attach", "units/boot-helper/src/homelab/boot_helper/storage_luks.py"),
    )
    report.check(
        "the data crypttab entry cannot block boot",
        ctx.has("luks,discard,nofail", "units/boot-helper/src/homelab/boot_helper/storage_luks.py"),
    )
    report.check(
        "HDD unlock cannot block boot",
        ctx.has("ExecStart=-/usr/libexec/open-hdd", f"{SYSTEMD}/cryptsetup-hdd.service"),
    )

    for mount in ("var-lib-restic-ssd.mount", "var-lib-restic-hdd.mount"):
        report.check(f"Restic mount unit {mount} exists", ctx.nonempty(f"{SYSTEMD}/{mount}"))
        report.check(f"image enables {mount}", ctx.has(mount, CF))
    report.check(
        "SSD mount is keyed by the wiped disk label",
        ctx.has("What=/dev/disk/by-label/restic-ssd", f"{SYSTEMD}/var-lib-restic-ssd.mount"),
    )
    report.check(
        "SSD mount cannot block boot", ctx.has("nofail", f"{SYSTEMD}/var-lib-restic-ssd.mount")
    )
    report.check(
        "HDD mount is keyed by its UUID",
        ctx.has(
            "What=/dev/disk/by-uuid/973b7492-bb88-43c7-bac3-772384e45220",
            f"{SYSTEMD}/var-lib-restic-hdd.mount",
        ),
    )
    report.check(
        "HDD mount cannot block boot",
        ctx.has("noexec,nofail", f"{SYSTEMD}/var-lib-restic-hdd.mount"),
    )
    report.check(
        "HDD mount bounds the device wait",
        ctx.has("JobTimeoutSec=45", f"{SYSTEMD}/var-lib-restic-hdd.mount"),
    )
    report.check(
        "HDD mount bounds the mount command",
        ctx.has("TimeoutSec=30", f"{SYSTEMD}/var-lib-restic-hdd.mount"),
    )

    _backup(ctx, report)
    _ignition(ctx, report)
    _secrets(ctx, report)
