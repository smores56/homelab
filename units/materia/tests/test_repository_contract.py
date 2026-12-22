"""Native Materia repository contract: layout, manifests, resources and timers."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any

from homelab.materia.source import (
    ALLOWED_COMPONENT_TOP_FIELDS,
    ALLOWED_ROOT_SECTIONS,
    BINARY_SUFFIXES,
    EXPECTED_HOSTS,
    SERVICE_FIELDS,
    SERVICE_STATES,
    UNIT_SUFFIXES,
    classify_resource,
    component_names,
    expected_components,
    is_safe_relative_resource,
    load_json,
    load_toml,
    parse_unit_file,
    resolve_resource,
    resource_files,
)

FORBIDDEN_STATE_NAMES = frozenset(
    {
        "unit.toml",
        "pyproject.toml",
        "mise.toml",
        "README.md",
        "runbook.md",
        "PklProject",
        "render.sh",
    }
)
FORBIDDEN_STATE_DIRS = frozenset({"tests", "docs", "__pycache__"})
FORBIDDEN_STATE_SUFFIXES = frozenset({".py", ".pyi", ".pkl", ".pcf", ".md"})
RETIRED_RENDER_MARKERS = (".pkl", "PklProject", "render.sh", "materia-render")

BACKUP_SERVICES: dict[str, tuple[str, ...]] = {
    "agent": ("feeds", "agent-local"),
    "host-jobs": ("wallpapers", "github", "home"),
    "beszel": ("beszel",),
    "immich": ("photos",),
    "navidrome": ("music",),
    "opdshelf": ("books",),
    "syncthing": ("files",),
    "warpgate": ("warpgate",),
}
BACKUP_TARGETS = ("ssd", "hdd", "r2")


def test_state_root_is_the_exact_native_materia_source(state_root: Path) -> None:
    state_root = state_root.resolve()
    assert {path.name for path in state_root.iterdir()} == {
        "MANIFEST.toml",
        "components",
        "secrets",
    }
    assert (state_root / "MANIFEST.toml").is_file()
    assert (state_root / "components").is_dir()
    secrets_dir = state_root / "secrets"
    assert secrets_dir.is_dir()
    assert {path.name for path in secrets_dir.iterdir()} == {"vault.yml"}
    assert (secrets_dir / "vault.yml").is_file()

    errors: list[str] = []
    for path in sorted(state_root.rglob("*")):
        relative = path.relative_to(state_root).as_posix()
        if path.is_symlink():
            errors.append(f"{relative}: symlink is not allowed in the native source")
            continue
        if path.is_dir():
            if path.name in FORBIDDEN_STATE_DIRS:
                errors.append(f"{relative}: non-native directory in the native source")
            continue
        if path.name in FORBIDDEN_STATE_NAMES:
            errors.append(f"{relative}: non-native unit/project/doc file in state/")
        if path.suffix in FORBIDDEN_STATE_SUFFIXES and not (
            path.suffix == ".md" and path.name == "AGENTS.md" and "templates" in path.parts
        ):
            errors.append(f"{relative}: non-native file extension in state/")
        if path.stat().st_size == 0:
            errors.append(f"{relative}: native resource is empty")
        if path.suffix in BINARY_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"{relative}: native text resource is not UTF-8")
            continue
        for marker in RETIRED_RENDER_MARKERS:
            if marker in text:
                errors.append(f"{relative}: names retired Pkl/render surface marker {marker!r}")
    assert errors == [], "\n".join(errors)


def test_root_manifest_host_assignments_and_component_layout(state_root: Path) -> None:
    data = load_toml(state_root / "MANIFEST.toml")
    assert "Hosts" in data
    assert set(data) <= ALLOWED_ROOT_SECTIONS
    hosts = data["Hosts"]
    assert isinstance(hosts, dict)
    assert set(hosts) == set(EXPECTED_HOSTS)
    for host, expected in EXPECTED_HOSTS.items():
        row = hosts[host]
        assert isinstance(row, dict), f"[Hosts.{host}] is not a table"
        assert set(row) == {"Components"}
        components = row["Components"]
        assert isinstance(components, list)
        assert tuple(components) == expected

    assigned = [name for expected in EXPECTED_HOSTS.values() for name in expected]
    shared = {name for name in set(assigned) if assigned.count(name) > 1}
    assert shared <= {"principals"}
    assert expected_components() == sorted(set(assigned))

    components_dir = state_root / "components"
    entries = sorted(components_dir.iterdir(), key=lambda path: path.name)
    assert [path.name for path in entries if path.is_dir()] == expected_components()
    assert [path.name for path in entries if not path.is_dir()] == []
    for name in expected_components():
        assert (components_dir / name / "MANIFEST.toml").is_file(), (
            f"{name}: missing component MANIFEST.toml"
        )

    assert "build-cache" in expected_components()
    assert not {"builder", "nativelink", "step-ca"} & set(expected_components())
    assert not (state_root / "components" / "builder").exists()
    assert not (state_root / "components" / "nativelink").exists()


def _string_list(value: Any, label: str, errors: list[str]) -> list[str]:
    if not isinstance(value, list):
        errors.append(f"{label} must be a list of strings")
        return []
    good: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{label} has a non-string or empty entry {item!r}")
        else:
            good.append(item)
    duplicates = sorted({item for item in good if good.count(item) > 1})
    if duplicates:
        errors.append(f"{label} has duplicate entries: {', '.join(duplicates)}")
    return good


def test_component_manifests_have_valid_schema_and_resource_references(
    state_root: Path,
) -> None:
    errors: list[str] = []
    components_dir = state_root / "components"
    for name in component_names(state_root):
        component_dir = components_dir / name
        manifest = component_dir / "MANIFEST.toml"
        if not manifest.is_file():
            errors.append(f"{name}: missing MANIFEST.toml")
            continue
        data = load_toml(manifest)

        unknown_top = sorted(set(data) - ALLOWED_COMPONENT_TOP_FIELDS)
        if unknown_top:
            errors.append(f"{name}: unknown top-level manifest fields {unknown_top}")
        for table_field in ("Defaults", "Settings"):
            if table_field in data and not isinstance(data[table_field], dict):
                errors.append(f"{name}: {table_field} must be a table")

        secrets = _string_list(data.get("Secrets", []), f"{name}: Secrets", errors)
        scripts = _string_list(data.get("Scripts", []), f"{name}: Scripts", errors)
        snippets = _string_list(data.get("Snippets", []), f"{name}: Snippets", errors)
        for secret in secrets:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", secret):
                errors.append(f"{name}: secret name {secret!r} is not a valid key")
        for snippet in snippets:
            if not is_safe_relative_resource(snippet):
                errors.append(f"{name}: Snippets entry {snippet!r} is not relative")
            elif resolve_resource(component_dir, snippet) is None:
                errors.append(f"{name}: Snippets entry {snippet!r} does not exist")

        services = data.get("Services", [])
        if not isinstance(services, list):
            errors.append(f"{name}: Services must be an array of tables")
            services = []
        if not services:
            errors.append(f"{name}: manifest declares no [[Services]] entries")
        elif not any(
            isinstance(service, dict) and "RestartedBy" in service for service in services
        ):
            errors.append(f"{name}: manifest declares no RestartedBy trigger")

        seen_services: set[str] = set()
        for index, service in enumerate(services):
            label = f"{name}: Services[{index}]"
            if not isinstance(service, dict):
                errors.append(f"{label} must be a table")
                continue
            unknown = sorted(set(service) - SERVICE_FIELDS)
            if unknown:
                errors.append(f"{label}: unknown fields {unknown}")
            service_name = service.get("Service")
            if not isinstance(service_name, str) or not service_name.strip():
                errors.append(f"{label}: Service must be a non-empty string")
                service_name = None
            else:
                label = f"{name}: service {service_name}"
                if service_name in seen_services:
                    errors.append(f"{name}: duplicate Service {service_name!r}")
                seen_services.add(service_name)

            if "Type" in service and service["Type"] != "unit":
                errors.append(f'{label}: Type must be "unit"')
            resolved = (
                resolve_resource(component_dir, service_name) if service_name is not None else None
            )
            resolved_unit = resolved is not None and PurePosixPath(resolved).suffix in UNIT_SUFFIXES
            if resolved_unit and service.get("Type") != "unit":
                errors.append(f'{label}: plain systemd unit must set Type = "unit"')
            if service.get("Type") == "unit" and not resolved_unit:
                errors.append(
                    f'{label}: Type = "unit" needs a component .service or .timer resource'
                )
            if resolved is not None and resolved.suffix == ".service":
                unit = parse_unit_file(resolved)
                if (
                    unit.value("Service", "Type") == "oneshot"
                    and unit.value("Service", "RemainAfterExit") != "yes"
                    and service.get("Oneshot") is not True
                ):
                    errors.append(
                        f"{label}: paired oneshot unit without RemainAfterExit=yes "
                        "must set Oneshot = true"
                    )
            if "State" in service:
                state = service["State"]
                if not isinstance(state, str) or state not in SERVICE_STATES:
                    errors.append(
                        f"{label}: State must be one of {sorted(SERVICE_STATES)}, got {state!r}"
                    )
            for field in ("Disabled", "Oneshot"):
                if field in service and not isinstance(service[field], bool):
                    errors.append(f"{label}: {field} must be a boolean")
            if "Timeout" in service:
                timeout = service["Timeout"]
                if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
                    errors.append(f"{label}: Timeout must be a positive integer")
            for field in ("RestartedBy", "ReloadedBy"):
                if field not in service:
                    continue
                entries = _string_list(service[field], f"{label}: {field}", errors)
                for entry in entries:
                    if not is_safe_relative_resource(entry):
                        errors.append(
                            f"{label}: {field} entry {entry!r} is not a relative resource"
                        )
                        continue
                    if resolve_resource(component_dir, entry) is None:
                        errors.append(
                            f"{label}: {field} entry {entry!r} names no resource in {name}"
                        )

        declared_scripts: set[str] = set()
        for script in scripts:
            if not script.endswith(".sh"):
                errors.append(f"{name}: Scripts entry {script!r} must end in .sh")
            if not is_safe_relative_resource(script):
                errors.append(f"{name}: Scripts entry {script!r} is not relative")
                continue
            resolved = resolve_resource(component_dir, script)
            if resolved is None:
                errors.append(f"{name}: Scripts entry {script!r} does not exist")
            else:
                declared_scripts.add(resolved.relative_to(component_dir).as_posix())
        shell_files = {
            relative
            for relative in resource_files(component_dir)
            if PurePosixPath(relative).suffix == ".sh"
        }
        for unlisted in sorted(shell_files - declared_scripts):
            errors.append(f"{name}: shell resource {unlisted!r} is not listed in Scripts")

    assert errors == [], "\n".join(errors)


def test_every_component_resource_is_classified_and_owned(state_root: Path) -> None:
    errors: list[str] = []
    components_dir = state_root / "components"
    for name in component_names(state_root):
        component_dir = components_dir / name
        manifest = component_dir / "MANIFEST.toml"
        if not manifest.is_file():
            errors.append(f"{name}: missing MANIFEST.toml")
            continue
        data = load_toml(manifest)
        files = resource_files(component_dir)
        service_names: set[str] = set()
        owned: set[str] = set()

        for relative in files:
            path = component_dir / relative
            category = classify_resource(relative)
            if category == "unknown":
                errors.append(f"{name}/{relative}: unrecognised native resource extension")
                continue
            if category == "quadlet":
                unit = parse_unit_file(path)
                if path.suffix == ".container":
                    if "Container" not in unit.sections:
                        errors.append(f"{name}/{relative}: missing [Container] section")
                    if not unit.value("Container", "Image"):
                        errors.append(f"{name}/{relative}: missing Container Image=")
                    if not unit.value("Container", "ContainerName"):
                        errors.append(f"{name}/{relative}: missing Container ContainerName=")
                elif path.suffix == ".network" and "Network" not in unit.sections:
                    errors.append(f"{name}/{relative}: missing [Network] section")
            elif category == "systemd-unit":
                unit = parse_unit_file(path)
                expected_section = {
                    ".service": "Service",
                    ".timer": "Timer",
                    ".socket": "Socket",
                    ".mount": "Mount",
                    ".path": "Path",
                    ".target": "Unit",
                    ".slice": "Slice",
                    ".automount": "Automount",
                    ".swap": "Swap",
                    ".device": "Unit",
                }.get(path.suffix)
                if expected_section is not None and expected_section not in unit.sections:
                    errors.append(f"{name}/{relative}: missing [{expected_section}] section")
            elif category == "script":
                if not path.read_text(encoding="utf-8").startswith("#!"):
                    errors.append(f"{name}/{relative}: script has no shebang")
            elif category == "data":
                try:
                    if path.suffix == ".json":
                        load_json(path)
                    elif path.suffix == ".toml":
                        load_toml(path)
                except ValueError as exc:
                    errors.append(f"{name}/{relative}: invalid {path.suffix}: {exc}")

        scripts = data.get("Scripts", [])
        if isinstance(scripts, list):
            for script in scripts:
                if isinstance(script, str):
                    resolved = resolve_resource(component_dir, script)
                    if resolved is not None:
                        owned.add(resolved.relative_to(component_dir).as_posix())
        services = data.get("Services", [])
        if isinstance(services, list):
            for service in services:
                if not isinstance(service, dict):
                    continue
                service_name = service.get("Service")
                if isinstance(service_name, str) and service_name.strip():
                    service_names.add(service_name)
                    resolved = resolve_resource(component_dir, service_name)
                    if resolved is not None:
                        owned.add(resolved.relative_to(component_dir).as_posix())
                for field in ("RestartedBy", "ReloadedBy"):
                    entries = service.get(field)
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if not isinstance(entry, str):
                            continue
                        resolved = resolve_resource(component_dir, entry)
                        if resolved is not None:
                            owned.add(resolved.relative_to(component_dir).as_posix())
        for relative in files:
            path = PurePosixPath(relative)
            candidates: list[str] = []
            if path.suffix == ".container":
                candidates.append(path.with_name(f"{path.stem}.service").as_posix())
            elif path.suffix == ".network":
                candidates.append(path.with_name(f"{path.stem}-network.service").as_posix())
            if any(candidate in service_names for candidate in candidates):
                owned.add(relative)
        orphans = sorted(set(files) - owned)
        if orphans:
            errors.append(
                f"{name}: resources not owned by any Service/Scripts/RestartedBy/"
                f"ReloadedBy or Quadlet mapping: {orphans}"
            )

    assert errors == [], "\n".join(errors)


def test_backup_timers_are_eight_templates_with_33_concrete_instances(
    state_root: Path,
) -> None:
    errors: list[str] = []
    components_dir = state_root / "components"
    expected_templates = sorted(
        f"{component}/{component}-backup@.timer" for component in BACKUP_SERVICES
    )
    backup_timers = sorted(
        path.relative_to(components_dir).as_posix()
        for path in components_dir.rglob("*.timer")
        if "-backup" in path.name
    )
    if backup_timers != expected_templates:
        errors.append(f"backup timer resources are {backup_timers}, expected {expected_templates}")
    old_timers = sorted(
        path.relative_to(components_dir).as_posix()
        for path in components_dir.rglob("*-backup-*.timer")
    )
    if old_timers:
        errors.append(f"old concrete backup timers remain: {old_timers}")

    total_instances = 0
    for component in sorted(BACKUP_SERVICES):
        template_rel = f"{component}/{component}-backup@.timer"
        template = components_dir / template_rel
        if not template.is_file():
            errors.append(f"missing backup timer template {template_rel}")
        else:
            lines = [line.strip() for line in template.read_text(encoding="utf-8").splitlines()]
            for required in (
                "OnCalendar=daily",
                "Persistent=true",
                "RandomizedDelaySec=900",
                "Unit=%i.service",
                "WantedBy=timers.target",
            ):
                if required not in lines:
                    errors.append(f"{template_rel}: missing {required}")
            if not any(
                line.startswith("Description=") and line != "Description=" for line in lines
            ):
                errors.append(f"{template_rel}: missing Description")

        manifest_path = components_dir / component / "MANIFEST.toml"
        if not manifest_path.is_file():
            continue
        data = load_toml(manifest_path)
        entries: dict[str, list[dict[str, Any]]] = {}
        for entry in data.get("Services", []):
            if isinstance(entry, dict) and isinstance(entry.get("Service"), str):
                entries.setdefault(entry["Service"], []).append(entry)

        timer_entries = {
            name: rows
            for name, rows in entries.items()
            if name.endswith(".timer")
            and ("-backup@" in name or re.search(r"-backup-(?:ssd|hdd|r2)\.timer$", name))
        }
        expected_instances: dict[str, str] = {}
        for service in BACKUP_SERVICES[component]:
            for target in BACKUP_TARGETS:
                concrete_service = f"{service}-backup-{target}.service"
                if not (components_dir / component / concrete_service).is_file():
                    errors.append(
                        f"{component}: missing concrete backup service {concrete_service}"
                    )
                service_rows = entries.get(concrete_service, [])
                if len(service_rows) != 1:
                    errors.append(
                        f"{component}: expected one manifest entry for "
                        f"{concrete_service}, found {len(service_rows)}"
                    )
                else:
                    row = service_rows[0]
                    if row.get("Type") != "unit":
                        errors.append(f'{component}/{concrete_service}: Type is not "unit"')
                    if (
                        row.get("State") != "lazy"
                        or row.get("Disabled") is not True
                        or row.get("Oneshot") is not True
                    ):
                        errors.append(
                            f"{component}/{concrete_service}: expected State=lazy, "
                            "Disabled=true and Oneshot=true"
                        )
                    expected_restarted_by = [concrete_service, "profiles.toml"]
                    if row.get("RestartedBy") != expected_restarted_by:
                        errors.append(
                            f"{component}/{concrete_service}: RestartedBy is "
                            f"{row.get('RestartedBy')!r}, expected {expected_restarted_by!r}"
                        )
                instance = f"{component}-backup@{service}-backup-{target}.timer"
                expected_instances[instance] = concrete_service

        if set(timer_entries) != set(expected_instances):
            errors.append(
                f"{component}: backup timer manifest entries are "
                f"{sorted(timer_entries)}, expected {sorted(expected_instances)}"
            )
        bare_template = f"{component}-backup@.timer"
        if bare_template in entries:
            errors.append(f"{component}: manifest has a bare template entry for {bare_template}")
        for instance in expected_instances:
            rows = timer_entries.get(instance, [])
            if len(rows) != 1:
                errors.append(
                    f"{component}: timer instance {instance} has {len(rows)} manifest entries"
                )
                continue
            row = rows[0]
            if set(row) != {"Service", "Type", "RestartedBy"}:
                errors.append(
                    f"{component}: timer instance {instance} fields are "
                    f"{sorted(row)}, expected only Service, Type and RestartedBy"
                )
            if row.get("Type") != "unit":
                errors.append(f'{component}: timer instance {instance} Type is not "unit"')
            if row.get("RestartedBy") != [f"{component}-backup@.timer"]:
                errors.append(
                    f"{component}: timer instance {instance} RestartedBy is "
                    f"{row.get('RestartedBy')!r}, expected {[f'{component}-backup@.timer']!r}"
                )
        total_instances += len(expected_instances)
    if total_instances != 33:
        errors.append(f"backup timer template instances total {total_instances}, expected 33")
    assert errors == [], "\n".join(errors)
