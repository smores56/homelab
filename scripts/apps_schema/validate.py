"""Validate tenant app definitions: the schema is the whole language."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

Problems = list[str]

TOP_LEVEL_KEYS = {"image", "port", "env", "secrets", "quota", "egress"}
REQUIRED_KEYS = ("image", "port", "egress")

EGRESS_CLASSES = {"internet", "none"}

#: Platform-owned ceiling on one app's data directory. The `apps` dataset has
#: its own quota, so this bounds a single app rather than the tenant.
QUOTA_CEILING = "50G"

#: The container port is never published on the host: the platform assigns its
#: own loopback port for the root-owned ingress proxy. Any port the image
#: listens on is therefore legal, because every rendered unit lowers
#: `net.ipv4.ip_unprivileged_port_start` in its own namespace: every capability
#: is dropped, including the one that would otherwise be needed for ports below
#: 1024.
PORT_MIN = 1
PORT_MAX = 65535

#: Control characters are refused everywhere a string is accepted: a newline in
#: an env value is how one definition becomes an extra directive in a rendered
#: unit. `\Z` rather than `$` because `$` also matches before a trailing
#: newline, which would let the same character through a name or a reference.
CONTROL = re.compile(r"[\x00-\x1f\x7f]", re.ASCII)
#: A rendered `Environment=` line carries the value verbatim. Quadlet splits on
#: whitespace, a trailing backslash continues the line (dropping the next
#: directive), `%` is a systemd specifier, and quotes and `#` change how the
#: generator reads the value. Refuse the characters rather than escape them:
#: an app that needs them needs a platform change, not a definition.
ENV_FORBIDDEN = re.compile(r"[\s\\\"'`%#]", re.ASCII)

APP_NAME = re.compile(r"[a-z](?:[a-z0-9-]{0,29}[a-z0-9])?\Z", re.ASCII)
#: A distribution reference with a tag and no digest: every tag floats on
#: `AutoUpdate=registry`, so a digest would be a second identity podman ignores.
#: Anything that is not part of a repository path or a tag stays out: no `%`,
#: `;`, `$` or space ever reaches podman or a generated `Image=` line.
IMAGE_REF = re.compile(
    r"(?:[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*)"
    r":[A-Za-z0-9_][A-Za-z0-9._-]{0,127}\Z",
    re.ASCII,
)
ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]*\Z", re.ASCII)
SECRET_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z", re.ASCII)
# SOPS keys are identifiers, so they use underscores; a definition's secret name
# keeps the hyphenated form and maps to its key by replacing - with _.
SECRET_KEY = re.compile(r"[a-z][a-z0-9_]*\Z", re.ASCII)
QUOTA = re.compile(r"([0-9]+)([KMGT])\Z", re.ASCII)

UNIT_BYTES = {"K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}

#: Platform-owned defaults. A definition cannot change them, and the schema
#: has no field that would: these are policy, not configuration.


def quota_bytes(value: str) -> int | None:
    match = QUOTA.match(value)
    if not match:
        return None
    amount, unit = match.groups()
    return int(amount) * UNIT_BYTES[unit]


def has_control(value: str) -> bool:
    return CONTROL.search(value) is not None


def check_definition(
    name: str,
    data: dict[str, Any],
    where: str,
    tenant_secrets: dict[str, Any] | None,
    problems: Problems,
) -> None:
    def add(message: str) -> None:
        problems.append(f"{where}: {message}")

    for key in sorted(set(data) - TOP_LEVEL_KEYS):
        add(f"unknown key '{key}'")
    for key in REQUIRED_KEYS:
        if key not in data:
            add(f"missing required key '{key}'")

    if "image" in data:
        image = data["image"]
        if not isinstance(image, str):
            add("image must be a string")
        elif not IMAGE_REF.match(image):
            add("image must carry a tag: <repo>:<tag>")

    if "port" in data:
        port = data["port"]
        if isinstance(port, bool) or not isinstance(port, int):
            add(f"port must be an integer in {PORT_MIN}-{PORT_MAX}")
        elif not PORT_MIN <= port <= PORT_MAX:
            add(f"port must be an integer in {PORT_MIN}-{PORT_MAX}")

    if "egress" in data:
        egress = data["egress"]
        if not isinstance(egress, str) or egress not in EGRESS_CLASSES:
            add('egress must be "internet" or "none"')

    if "env" in data:
        env = data["env"]
        if not isinstance(env, dict):
            add("env must be a table of string values")
        else:
            for key, value in env.items():
                if not ENV_NAME.match(key):
                    add(f"env name '{key}' must match {ENV_NAME.pattern[:-2]}")
                if not isinstance(value, str):
                    add(f"env value for '{key}' must be a string")
                elif has_control(value):
                    add(f"env value for '{key}' must not contain control characters")
                elif ENV_FORBIDDEN.search(value):
                    add(
                        f"env value for '{key}' must not contain whitespace, quotes, "
                        "a backslash, '%' or '#'"
                    )

    if "quota" in data:
        quota = data["quota"]
        if not isinstance(quota, str):
            add('quota must be a string such as "10G"')
        else:
            size = quota_bytes(quota)
            ceiling = quota_bytes(QUOTA_CEILING)
            if size is None:
                add("quota must be a whole number with a K, M, G or T unit")
            elif size <= 0:
                add("quota must be greater than zero")
            elif ceiling is not None and size > ceiling:
                add(f"quota exceeds the platform ceiling of {QUOTA_CEILING}")

    if "secrets" in data:
        secrets = data["secrets"]
        if not isinstance(secrets, list) or not all(
            isinstance(secret, str) and SECRET_NAME.match(secret) for secret in secrets
        ):
            add("secrets must be a list of lower-case names")
        else:
            check_secrets(name, secrets, tenant_secrets, add)


def check_secrets(
    name: str,
    secrets: list[str],
    tenant_secrets: dict[str, Any] | None,
    add: Callable[[str], None],
) -> None:
    """A definition may reference only secrets declared under its own name."""
    if not secrets:
        return
    if tenant_secrets is None:
        add("secrets reference the tenant SOPS file, but none was given (--secrets)")
        return
    declared = tenant_secrets.get(name, {})
    if not isinstance(declared, dict):
        add(f"'{name}' is not a table in the tenant SOPS file")
        return
    for secret in sorted(secrets):
        key = secret.replace("-", "_")
        if key not in declared:
            add(
                f"secret '{secret}' is not declared for '{name}' in the tenant SOPS file "
                f"(expected key '{key}')"
            )


def load_tenant_secrets(path: Path | None) -> tuple[dict[str, Any] | None, list[str]]:
    problems: Problems = []
    if path is None:
        return None, problems
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        return None, [f"{path}: cannot read the tenant SOPS file: {error.strerror}"]
    except ValueError as error:
        return None, [f"{path}: tenant SOPS file is not valid JSON: {error}"]
    if not isinstance(document, dict):
        return None, [f"{path}: tenant SOPS file must be a JSON object"]
    apps = document.get("apps", {})
    if not isinstance(apps, dict):
        return None, [f"{path}: tenant SOPS file has no 'apps' table"]
    for app_name, table in apps.items():
        if not isinstance(app_name, str) or not APP_NAME.fullmatch(app_name):
            problems.append(f"{path}: '{app_name}' is not a lower-case app name")
        if not isinstance(table, dict):
            problems.append(f"{path}: apps.{app_name} is not a table")
            continue
        for key in table:
            if not isinstance(key, str) or not SECRET_KEY.fullmatch(key):
                problems.append(f"{path}: apps.{app_name}.{key} is not a snake_case secret key")
    return apps, problems


def scan(root: Path, secrets: Path | None) -> tuple[Problems, list[tuple[str, dict[str, Any]]]]:
    """Validate the tree and return the parsed definitions it accepted.

    Rendering uses these definitions rather than re-reading the files, so a
    definition cannot change between the check and the write.
    """
    tenant_secrets, problems = load_tenant_secrets(secrets)
    if problems:
        return problems, []

    apps = root / "apps"
    if not apps.is_dir():
        # The host re-runs this on a fetched commit; a wrong path or a failed
        # clone must stop the deploy, never render an empty tenant.
        return [f"{root}: no apps/ directory"], []

    definitions: list[tuple[str, dict[str, Any]]] = []
    for directory in sorted(p for p in apps.iterdir() if p.is_dir()):
        name = directory.name
        where = f"apps/{name}/app.toml"
        if not APP_NAME.match(name):
            problems.append(f"{directory}: app name must be lower-case letters, digits and hyphens")
        definition = directory / "app.toml"
        if not definition.is_file():
            problems.append(f"apps/{name}: missing app.toml")
            continue
        try:
            data = tomllib.loads(definition.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            problems.append(f"{where}: not valid TOML: {error}")
            continue
        except (OSError, ValueError) as error:
            problems.append(f"{where}: cannot read: {error}")
            continue
        check_definition(name, data, where, tenant_secrets, problems)
        definitions.append((name, data))

    return problems, definitions


def validate_root(root: Path, secrets: Path | None) -> Problems:
    problems, _ = scan(root, secrets)
    return problems
