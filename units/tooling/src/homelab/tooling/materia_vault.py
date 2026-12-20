"""Check the Materia SOPS vault's isolation.

`check` is keyless. When the vault is present it proves the vault's component
keys match the component manifests, every declared secret has a consumer inside
its own component, no runtime resource outside the component names it, and no
retired boot-plane or pre-Materia secret reference remains. A checkout without
it reports what is missing rather than pretending the vault is valid.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

from .secrets import find_checkout_root

VAULT = Path("units/materia/state/secrets/vault.yml")
COMPONENTS = Path("units/materia/state/components")

RETIRED_SECRET_NAMES = (
    "immich-db-password",
    "opdshelf-admin-password",
    "beszel-agent-key",
    "beszel-agent-token",
    "agent-immich-api-key",
    "agent-thundermail-app-password",
    "agent-ui-assistant-password",
    "simplefin-access-url",
    "tinyfish-api-key",
    "agent-github-token",
)
RUNTIME_ROOTS = (
    Path("units/materia/state/components"),
    Path("units/server/state"),
    Path("units/server/state/rootfs"),
    Path("units/server/state/scripts"),
)
TEXT_SUFFIXES = {
    ".container",
    ".service",
    ".timer",
    ".network",
    ".conf",
    ".sh",
    ".py",
    ".json",
    ".nft",
}


def manifests(repo: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for manifest in sorted((repo / COMPONENTS).glob("*/MANIFEST.toml")):
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        secrets = list(data.get("Secrets", []))
        found[manifest.parent.name] = secrets
    return found


def vault_keys(repo: Path) -> dict[str, list[str]] | None:
    path = repo / VAULT
    if not path.exists():
        return None
    keys: dict[str, list[str]] = {}
    in_components = False
    component = None
    component_indent = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("sops:"):
            break
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            if line.startswith("components:"):
                in_components = True
            elif in_components:
                break
            continue
        if not in_components:
            continue
        match = re.match(
            r'^(?:"([^"]+)"|([A-Za-z0-9_-]+)):\s*(.*)$',
            line.strip(),
        )
        if not match:
            continue
        name = match.group(1) or match.group(2)
        value = match.group(3).strip()
        if not value:
            component = name
            component_indent = indent
            keys.setdefault(component, [])
            continue
        if component is None or indent <= component_indent:
            continue
        if value.strip("\"'").startswith("ENC["):
            keys[component].append(name)
    return keys


def runtime_files(repo: Path) -> list[Path]:
    files: list[Path] = []
    for root in RUNTIME_ROOTS:
        base = repo / root
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.suffix == ""):
                files.append(path)
    return sorted(files)


def check(repo: Path) -> int:
    problems = 0

    def bad(message: str) -> None:
        nonlocal problems
        print(f"materia-vault: {message}", file=sys.stderr)
        problems += 1

    declared = manifests(repo)
    if not declared:
        bad(f"no component manifests found under {COMPONENTS}")
        return 1
    expected: dict[str, set[str]] = {}
    for component, secrets in declared.items():
        if len(set(secrets)) != len(secrets):
            bad(f"{component} declares the same secret twice")
        expected[component] = set(secrets)
        component_files = sorted((repo / COMPONENTS / component).iterdir())
        for secret in secrets:
            token = f"materia-{secret}"
            if not any(
                path.is_file() and token in path.read_text(encoding="utf-8", errors="replace")
                for path in component_files
                if path.name != "MANIFEST.toml"
            ):
                bad(f"{component} declares {secret} but no component resource consumes {token}")
            for path in runtime_files(repo):
                rel = path.relative_to(repo)
                owner = (
                    rel.parts[4]
                    if rel.parts[:4] == ("units", "materia", "state", "components")
                    else None
                )
                if owner == component or path.name == "MANIFEST.toml":
                    continue
                if token in path.read_text(encoding="utf-8", errors="replace"):
                    bad(f"{rel} outside {component} references {token}")

    # The empty expected secret set is still checked against the component files.
    keys = vault_keys(repo)
    if keys is None:
        print(
            f"materia-vault: warning: {VAULT} is absent (operator migration has not run); "
            "component keys and consumers were checked",
            file=sys.stderr,
        )
    else:
        for component in sorted(set(keys) | set(expected)):
            have = set(keys.get(component, []))
            want = expected.get(component, set())
            for secret in sorted(want - have):
                bad(f"{VAULT} has no components.{component}.{secret}")
            for secret in sorted(have - want):
                bad(f"{VAULT} has orphan components.{component}.{secret}")

    # Retired boot-plane app secrets and their old references cannot come back.
    for path in runtime_files(repo):
        rel = path.relative_to(repo)
        if rel == VAULT or rel == COMPONENTS / "host-jobs" / "github-capture":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for name in RETIRED_SECRET_NAMES:
            if re.search(rf"(^|[^A-Za-z0-9_-]){re.escape(name)}\.yaml\b", text):
                bad(f"{rel} still reads /run/homelab/secrets/{name}.yaml")
            if re.search(rf"Secret={re.escape(name)}(,|$)", text, re.MULTILINE) or re.search(
                rf"--secret {re.escape(name)}(,|\s|$)", text
            ):
                bad(f"{rel} still names the pre-Materia Podman secret {name}")
    for rel in (
        Path("units/server/state/rootfs/usr/share/homelab/secrets.manifest"),
        Path("units/secrets/state/index.json"),
    ):
        path = repo / rel
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            for name in RETIRED_SECRET_NAMES:
                if f"{name}.yaml" in text:
                    bad(f"{rel} still names retired app secret {name}.yaml")
    for old in (
        "secrets/apps.json",
        "secrets/agents.json",
        "units/secrets/state/apps.json",
        "units/secrets/state/agents.json",
    ):
        if (repo / old).exists():
            bad(f"{old} is retired; its values live in {VAULT}")

    if problems:
        print(f"materia-vault: {problems} problem(s)", file=sys.stderr)
        return 1
    print(
        f"materia-vault: {len(expected)} component(s), {sum(map(len, expected.values()))} declared secret(s)"
    )
    return 0


def materia_vault_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-tooling materia-vault", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check")
    p_check.add_argument("--repo", default=str(find_checkout_root()))

    args = parser.parse_args(argv)
    return check(Path(args.repo).resolve())


COMMANDS = {"materia-vault": materia_vault_command}
