#!/usr/bin/env bats
# bats file_tags=materia
# The native Materia repository contract: the root host assignments, every
# component manifest's shape and references, resource reverse completeness,
# component-scoped secrets and the full systemd-analyze unit sweep. `materia
# validate` is live-host validation only -- it needs systemd D-Bus and Podman
# sockets -- and no offline renderer is assumed; these checks are the static
# replacement for the retired Pkl aggregate/render checks.
#
#   bats apps/materia/tests/repository.bats
#
# systemd-analyze is not a host tool; a host without it reports a skip that
# names it, and CI installs it.
load ../../../tests/helpers

load ../../../tests/helpers-systemd
# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

setup_file() {
    cat >"$BATS_FILE_TMPDIR/repository.py" <<'PY'
import re
import sys
import tomllib
from pathlib import Path, PurePosixPath

REPO = Path(sys.argv[1])
MODE = sys.argv[2]
MATERIA = REPO / "apps" / "materia"
COMPONENTS = MATERIA / "components"

EXPECTED_HOSTS = {
    "smortress": [
        "opdshelf",
        "beszel",
        "navidrome",
        "syncthing",
        "immich",
        "agent",
        "zot",
        "host-jobs",
        "build-cache",
    ],
    "smoresnet": ["gateway"],
}
TOP_FIELDS = {"Secrets", "Scripts", "Defaults", "Services"}
SERVICE_FIELDS = {
    "Service",
    "Type",
    "State",
    "Disabled",
    "Oneshot",
    "Timeout",
    "RestartedBy",
    "ReloadedBy",
}
STATES = {"normal", "lazy", "inert"}
UNIT_SUFFIXES = (".service", ".timer")
SECRET_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])materia-[A-Za-z0-9][A-Za-z0-9_-]*")


def parse(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def report(errors):
    if errors:
        for error in errors:
            print(f"repository: {error}", file=sys.stderr)
        raise SystemExit(1)


def component_names():
    return sorted({name for names in EXPECTED_HOSTS.values() for name in names})


def template_name(name):
    # Systemd template instances (`name@instance.timer`) name the template
    # resource (`name@.timer`) of the same component, so a single template timer
    # can back concrete instance Service entries and RestartedBy references.
    path = PurePosixPath(name)
    base = path.name
    if "@" not in base or "@." in base:
        return None
    at = base.index("@")
    dot = base.rfind(".")
    if dot <= at:
        return None
    return path.with_name(base[: at + 1] + base[dot:]).as_posix()


def resolve_resource(component_dir, name):
    if not isinstance(name, str) or not name:
        return None
    for candidate in (name, template_name(name)):
        if not candidate:
            continue
        path = PurePosixPath(candidate)
        if path.is_absolute() or ".." in path.parts:
            continue
        if (component_dir / candidate).is_file():
            return path.as_posix()
    return None


def list_of_strings(value, label, errors):
    if not isinstance(value, list):
        errors.append(f"{label} must be a list of strings")
        return []
    good = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{label} has a non-string or empty entry {item!r}")
        else:
            good.append(item)
    duplicates = sorted({item for item in good if good.count(item) > 1})
    if duplicates:
        errors.append(f"{label} has duplicate entries: {', '.join(duplicates)}")
    return good


def resource_files(component_dir):
    return sorted(
        path.relative_to(component_dir).as_posix()
        for path in component_dir.rglob("*")
        if path.is_file() and path.relative_to(component_dir).as_posix() != "MANIFEST.toml"
    )


def check_layout():
    errors = []
    manifest = MATERIA / "MANIFEST.toml"
    if not manifest.is_file():
        report([f"missing {manifest.relative_to(REPO)}"])
    data = parse(manifest)
    if set(data) != {"Hosts"}:
        errors.append(f"root manifest top-level fields are {sorted(data)}, expected only Hosts")
    hosts = data.get("Hosts")
    if not isinstance(hosts, dict):
        errors.append("root manifest has no [Hosts] table")
        hosts = {}
    if set(hosts) != set(EXPECTED_HOSTS):
        errors.append(f"root manifest hosts are {sorted(hosts)}, expected {sorted(EXPECTED_HOSTS)}")
    for host, expected in EXPECTED_HOSTS.items():
        row = hosts.get(host)
        if not isinstance(row, dict):
            errors.append(f"[Hosts.{host}] is missing")
            continue
        if set(row) != {"Components"}:
            errors.append(f"[Hosts.{host}] fields are {sorted(row)}, expected only Components")
        if row.get("Components") != expected:
            errors.append(
                f"[Hosts.{host}] Components is {row.get('Components')!r}, expected {expected!r}"
            )

    assigned = component_names()
    entries = sorted(COMPONENTS.iterdir(), key=lambda path: path.name) if COMPONENTS.is_dir() else []
    actual_dirs = sorted(path.name for path in entries if path.is_dir())
    if actual_dirs != assigned:
        errors.append(
            f"component directories are {actual_dirs}, expected assigned union {assigned}"
        )
    extra_entries = sorted(
        path.name for path in entries if not path.is_dir() or path.name not in assigned
    )
    if extra_entries:
        errors.append(f"unexpected entries directly under components/: {extra_entries}")
    for name in assigned:
        component_dir = COMPONENTS / name
        component_manifest = component_dir / "MANIFEST.toml"
        if not component_manifest.is_file():
            errors.append(f"missing component manifest {component_manifest.relative_to(REPO)}")
            continue
        component = parse(component_manifest)
        services = component.get("Services")
        if not isinstance(services, list) or not services:
            errors.append(f"{name}: manifest starts no [[Services]] entries")
        elif not any(isinstance(service, dict) and "RestartedBy" in service for service in services):
            errors.append(f"{name}: manifest declares no RestartedBy trigger")
        if not isinstance(component.get("Secrets", []), list):
            errors.append(f"{name}: Secrets must be a list")
        if not isinstance(component.get("Scripts", []), list):
            errors.append(f"{name}: Scripts must be a list")

    expected_root_entries = {"MANIFEST.toml", "components", "secrets", "tests"}
    actual_root_entries = {path.name for path in MATERIA.iterdir()}
    stale_root = sorted(actual_root_entries - expected_root_entries)
    if stale_root:
        errors.append(f"stale entries under apps/materia: {stale_root}")
    missing_root = sorted(expected_root_entries - actual_root_entries)
    if missing_root:
        errors.append(f"missing entries under apps/materia: {missing_root}")

    stale_paths = [
        "apps/materia.pkl",
        "apps/lib",
        "apps/lib/materia.pkl",
        "apps/tests",
        "apps/tests/Materia.pkl",
        "apps/render.sh",
        "apps/PklProject",
    ]
    for relative in stale_paths:
        if (REPO / relative).exists():
            errors.append(f"stale generated/Pkl path remains: {relative}")
    for name in ("agent", "beszel", "build-cache", "gateway", "host-jobs", "immich",
                 "navidrome", "opdshelf", "syncthing", "zot"):
        if (REPO / "apps" / name).exists():
            errors.append(f"stale model-only directory remains: apps/{name}")
    for path in sorted((REPO / "apps").rglob("*")):
        if path.is_file() and (
            path.suffix in (".pkl", ".pcf")
            or path.name in ("PklProject", "render.sh")
        ):
            errors.append(f"stale generated/Pkl basename remains: {path.relative_to(REPO)}")
    for path in sorted(COMPONENTS.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if (
            ".pkl" in text
            or "apps/render.sh" in text
            or "materia-render" in text
        ):
            errors.append(f"{path.relative_to(REPO)} still names the retired Pkl/render surface")
    report(errors)


def check_manifests():
    errors = []
    for name in component_names():
        component_dir = COMPONENTS / name
        manifest = component_dir / "MANIFEST.toml"
        if not manifest.is_file():
            errors.append(f"{name}: missing MANIFEST.toml")
            continue
        text = manifest.read_text(encoding="utf-8")
        data = parse(manifest)
        unknown_top = sorted(set(data) - TOP_FIELDS)
        if unknown_top:
            errors.append(f"{name}: unknown top-level manifest fields {unknown_top}")
        if "Defaults" in data and not isinstance(data["Defaults"], dict):
            errors.append(f"{name}: Defaults must be a table")
        secrets = list_of_strings(data.get("Secrets", []), f"{name}: Secrets", errors)
        scripts = list_of_strings(data.get("Scripts", []), f"{name}: Scripts", errors)

        lines = text.splitlines()
        first_service = None
        for index, line in enumerate(lines):
            if line.split("#", 1)[0].strip() == "[[Services]]":
                first_service = index
                break
        positions = {}
        for field in ("Secrets", "Scripts"):
            matches = [
                index
                for index, line in enumerate(lines)
                if re.match(rf"^\s*{field}\s*=", line) and not line.lstrip().startswith("#")
            ]
            if len(matches) > 1:
                errors.append(f"{name}: {field} is assigned more than once at top level")
            if matches:
                positions[field] = matches[0]
                if first_service is not None and matches[0] > first_service:
                    errors.append(f"{name}: top-level {field} must precede the first [[Services]]")
        if "Secrets" in positions and "Scripts" in positions:
            if positions["Secrets"] > positions["Scripts"]:
                errors.append(f"{name}: top-level Secrets must precede Scripts")

        services = data.get("Services", [])
        if not isinstance(services, list):
            errors.append(f"{name}: Services must be an array of tables")
            services = []
        if not services:
            errors.append(f"{name}: manifest declares no [[Services]]")
        seen_services = set()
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
                errors.append(f"{label}: Type must be \"unit\"")
            resolved = resolve_resource(component_dir, service_name) if service_name else None
            resolved_unit = (
                resolved is not None and PurePosixPath(resolved).suffix in UNIT_SUFFIXES
            )
            if resolved_unit and service.get("Type") != "unit":
                errors.append(f'{label}: plain systemd unit must set Type = "unit"')
            if service.get("Type") == "unit" and not resolved_unit:
                errors.append(
                    f"{label}: Type = \"unit\" needs a component .service or .timer resource"
                )
            if "State" in service:
                if not isinstance(service["State"], str) or service["State"] not in STATES:
                    errors.append(
                        f"{label}: State must be one of {sorted(STATES)}, got {service['State']!r}"
                    )
            for field in ("Disabled", "Oneshot"):
                if field in service and not isinstance(service[field], bool):
                    errors.append(f"{label}: {field} must be a boolean")
            if "Timeout" in service:
                timeout = service["Timeout"]
                if (
                    not isinstance(timeout, int)
                    or isinstance(timeout, bool)
                    or timeout <= 0
                ):
                    errors.append(f"{label}: Timeout must be a positive integer")
            for field in ("RestartedBy", "ReloadedBy"):
                if field not in service:
                    continue
                entries = list_of_strings(service[field], f"{label}: {field}", errors)
                for entry in entries:
                    if resolve_resource(component_dir, entry) is None:
                        errors.append(
                            f"{label}: {field} entry {entry!r} names no resource in {name}"
                        )

        script_files = {
            path.name
            for path in component_dir.rglob("*.sh")
            if path.is_file()
        }
        for script in scripts:
            if not script.endswith(".sh"):
                errors.append(f"{name}: Scripts entry {script!r} must end in .sh")
            if resolve_resource(component_dir, script) is None:
                errors.append(f"{name}: Scripts entry {script!r} does not exist")
        for script in sorted(script_files - set(scripts)):
            errors.append(f"{name}: shell resource {script!r} is not listed in Scripts")
    report(errors)


def check_resources():
    errors = []
    for name in component_names():
        component_dir = COMPONENTS / name
        manifest = component_dir / "MANIFEST.toml"
        if not manifest.is_file():
            errors.append(f"{name}: missing MANIFEST.toml")
            continue
        data = parse(manifest)
        files = set(resource_files(component_dir))
        owned = set()
        service_names = set()
        scripts = data.get("Scripts", [])
        if isinstance(scripts, list):
            for script in scripts:
                resolved = resolve_resource(component_dir, script)
                if resolved:
                    owned.add(resolved)
        services = data.get("Services", [])
        if isinstance(services, list):
            for service in services:
                if not isinstance(service, dict):
                    continue
                service_name = service.get("Service")
                if isinstance(service_name, str) and service_name.strip():
                    service_names.add(service_name)
                    resolved = resolve_resource(component_dir, service_name)
                    if resolved:
                        owned.add(resolved)
                for field in ("RestartedBy", "ReloadedBy"):
                    entries = service.get(field)
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if not isinstance(entry, str):
                            continue
                        resolved = resolve_resource(component_dir, entry)
                        if resolved:
                            owned.add(resolved)
        for relative in files:
            path = PurePosixPath(relative)
            candidates = []
            if path.suffix == ".container":
                candidates.append(path.with_name(f"{path.stem}.service").as_posix())
            elif path.suffix == ".network":
                candidates.append(path.with_name(f"{path.stem}-network.service").as_posix())
            if any(candidate in service_names for candidate in candidates):
                owned.add(relative)
        orphans = sorted(files - owned)
        if orphans:
            errors.append(
                f"{name}: resources not owned by any Service/Scripts/RestartedBy/ReloadedBy "
                f"or Quadlet mapping: {orphans}"
            )
    report(errors)


def check_secrets():
    errors = []
    declarations = {}
    for name in component_names():
        manifest = COMPONENTS / name / "MANIFEST.toml"
        if not manifest.is_file():
            errors.append(f"{name}: missing MANIFEST.toml")
            continue
        data = parse(manifest)
        secrets = list_of_strings(data.get("Secrets", []), f"{name}: Secrets", errors)
        declarations[name] = secrets
    owners = {}
    for name, secrets in declarations.items():
        for secret in secrets:
            owners.setdefault(secret, []).append(name)
    for secret, declared_by in sorted(owners.items()):
        if len(declared_by) > 1:
            errors.append(
                f"secret {secret!r} is declared by multiple components: {declared_by}"
            )
    for name, secrets in declarations.items():
        component_dir = COMPONENTS / name
        tokens = {}
        for path in sorted(component_dir.rglob("*")):
            if not path.is_file() or path.relative_to(component_dir).as_posix() == "MANIFEST.toml":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for token in SECRET_TOKEN.findall(text):
                tokens.setdefault(token, path.relative_to(REPO).as_posix())
        declared_tokens = {f"materia-{secret}" for secret in secrets}
        for secret in secrets:
            token = f"materia-{secret}"
            if token not in tokens:
                errors.append(
                    f"{name}: declares secret {secret!r} but no component resource consumes {token}"
                )
        for token, source in sorted(tokens.items()):
            if token in declared_tokens:
                continue
            other = [
                owner for owner, owner_secrets in declarations.items()
                if owner != name and token in {f"materia-{secret}" for secret in owner_secrets}
            ]
            if other:
                errors.append(
                    f"{source} in {name} consumes {token} declared by {', '.join(other)}"
                )
            else:
                errors.append(
                    f"{source} in {name} consumes undeclared Materia secret token {token}"
                )
    report(errors)


BACKUP_SERVICES = {
    "agent": ("feeds", "agent-media", "agent-local"),
    "host-jobs": ("wallpapers", "github", "home"),
    "beszel": ("beszel",),
    "immich": ("photos",),
    "navidrome": ("music",),
    "opdshelf": ("books",),
    "syncthing": ("files",),
}
BACKUP_TARGETS = ("ssd", "hdd", "r2")


def check_backup_timers():
    errors = []
    expected_templates = {
        f"{component}/{component}-backup@.timer" for component in BACKUP_SERVICES
    }
    backup_timers = sorted(
        path.relative_to(COMPONENTS).as_posix()
        for path in COMPONENTS.rglob("*.timer")
        if "-backup" in path.name
    )
    expected_template_list = sorted(expected_templates)
    if backup_timers != expected_template_list:
        errors.append(
            f"backup timer resources are {backup_timers}, expected {expected_template_list}"
        )
    old_timers = sorted(
        path.relative_to(COMPONENTS).as_posix()
        for path in COMPONENTS.rglob("*-backup-*.timer")
    )
    if old_timers:
        errors.append(f"old concrete backup timers remain: {old_timers}")

    total_instances = 0
    for component in sorted(BACKUP_SERVICES):
        template_rel = f"{component}/{component}-backup@.timer"
        template = COMPONENTS / template_rel
        if not template.is_file():
            errors.append(f"missing backup timer template {template_rel}")
        else:
            lines = [
                line.strip()
                for line in template.read_text(encoding="utf-8").splitlines()
            ]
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
                line.startswith("Description=") and line != "Description="
                for line in lines
            ):
                errors.append(f"{template_rel}: missing Description")

        manifest_path = COMPONENTS / component / "MANIFEST.toml"
        if not manifest_path.is_file():
            continue
        data = parse(manifest_path)
        services = [
            entry
            for entry in data.get("Services", [])
            if isinstance(entry, dict)
        ]
        entries = {}
        for entry in services:
            name = entry.get("Service")
            if isinstance(name, str):
                entries.setdefault(name, []).append(entry)

        timer_entries = {
            name: rows
            for name, rows in entries.items()
            if name.endswith(".timer")
            and (
                "-backup@" in name
                or re.search(r"-backup-(?:ssd|hdd|r2)\.timer$", name)
            )
        }
        expected_instances = {}
        for service in BACKUP_SERVICES[component]:
            for target in BACKUP_TARGETS:
                concrete_service = f"{service}-backup-{target}.service"
                if not (COMPONENTS / component / concrete_service).is_file():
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
                        errors.append(
                            f"{component}/{concrete_service}: Type is not \"unit\""
                        )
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
        if f"{component}-backup@.timer" in entries:
            errors.append(
                f"{component}: manifest has a bare template entry for "
                f"{component}-backup@.timer"
            )
        expected_template = f"{component}-backup@.timer"
        for instance in expected_instances:
            rows = timer_entries.get(instance, [])
            if len(rows) != 1:
                errors.append(
                    f"{component}: timer instance {instance} has {len(rows)} "
                    "manifest entries"
                )
                continue
            row = rows[0]
            if set(row) != {"Service", "Type", "RestartedBy"}:
                errors.append(
                    f"{component}: timer instance {instance} fields are "
                    f"{sorted(row)}, expected only Service, Type and RestartedBy"
                )
            if row.get("Type") != "unit":
                errors.append(
                    f"{component}: timer instance {instance} Type is not \"unit\""
                )
            if row.get("RestartedBy") != [expected_template]:
                errors.append(
                    f"{component}: timer instance {instance} RestartedBy is "
                    f"{row.get('RestartedBy')!r}, expected {[expected_template]!r}"
                )
        total_instances += len(expected_instances)
    if total_instances != 33:
        errors.append(
            f"backup timer template instances total {total_instances}, expected 33"
        )
    report(errors)


if MODE == "layout":
    check_layout()
elif MODE == "manifests":
    check_manifests()
elif MODE == "resources":
    check_resources()
elif MODE == "secrets":
    check_secrets()
elif MODE == "backup-timers":
    check_backup_timers()
else:
    raise SystemExit(f"repository: unknown mode {MODE}")
PY
}

@test "the repository manifest keeps the exact host assignments and component layout" {
    run python3 "$BATS_FILE_TMPDIR/repository.py" "$repo_root" layout
    assert_success
}

@test "every component manifest has valid service fields, ordering and resource references" {
    run python3 "$BATS_FILE_TMPDIR/repository.py" "$repo_root" manifests
    assert_success
}

@test "every component resource belongs to a manifest entry or Quadlet mapping" {
    run python3 "$BATS_FILE_TMPDIR/repository.py" "$repo_root" resources
    assert_success
}

@test "declared secrets are consumed only inside their owning component" {
    run python3 "$BATS_FILE_TMPDIR/repository.py" "$repo_root" secrets
    assert_success
}

@test "backup timers are seven component templates with 33 concrete instances" {
    run python3 "$BATS_FILE_TMPDIR/repository.py" "$repo_root" backup-timers
    assert_success
}

@test "the existing vault checker agrees with the component manifests" {
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli materia-vault check
    assert_success
    assert_output --partial "declared secret(s)"
}

@test "systemd-analyze accepts every component service and timer" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    local -a units=()
    while IFS= read -r unit; do
        units+=("$unit")
    done < <(find "$materia/components" -type f \( -name '*.service' -o -name '*.timer' \) | sort)
    assert [ "${#units[@]}" -gt 0 ]
    run verify_systemd_units "${units[@]}"
    assert_success
}
