"""Declarative backup spec loader and native Materia backup renderer.

The single backup table lives at `components/backups/specs/backups.toml`. The
state renderer combines it with the backups component resources to emit the
native `profiles.toml`, per-target backup services, timer template and manifest
service rows. This module contains only pure transforms over the loaded spec;
it has no host side effects and performs no writes.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homelab.control.inventory._catalog import app_image_ref

MANIFEST_BEGIN = "# BEGIN GENERATED BACKUP SERVICES (homelab-control state render)"
MANIFEST_END = "# END GENERATED BACKUP SERVICES"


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


class BackupSpecError(Exception):
    """The spec or the native tree cannot satisfy the backup render."""


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise BackupSpecError(f"{label} must be a list of strings")
    return tuple(value)


def _table(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BackupSpecError(f"{label} must be a table")
    return value


def load_spec(path: Path) -> BackupSpec:
    """Load one declarative backup table from TOML."""

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise BackupSpecError(f"{path}: {exc}") from exc
    try:
        policy_data = _table(data["policy"], "[policy]")
        image_row = policy_data["image_row"]
        if not isinstance(image_row, str):
            raise BackupSpecError("[policy].image_row must be a catalog image name")
        image = app_image_ref(image_row)
        if image is None:
            raise BackupSpecError(f"catalog has no image row {image_row!r}")
        policy = BackupPolicy(
            host=policy_data["host"],
            password_file=policy_data["password_file"],
            cache_dir=policy_data["cache_dir"],
            image=image,
            materia_root=policy_data["materia_root"],
            keep_daily=policy_data["keep_daily"],
            keep_weekly=policy_data["keep_weekly"],
            keep_monthly=policy_data["keep_monthly"],
            read_data_subset=policy_data["read_data_subset"],
            timeout_start_sec=policy_data["timeout_start_sec"],
            timeout_stop_sec=policy_data["timeout_stop_sec"],
            excludes=_strings(policy_data["excludes"], "[policy].excludes"),
        )
        dataset_roots = tuple(
            BackupDatasetRoot(
                prefix=row["prefix"],
                zfs_dataset=row["zfs_dataset"],
                live_mount=row["live_mount"],
                readiness_unit=row["readiness_unit"],
            )
            for row in data.get("dataset_roots", [])
        )
        targets = tuple(
            BackupTarget(
                name=row["name"],
                repository=row["repository"],
                network=row["network"],
                local_mount=row.get("local_mount"),
                env_file=row.get("env_file"),
                resolv_conf=bool(row.get("resolv_conf", False)),
            )
            for row in data.get("targets", [])
        )
        timer_data = _table(data["timer"], "[timer]")
        timer = BackupTimer(
            description=timer_data["description"],
            on_calendar=timer_data["on_calendar"],
            persistent=bool(timer_data["persistent"]),
            randomized_delay_sec=timer_data["randomized_delay_sec"],
            unit=timer_data["unit"],
            wanted_by=timer_data["wanted_by"],
        )
        components: list[BackupComponent] = []
        for row in data.get("components", []):
            services = tuple(
                BackupService(
                    name=service["name"],
                    sources=_strings(
                        service["sources"], f"{row['name']}.{service['name']}.sources"
                    ),
                    hook=service.get("hook"),
                    extra_requires=_strings(
                        service.get("extra_requires", []),
                        f"{row['name']}.{service['name']}.extra_requires",
                    ),
                    exclude=_strings(
                        service.get("exclude", []),
                        f"{row['name']}.{service['name']}.exclude",
                    ),
                )
                for service in row.get("services", [])
            )
            components.append(BackupComponent(name=row["name"], services=services))
        spec = BackupSpec(
            policy=policy,
            dataset_roots=dataset_roots,
            targets=targets,
            timer=timer,
            components=tuple(components),
            restore_order=_strings(data.get("restore_order", []), "restore_order"),
        )
    except KeyError as exc:
        raise BackupSpecError(f"{path}: missing key {exc.args[0]!r}") from exc
    if not spec.targets:
        raise BackupSpecError(f"{path}: no backup targets declared")
    if not spec.components:
        raise BackupSpecError(f"{path}: no backup components declared")
    return spec


def service_library(spec: BackupSpec) -> dict[str, BackupService]:
    """All backup services keyed by stable service name, in spec order."""

    library: dict[str, BackupService] = {}
    for component in spec.components:
        for service in component.services:
            if service.name in library:
                raise BackupSpecError(f"duplicate backup service name: {service.name}")
            library[service.name] = service
    return library


def render_profiles(component: BackupComponent, spec: BackupSpec) -> str:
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


def render_timer(spec: BackupSpec) -> str:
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
    spec: BackupSpec,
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


def render_manifest_entries(component: BackupComponent, spec: BackupSpec) -> str:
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


def native_file_contents(spec: BackupSpec) -> dict[str, str]:
    """Render every native file under a backup component, keyed by relative path."""

    files: dict[str, str] = {}
    for component in spec.components:
        files[f"{component.name}/profiles.toml"] = render_profiles(component, spec)
        files[f"{component.name}/{component.name}-backup@.timer"] = render_timer(spec)
        for service in component.services:
            for target in spec.targets:
                name = f"{service.name}-backup-{target.name}.service"
                files[f"{component.name}/{name}"] = render_service(component, service, target, spec)
    return files
