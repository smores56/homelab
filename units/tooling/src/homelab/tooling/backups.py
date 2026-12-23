"""Single declarative backup spec and renderer for native Materia resources.

The spec lives in this tooling module because `units/materia/state/` is the
native Materia source root and holds only native files. The component
services, timer templates, `profiles.toml` files and the generated block in
each component `MANIFEST.toml` are checked in under that root; this module
renders them byte-for-byte and reports drift.

Commands:
  homelab-tooling backups render [--repo DIR]
  homelab-tooling backups check [--repo DIR]
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from homelab.tooling._catalog import app_image_ref
from homelab.tooling._checks import resolve_repo

STATE_RELATIVE = Path("units/materia/state")
COMPONENTS_RELATIVE = STATE_RELATIVE / "components"
MANIFEST_BEGIN = "# BEGIN GENERATED BACKUP SERVICES (homelab-tooling backups render)"
MANIFEST_END = "# END GENERATED BACKUP SERVICES"
MANAGED_SERVICE = re.compile(r"^[a-z0-9-]+-backup-(?:ssd|hdd|r2)\.service$")
MANAGED_TIMER = re.compile(r"^[a-z0-9-]+-backup@\.timer$")


@dataclass(frozen=True)
class BackupDatasetRoot:
    """One ZFS lifecycle root a stable backup source path maps into."""

    prefix: str
    zfs_dataset: str
    live_mount: str
    readiness_unit: str


@dataclass(frozen=True)
class BackupTarget:
    """One independent resticprofile destination and its container wiring."""

    name: str
    repository: str
    network: str
    local_mount: str | None = None
    env_file: str | None = None
    resolv_conf: bool = False


@dataclass(frozen=True)
class BackupTimer:
    """The one daily timer template every backup component shares."""

    description: str
    on_calendar: str
    persistent: bool
    randomized_delay_sec: int
    unit: str
    wanted_by: str


@dataclass(frozen=True)
class BackupService:
    """One resticprofile service backed up per target."""

    name: str
    sources: tuple[str, ...]
    hook: str | None = None
    extra_requires: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()


@dataclass(frozen=True)
class BackupComponent:
    """A Materia component with its backup services and timer template."""

    name: str
    services: tuple[BackupService, ...]


@dataclass(frozen=True)
class BackupPolicy:
    """Shared resticprofile, container and retention policy."""

    host: str
    password_file: str
    cache_dir: str
    image: str
    materia_root: str
    keep_daily: int
    keep_weekly: int
    keep_monthly: int
    read_data_subset: str
    timeout_start_sec: int
    timeout_stop_sec: int
    excludes: tuple[str, ...]


@dataclass(frozen=True)
class BackupSpec:
    """The complete declarative backup table."""

    policy: BackupPolicy
    dataset_roots: tuple[BackupDatasetRoot, ...]
    targets: tuple[BackupTarget, ...]
    timer: BackupTimer
    components: tuple[BackupComponent, ...]
    restore_order: tuple[str, ...]


_RESTICPROFILE_IMAGE = app_image_ref("resticprofile")
if _RESTICPROFILE_IMAGE is None:  # pragma: no cover - catalog invariant
    raise RuntimeError("resticprofile is missing from the image catalog")

BACKUP_SPEC = BackupSpec(
    policy=BackupPolicy(
        host="smortress",
        password_file="/run/homelab/secrets/restic-password.yaml",
        cache_dir="/var/cache/restic",
        image=_RESTICPROFILE_IMAGE,
        materia_root="/var/lib/materia/components",
        keep_daily=14,
        keep_weekly=8,
        keep_monthly=12,
        read_data_subset="1/30",
        timeout_start_sec=50400,
        timeout_stop_sec=120,
        excludes=(
            "/cache/**",
            "/var/lib/cache/**",
            "/var/home/smores/**",
            "/state/agent/*/.cache/**",
            "/state/agent/*/.local/share/mise/**",
            "/state/agent/*/.local/state/mise/**",
            "/state/agent/*/browser-profile/**",
            "/state/agent/*/downloads/**",
            "/state/zot/blobs/**",
        ),
    ),
    dataset_roots=(
        BackupDatasetRoot(
            prefix="/raw",
            zfs_dataset="tank/raw",
            live_mount="/var/srv",
            readiness_unit="zfs-ready@raw-{group}.service",
        ),
        BackupDatasetRoot(
            prefix="/state",
            zfs_dataset="tank/state",
            live_mount="/var/lib/state",
            readiness_unit="zfs-ready@state.service",
        ),
    ),
    targets=(
        BackupTarget(
            name="ssd",
            repository="/var/lib/restic/ssd/restic",
            network="none",
            local_mount="/var/lib/restic/ssd",
        ),
        BackupTarget(
            name="hdd",
            repository="/var/lib/restic/hdd/restic",
            network="none",
            local_mount="/var/lib/restic/hdd",
        ),
        BackupTarget(
            name="r2",
            repository=(
                "s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/"
                "homelab-restic/smortress"
            ),
            network="host",
            env_file="/run/homelab/secrets/r2-credentials.yaml",
            resolv_conf=True,
        ),
    ),
    timer=BackupTimer(
        description="Daily backup timer for %i.service",
        on_calendar="daily",
        persistent=True,
        randomized_delay_sec=900,
        unit="%i.service",
        wanted_by="timers.target",
    ),
    components=(
        BackupComponent(
            name="backups",
            services=(
                BackupService(
                    name="files",
                    sources=("/raw/files", "/state/syncthing"),
                ),
                BackupService(
                    name="photos",
                    sources=("/raw/photos", "/state/immich"),
                    hook="/var/lib/materia/scripts/immich-dump.sh",
                    extra_requires=("immich-postgres.service",),
                ),
                BackupService(name="books", sources=("/raw/books", "/state/opdshelf")),
                BackupService(name="beszel", sources=("/state/beszel",)),
                BackupService(name="music", sources=("/raw/music", "/state/navidrome")),
                BackupService(name="wallpapers", sources=("/raw/wallpapers",)),
                BackupService(name="github", sources=("/raw/github",)),
                BackupService(
                    name="feeds",
                    sources=(
                        "/raw/email",
                        "/raw/calendar",
                        "/raw/finance",
                        "/raw/history",
                        "/raw/sdlc",
                        "/state/collectors",
                    ),
                ),
                BackupService(
                    name="agent-local",
                    sources=("/state/agent/local",),
                    exclude=(
                        "/state/agent/local/.local/share/mise",
                        "/state/agent/local/.cache",
                        "/state/agent/local/.local/state/mise",
                    ),
                ),
                BackupService(
                    name="agent-coding",
                    sources=("/state/agent/coding",),
                    exclude=(
                        "/state/agent/coding/.local/share/mise",
                        "/state/agent/coding/.cache",
                        "/state/agent/coding/.local/state/mise",
                    ),
                ),
                BackupService(name="zot", sources=("/state/zot",)),
            ),
        ),
    ),
    restore_order=(
        "files",
        "photos",
        "books",
        "beszel",
        "music",
        "wallpapers",
        "github",
        "feeds",
        "agent-local",
        "agent-coding",
        "zot",
    ),
)


@dataclass(frozen=True)
class BackupPlan:
    """Rendered files plus managed backup artifacts that should disappear."""

    files: dict[str, str]
    stale: tuple[str, ...]


class BackupSpecError(Exception):
    """The spec or the native tree cannot satisfy the backup render."""


def service_library(spec: BackupSpec = BACKUP_SPEC) -> dict[str, BackupService]:
    """All backup services keyed by stable service name, in spec order."""

    library: dict[str, BackupService] = {}
    for component in spec.components:
        for service in component.services:
            if service.name in library:
                raise BackupSpecError(f"duplicate backup service name: {service.name}")
            library[service.name] = service
    return library


def render_profiles(component: BackupComponent, spec: BackupSpec = BACKUP_SPEC) -> str:
    """Render one component's native resticprofile v2 configuration."""

    blocks = ['version = "2"']
    for target in spec.targets:
        lines = [
            f"[mixins.{target.name}]",
            f'repository = "{target.repository}"',
            f'password-file = "{spec.policy.password_file}"',
            f'cache-dir = "{spec.policy.cache_dir}"',
            "initialize = true",
        ]
        if target.env_file is not None:
            lines.append(f'env-file = "{target.env_file}"')
        lines += [
            "",
            f"[mixins.{target.name}.default-vars]",
            f'HOST = "{spec.policy.host}"',
            "",
            f"[mixins.{target.name}.backup]",
            "one-file-system = true",
            'host = "$HOST"',
            'tag = ["unit:$UNIT", "verified", "host:$HOST"]',
            "check-after = true",
            "exclude = [",
            *[f'  "{pattern}",' for pattern in spec.policy.excludes],
            "]",
            "",
            f"[mixins.{target.name}.retention]",
            "after-backup = true",
            "prune = true",
            "path = []",
            f"keep-daily = {spec.policy.keep_daily}",
            f"keep-weekly = {spec.policy.keep_weekly}",
            f"keep-monthly = {spec.policy.keep_monthly}",
            'host = "$HOST"',
            'tag = "unit:$UNIT,verified"',
            "",
            f"[mixins.{target.name}.check]",
            f'read-data-subset = "{spec.policy.read_data_subset}"',
        ]
        blocks.append("\n".join(lines))
    for service in component.services:
        sources = ", ".join(f'"{source}"' for source in service.sources)
        for target in spec.targets:
            profile = f"{service.name}-{target.name}"
            lines = [
                f"[profiles.{profile}]",
                f'use = [{{ name = "{target.name}", UNIT = "{service.name}" }}]',
                "",
                f"[profiles.{profile}.backup]",
                f"source = [{sources}]",
            ]
            if service.exclude:
                excluded = ", ".join(f'"{path}"' for path in service.exclude)
                lines.append(f"exclude = [{excluded}]")
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def render_timer(spec: BackupSpec = BACKUP_SPEC) -> str:
    """Render the shared native timer template."""

    persistent = "true" if spec.timer.persistent else "false"
    return (
        "[Unit]\n"
        f"Description={spec.timer.description}\n"
        "\n"
        "[Timer]\n"
        f"OnCalendar={spec.timer.on_calendar}\n"
        f"Persistent={persistent}\n"
        f"RandomizedDelaySec={spec.timer.randomized_delay_sec}\n"
        f"Unit={spec.timer.unit}\n"
        "\n"
        "[Install]\n"
        f"WantedBy={spec.timer.wanted_by}\n"
    )


def _root_for(source: str, spec: BackupSpec) -> tuple[BackupDatasetRoot, str]:
    for root in spec.dataset_roots:
        prefix = root.prefix + "/"
        if source.startswith(prefix):
            relative = source[len(prefix) :]
            if not relative:
                break
            return root, relative
    raise BackupSpecError(f"backup source {source!r} is outside the declared dataset roots")


def _ordered_roots(service: BackupService, spec: BackupSpec) -> list[BackupDatasetRoot]:
    roots: list[BackupDatasetRoot] = []
    for source in service.sources:
        root, _relative = _root_for(source, spec)
        if root not in roots:
            roots.append(root)
    return roots


def _readiness_units(service: BackupService, spec: BackupSpec) -> list[str]:
    units: list[str] = []
    for source in service.sources:
        root, relative = _root_for(source, spec)
        unit = root.readiness_unit.format(group=relative.split("/", 1)[0])
        if unit not in units:
            units.append(unit)
    return units


def _mount_unit(target: BackupTarget) -> str:
    assert target.local_mount is not None
    return target.local_mount.strip("/").replace("/", "-") + ".mount"


def render_service(
    component: BackupComponent,
    service: BackupService,
    target: BackupTarget,
    spec: BackupSpec = BACKUP_SPEC,
) -> str:
    """Render one concrete native backup service for one target."""

    profile = f"{service.name}-{target.name}"
    snapshot = f"resticprofile-{profile}"
    roots = _ordered_roots(service, spec)
    requires = _readiness_units(service, spec)
    requires.append("backup-secrets-render.service")
    if target.local_mount is not None:
        requires.append(_mount_unit(target))
    requires.extend(service.extra_requires)
    requires_line = " ".join(requires)

    lines = [
        "[Unit]",
        f"Description=Back up the {service.name} service to the {target.name} repository",
        f"Requires={requires_line}",
        f"After=network-online.target {requires_line}",
    ]
    if target.network == "host":
        lines.append("Wants=network-online.target")
    lines += [
        f"ConditionPathExists={spec.policy.materia_root}/{component.name}/profiles.toml",
        "OnFailure=deploy-page@%n.service",
        "",
        "[Service]",
        "Type=oneshot",
        "User=root",
        "PrivateTmp=yes",
        "CacheDirectory=restic",
        "UMask=0077",
    ]
    if service.hook is not None:
        lines.append(f"ExecStartPre=/usr/bin/env {service.hook}")
    for root in roots:
        lines.append(f"ExecStartPre=-/usr/sbin/zfs destroy {root.zfs_dataset}@{snapshot}")
    for root in roots:
        lines.append(f"ExecStartPre=/usr/sbin/zfs snapshot {root.zfs_dataset}@{snapshot}")

    lines.append("ExecStart=/usr/bin/env podman run --rm --pull=always \\")
    lines.append(f"  --name {snapshot} \\")
    lines.append(f"  --network {target.network} \\")
    lines += [
        "  --read-only \\",
        "  --cap-drop=all \\",
        "  --cap-add=DAC_OVERRIDE \\",
        "  --security-opt label=disable \\",
        "  --security-opt no-new-privileges \\",
        "  --tmpfs /tmp:rw,size=1g \\",
        f"  --volume {spec.policy.password_file}:{spec.policy.password_file}:ro \\",
        f"  --volume {spec.policy.materia_root}/{component.name}/profiles.toml:"
        "/etc/resticprofile/profiles.toml:ro \\",
    ]
    if target.env_file is not None:
        lines.append(f"  --volume {target.env_file}:{target.env_file}:ro \\")
    if target.local_mount is not None:
        lines.append(f"  --volume {target.local_mount}:{target.local_mount}:rw \\")
    lines.append(f"  --volume {spec.policy.cache_dir}:{spec.policy.cache_dir}:rw \\")
    if target.resolv_conf:
        lines.append("  --volume /run/systemd/resolve/resolv.conf:/etc/resolv.conf:ro \\")
    for source in service.sources:
        root, relative = _root_for(source, spec)
        lines.append(
            f"  --volume {root.live_mount}/.zfs/snapshot/{snapshot}/{relative}:{source}:ro \\"
        )
    lines.append(f"  {spec.policy.image} \\")
    lines.append(
        f"  --lock-wait 4h --config /etc/resticprofile/profiles.toml --name {profile} backup"
    )
    for root in roots:
        lines.append(f"ExecStopPost=-/usr/sbin/zfs destroy {root.zfs_dataset}@{snapshot}")
    lines += [
        f"TimeoutStartSec={spec.policy.timeout_start_sec}",
        "KillSignal=SIGTERM",
        f"TimeoutStopSec={spec.policy.timeout_stop_sec}",
    ]
    return "\n".join(lines) + "\n"


def render_manifest_entries(component: BackupComponent, spec: BackupSpec = BACKUP_SPEC) -> str:
    """Render the generated backup Services block for one component manifest."""

    blocks: list[str] = []
    for service in component.services:
        for target in spec.targets:
            service_name = f"{service.name}-backup-{target.name}.service"
            timer_name = f"{component.name}-backup@{service.name}-backup-{target.name}.timer"
            blocks.append(
                "\n".join(
                    [
                        "[[Services]]",
                        f'Service = "{service_name}"',
                        'Type = "unit"',
                        'State = "lazy"',
                        "Disabled = true",
                        "Oneshot = true",
                        f'RestartedBy = ["{service_name}", "profiles.toml"]',
                    ]
                )
            )
            blocks.append(
                "\n".join(
                    [
                        "[[Services]]",
                        f'Service = "{timer_name}"',
                        'Type = "unit"',
                        f'RestartedBy = ["{component.name}-backup@.timer"]',
                    ]
                )
            )
    if not blocks:
        raise BackupSpecError(f"{component.name} declares no backup services")
    return "\n\n".join(blocks)


def apply_manifest_entries(manifest_text: str, entries: str) -> str:
    """Replace the marker-delimited generated block in one component manifest."""

    has_begin = MANIFEST_BEGIN in manifest_text
    has_end = MANIFEST_END in manifest_text
    if has_begin != has_end:
        raise BackupSpecError("manifest has only one generated backup block marker")
    if has_begin:
        begin = manifest_text.index(MANIFEST_BEGIN)
        end = manifest_text.index(MANIFEST_END)
        if end < begin:
            raise BackupSpecError("manifest generated backup block markers are reversed")
        before = manifest_text[:begin]
        after = manifest_text[end + len(MANIFEST_END) :]
    else:
        before = manifest_text
        after = ""
    base = before.rstrip("\n")
    block = f"{MANIFEST_BEGIN}\n{entries}\n{MANIFEST_END}"
    rendered = (f"{base}\n\n" if base else "") + block
    trailing = after.strip("\n")
    if trailing:
        rendered += f"\n\n{trailing}"
    return rendered + "\n"


def _strip_generated_block(manifest_text: str) -> str:
    """Remove one generated backup block from a component manifest no longer backed up."""
    if MANIFEST_BEGIN not in manifest_text:
        if MANIFEST_END in manifest_text:
            raise BackupSpecError("manifest has only one generated backup block marker")
        return manifest_text
    if MANIFEST_END not in manifest_text:
        raise BackupSpecError("manifest has only one generated backup block marker")
    begin = manifest_text.index(MANIFEST_BEGIN)
    end = manifest_text.index(MANIFEST_END)
    if end < begin:
        raise BackupSpecError("manifest generated backup block markers are reversed")
    before = manifest_text[:begin].rstrip("\n")
    after = manifest_text[end + len(MANIFEST_END) :].strip("\n")
    rendered = before
    if after:
        rendered = f"{rendered}\n\n{after}" if rendered else after
    return f"{rendered}\n" if rendered else ""


def _stale_manifest_plan(repo: Path, spec: BackupSpec) -> dict[str, str]:
    expected_components = {component.name for component in spec.components}
    files: dict[str, str] = {}
    components_dir = repo / COMPONENTS_RELATIVE
    if not components_dir.is_dir():
        return files
    for component_dir in sorted(components_dir.iterdir(), key=lambda path: path.name):
        if not component_dir.is_dir() or component_dir.name in expected_components:
            continue
        manifest_path = component_dir / "MANIFEST.toml"
        if not manifest_path.is_file():
            continue
        current = manifest_path.read_text(encoding="utf-8")
        if MANIFEST_BEGIN in current:
            relative = manifest_path.relative_to(repo).as_posix()
            files[relative] = _strip_generated_block(current)
    return files


def _component_plan(repo: Path, component: BackupComponent, spec: BackupSpec) -> dict[str, str]:
    component_rel = COMPONENTS_RELATIVE / component.name
    manifest_rel = (component_rel / "MANIFEST.toml").as_posix()
    manifest_path = repo / manifest_rel
    if not manifest_path.is_file():
        raise BackupSpecError(f"{manifest_path}: component manifest is missing")
    entries = render_manifest_entries(component, spec)
    manifest_text = apply_manifest_entries(manifest_path.read_text(encoding="utf-8"), entries)
    files: dict[str, str] = {
        manifest_rel: manifest_text,
        (component_rel / "profiles.toml").as_posix(): render_profiles(component, spec),
        (component_rel / f"{component.name}-backup@.timer").as_posix(): render_timer(spec),
    }
    for service in component.services:
        for target in spec.targets:
            service_name = f"{service.name}-backup-{target.name}.service"
            files[(component_rel / service_name).as_posix()] = render_service(
                component, service, target, spec
            )
    return files


def _managed_stale_files(repo: Path, expected: Iterable[str], spec: BackupSpec) -> tuple[str, ...]:
    expected_set = set(expected)
    stale: list[str] = []
    components_dir = repo / COMPONENTS_RELATIVE
    if not components_dir.is_dir():
        return ()
    for component_dir in sorted(components_dir.iterdir(), key=lambda path: path.name):
        if not component_dir.is_dir():
            continue
        for path in sorted(component_dir.iterdir(), key=lambda item: item.name):
            if not path.is_file():
                continue
            relative = path.relative_to(repo).as_posix()
            managed = (
                path.name == "profiles.toml"
                or MANAGED_SERVICE.match(path.name)
                or MANAGED_TIMER.match(path.name)
            )
            if not managed or relative in expected_set:
                continue
            stale.append(relative)
    return tuple(stale)


def plan(repo: Path, spec: BackupSpec = BACKUP_SPEC) -> BackupPlan:
    """Compute every rendered backup file and stale managed artifact."""

    files: dict[str, str] = {}
    for component in spec.components:
        files.update(_component_plan(repo, component, spec))
    files.update(_stale_manifest_plan(repo, spec))
    stale = _managed_stale_files(repo, files, spec)
    return BackupPlan(files=files, stale=stale)


def render(repo: Path, spec: BackupSpec = BACKUP_SPEC) -> tuple[list[str], list[str]]:
    """Write every rendered file and remove stale managed files."""

    backup_plan = plan(repo, spec)
    written: list[str] = []
    for relative, content in sorted(backup_plan.files.items()):
        path = repo / relative
        if path.is_file() and path.read_text(encoding="utf-8") == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(relative)
    removed: list[str] = []
    for relative in backup_plan.stale:
        path = repo / relative
        if path.exists():
            path.unlink()
            removed.append(relative)
    return written, removed


def check(
    repo: Path,
    spec: BackupSpec = BACKUP_SPEC,
    out: TextIO | None = None,
    errors: TextIO | None = None,
) -> int:
    """Fail when any checked-in backup artifact drifts from the spec."""

    out = sys.stdout if out is None else out
    errors = sys.stderr if errors is None else errors
    try:
        backup_plan = plan(repo, spec)
    except BackupSpecError as exc:
        print(f"backups: {exc}", file=errors)
        return 1
    problems = 0
    for relative, content in sorted(backup_plan.files.items()):
        path = repo / relative
        if not path.is_file():
            print(f"FAIL {relative}: missing generated backup file", file=errors)
            problems += 1
            continue
        current = path.read_text(encoding="utf-8")
        if current == content:
            continue
        problems += 1
        print(
            f"FAIL {relative}: differs from homelab-tooling backups render",
            file=errors,
        )
        diff = difflib.unified_diff(
            current.splitlines(),
            content.splitlines(),
            fromfile=relative,
            tofile="rendered",
            lineterm="",
        )
        for line in list(diff)[2:10]:
            print("     " + line, file=out)
    for relative in backup_plan.stale:
        print(f"FAIL {relative}: stale generated backup file", file=errors)
        problems += 1
    if problems:
        print(
            "run: uv run --locked --all-packages homelab-tooling backups render",
            file=errors,
        )
        return 1
    print(
        f"ok   {len(backup_plan.files)} generated backup file(s) match "
        "units/tooling/src/homelab/tooling/backups.py",
        file=out,
    )
    return 0


def _command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="homelab-tooling backups",
        description="Render or check native Materia backup files from one spec.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("render", "check"):
        command = sub.add_parser(name)
        command.add_argument("--repo", default=None)
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve() if args.repo is not None else resolve_repo()
    if args.subcommand == "render":
        try:
            written, removed = render(repo)
        except BackupSpecError as exc:
            print(f"backups: {exc}", file=sys.stderr)
            return 1
        for relative in written:
            print(f"wrote {relative}")
        for relative in removed:
            print(f"removed {relative}")
        if not written and not removed:
            print("ok   backup resources already match the spec")
        return 0
    return check(repo)


COMMANDS = {"backups": _command}
