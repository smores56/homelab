"""Check the Materia SOPS vault's isolation.

`check` is keyless. When the vault is present it proves the vault's component
keys match the component manifests, every declared secret has a consumer inside
its own component, no runtime resource outside the component names it, every
non-`sops` leaf in the central vault is ciphertext, and no retired boot-plane
or pre-Materia secret reference remains. A checkout without it reports what is
missing rather than pretending the vault is valid.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .secrets import find_checkout_root

VAULT = Path("secrets/vault.yml")
COMPONENTS = Path("components")
VAULT_ROOTS = ("components", "dotfiles", "hosts", "recovery", "tofu")
SOPS_ROOT = "sops"
ALLOWED_ROOT_KEYS = (*VAULT_ROOTS, SOPS_ROOT)
# Existing tracked leaves retired by the rootful-agent/owner-secrets branch but
# impossible to delete or rename without decrypting and re-encrypting the whole
# vault with the admin age identity. They stay tracked untouched until that
# owner/operator SOPS migration; no manifest may declare them.
PENDING_VAULT_CLEANUP: dict[tuple[str, str, str], str] = {
    ("components", "agent", "agent-fastmail-api-token"): (
        "retired Fastmail JMAP token; remove when the owner re-encrypts the vault"
    ),
    ("components", "agent", "agent-fastmail-app-password"): (
        "replaced by agent-fastmail-mail-password; remove when the owner re-encrypts the vault"
    ),
    ("components", "agent", "agent-simplefin-access-url"): (
        "moved to collectors-simplefin-access-url; remove when the owner re-encrypts the vault"
    ),
    ("components", "build-cache", "build-cache-db-password"): (
        "retired build-cache component; remove when the owner re-encrypts the vault"
    ),
    ("components", "build-cache", "build-cache-db-url"): (
        "retired build-cache component; remove when the owner re-encrypts the vault"
    ),
}

RETIRED_SECRET_NAMES = (
    "immich-db-password",
    "opdshelf-admin-password",
    "beszel-agent-key",
    "beszel-agent-token",
    "agent-immich-api-key",
    "agent-fastmail-api-token",
    "agent-fastmail-app-password",
    "agent-thundermail-app-password",
    "agent-ui-assistant-password",
    "agent-assistant-password",
    "simplefin-access-url",
    "agent-simplefin-access-url",
    "tinyfish-api-key",
    "agent-tinyfish-api-key",
    "agent-github-token",
    "host-jobs-github-token",
    "build-cache-database-url",
    "build-cache-db-url",
)
RUNTIME_ROOTS = (
    Path("components"),
    Path("units/hosts/server/state"),
    Path("units/hosts/server/state/rootfs"),
    Path("units/hosts/server/state/scripts"),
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
    ".toml",
    ".yaml",
    ".yml",
    ".nft",
}


@dataclass(frozen=True)
class VaultScan:
    root_keys: tuple[str, ...]
    component_keys: dict[str, tuple[str, ...]]
    leaf_paths: tuple[tuple[str, ...], ...]
    unencrypted_paths: tuple[tuple[str, ...], ...]


@dataclass
class _MappingFrame:
    key_indent: int
    path: tuple[str, ...]
    child_indent: int | None = None
    seen: set[str] = field(default_factory=set)


def _is_sops_ciphertext(value: str) -> bool:
    return value.startswith("ENC[") and value.endswith("]") and ",data:" in value


def _split_key_value(text: str) -> tuple[str, str]:
    if text.startswith(('"', "'")):
        quote = text[0]
        escaped = False
        for index in range(1, len(text)):
            char = text[index]
            if quote == '"' and char == "\\" and not escaped:
                escaped = True
                continue
            if char == quote and not escaped:
                remainder = text[index + 1 :].lstrip()
                if not remainder.startswith(":"):
                    raise ValueError("expected a mapping key")
                return text[1:index], remainder[1:].strip()
            escaped = False
        raise ValueError("unterminated quoted key")
    key, separator, rest = text.partition(":")
    if not separator or not key.strip():
        raise ValueError("expected a mapping key")
    return key.strip(), rest.strip()


def _unquote_scalar(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def scan_vault(path: Path) -> VaultScan:
    root_keys: list[str] = []
    components: dict[str, list[str]] = {}
    leaf_paths: list[tuple[str, ...]] = []
    unencrypted: list[tuple[str, ...]] = []
    frames: list[_MappingFrame] = []
    root_seen: set[str] = set()
    skipping_sops = False

    def fail(line_number: int, message: str) -> ValueError:
        return ValueError(f"{path}:{line_number}: {message}")

    def close_frame(frame: _MappingFrame, line_number: int) -> None:
        if frame.child_indent is None:
            raise fail(line_number, f"empty mapping at {'.'.join(frame.path)}")

    lines = path.read_text(encoding="utf-8").splitlines()
    for line_number, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))]
        if "\t" in leading:
            raise fail(line_number, "tabs are not valid indentation")
        indent = len(leading)
        if skipping_sops and indent > 0:
            continue
        if indent == 0:
            for frame in frames:
                close_frame(frame, line_number)
            skipping_sops = False
            try:
                raw_key, rest = _split_key_value(stripped)
            except ValueError as exc:
                raise fail(line_number, str(exc)) from None
            name = _unquote_scalar(raw_key)
            if not name:
                raise fail(line_number, "expected a mapping key")
            if name in root_seen:
                raise fail(line_number, f"duplicate root key {name}")
            if rest:
                raise fail(line_number, f"top-level root {name} must be a mapping")
            root_seen.add(name)
            root_keys.append(name)
            if name == SOPS_ROOT:
                frames = []
                skipping_sops = True
            else:
                frames = [_MappingFrame(key_indent=0, path=(name,))]
            continue

        if skipping_sops:
            continue
        if not frames:
            raise fail(line_number, "indented content has no root mapping")
        while frames and indent <= frames[-1].key_indent:
            close_frame(frames.pop(), line_number)
        if not frames:
            raise fail(line_number, "indented content has no parent mapping")

        parent = frames[-1]
        if parent.child_indent is None:
            parent.child_indent = indent
        elif indent != parent.child_indent:
            raise fail(
                line_number,
                f"expected indentation {parent.child_indent} under {'.'.join(parent.path)}",
            )
        try:
            raw_key, rest = _split_key_value(stripped)
        except ValueError as exc:
            raise fail(line_number, str(exc)) from None
        key = _unquote_scalar(raw_key)
        if not key:
            raise fail(line_number, "expected a mapping key")
        if key in parent.seen:
            raise fail(line_number, f"duplicate key {'.'.join((*parent.path, key))}")
        parent.seen.add(key)
        child_path = (*parent.path, key)

        if not rest:
            frames.append(_MappingFrame(key_indent=indent, path=child_path))
            continue

        value = _unquote_scalar(rest)
        if child_path[0] == "components" and len(child_path) != 3:
            raise fail(line_number, "component secrets must be components.<component>.<secret>")
        leaf_paths.append(child_path)
        if _is_sops_ciphertext(value):
            if child_path[0] == "components":
                components.setdefault(child_path[1], []).append(child_path[2])
        else:
            unencrypted.append(child_path)

    for frame in frames:
        close_frame(frame, len(lines))
    return VaultScan(
        root_keys=tuple(root_keys),
        component_keys={component: tuple(sorted(keys)) for component, keys in components.items()},
        leaf_paths=tuple(leaf_paths),
        unencrypted_paths=tuple(unencrypted),
    )


def manifests(repo: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for manifest in sorted((repo / COMPONENTS).glob("*/component.toml")):
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        secrets = list(data.get("Secrets", []))
        found[manifest.parent.name] = secrets
    return found


def vault_keys(repo: Path) -> dict[str, list[str]] | None:
    path = repo / VAULT
    if not path.exists():
        return None
    return {component: list(keys) for component, keys in scan_vault(path).component_keys.items()}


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
        component_files = sorted(
            path
            for path in (repo / COMPONENTS / component).rglob("*")
            if path.is_file()
            and path.name != "component.toml"
            and "specs" not in path.relative_to(repo / COMPONENTS / component).parts
        )
        for secret in secrets:
            token = f"materia-{secret}"
            if not any(
                token in path.read_text(encoding="utf-8", errors="replace")
                for path in component_files
            ):
                bad(f"{component} declares {secret} but no component resource consumes {token}")
            for path in runtime_files(repo):
                rel = path.relative_to(repo)
                owner = (
                    rel.parts[1]
                    if rel.parts[:1] == ("components",) and len(rel.parts) >= 3
                    else None
                )
                if owner == component or path.name == "component.toml":
                    continue
                if token in path.read_text(encoding="utf-8", errors="replace"):
                    bad(f"{rel} outside {component} references {token}")

    # The empty expected secret set is still checked against the component files.
    path = repo / VAULT
    if not path.exists():
        print(
            f"materia-vault: warning: {VAULT} is absent (operator migration has not run); "
            "component keys and consumers were checked",
            file=sys.stderr,
        )
    else:
        try:
            scan = scan_vault(path)
        except ValueError as exc:
            bad(str(exc))
            scan = None
        if scan is not None:
            for root in scan.root_keys:
                if root not in ALLOWED_ROOT_KEYS:
                    bad(f"{VAULT} has unexpected root {root}")
            for leaf in scan.unencrypted_paths:
                bad(f"{VAULT} has unencrypted leaf {'.'.join(leaf)}")
            for component in sorted(set(scan.component_keys) | set(expected)):
                have = set(scan.component_keys.get(component, ()))
                want = expected.get(component, set())
                for secret in sorted(want - have):
                    bad(f"{VAULT} has no components.{component}.{secret}")
                for secret in sorted(have - want):
                    if ("components", component, secret) in PENDING_VAULT_CLEANUP:
                        continue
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
        Path("units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"),
        Path("secrets/index.json"),
    ):
        path = repo / rel
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            for name in RETIRED_SECRET_NAMES:
                if f"{name}.yaml" in text:
                    bad(f"{rel} still names retired app secret {name}.yaml")
    for old in (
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
