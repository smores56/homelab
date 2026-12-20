"""SOPS vault metadata, component secret scoping and plaintext-env guards."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.materia.source import (
    BINARY_SUFFIXES,
    SECRET_TOKEN,
    component_names,
    environment_assignments,
    load_toml,
    parse_unit_file,
    resource_files,
)
from homelab.materia.vault import parse_vault_metadata
from homelab.tooling import materia_vault

EXPECTED_SECRETS: dict[str, set[str]] = {
    "agent": {
        "agent-immich-api-key",
        "agent-thundermail-app-password",
        "agent-ui-assistant-password",
        "simplefin-access-url",
        "tinyfish-api-key",
    },
    "beszel": {"beszel-agent-key", "beszel-agent-token"},
    "build-cache": {"build-cache-db-password", "build-cache-database-url"},
    "gateway": set(),
    "host-jobs": {"agent-github-token"},
    "immich": {"immich-db-password"},
    "navidrome": set(),
    "opdshelf": {"opdshelf-admin-password"},
    "syncthing": set(),
    "zot": set(),
}
SENSITIVE_ENV_NAME = re.compile(
    r"(PASSWORD|PASSWD|SECRET|TOKEN|API_KEY|ACCESS_URL|DATABASE_URL|PRIVATE_KEY|CREDENTIAL)",
    re.IGNORECASE,
)


def test_vault_metadata_matches_component_manifests_without_decrypting(
    repo_root: Path, state_root: Path
) -> None:
    vault_path = state_root / "secrets" / "vault.yml"
    metadata = parse_vault_metadata(vault_path)
    assert metadata.unencrypted_paths == ()
    assert metadata.root_keys == ("components", "sops")

    declared = {
        name: tuple(
            sorted(load_toml(state_root / "components" / name / "MANIFEST.toml").get("Secrets", []))
        )
        for name in component_names(state_root)
    }
    expected_vault = {name: secrets for name, secrets in declared.items() if secrets}
    assert metadata.components == expected_vault

    tooling_manifests = materia_vault.manifests(repo_root)
    assert {name: sorted(values) for name, values in tooling_manifests.items()} == {
        name: list(secrets) for name, secrets in declared.items()
    }
    tooling_keys = materia_vault.vault_keys(repo_root)
    assert tooling_keys is not None
    assert {name: sorted(values) for name, values in tooling_keys.items()} == {
        name: list(secrets) for name, secrets in expected_vault.items()
    }


def test_component_secret_declarations_match_expected_secret_sets(state_root: Path) -> None:
    actual = {
        name: set(load_toml(state_root / "components" / name / "MANIFEST.toml").get("Secrets", []))
        for name in component_names(state_root)
    }
    assert actual == EXPECTED_SECRETS


def test_declared_secrets_are_consumed_only_inside_their_owning_component(
    state_root: Path,
) -> None:
    components_dir = state_root / "components"
    names = component_names(state_root)
    declarations: dict[str, list[str]] = {}
    for name in names:
        data = load_toml(components_dir / name / "MANIFEST.toml")
        declarations[name] = list(data.get("Secrets", []))

    errors: list[str] = []
    owners: dict[str, list[str]] = {}
    for name, secrets in declarations.items():
        for secret in secrets:
            owners.setdefault(secret, []).append(name)
    for secret, declared_by in sorted(owners.items()):
        if len(declared_by) > 1:
            errors.append(f"secret {secret!r} is declared by multiple components: {declared_by}")

    for name, secrets in declarations.items():
        component_dir = components_dir / name
        tokens: dict[str, str] = {}
        for relative in resource_files(component_dir):
            path = component_dir / relative
            if path.suffix in BINARY_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for token in SECRET_TOKEN.findall(text):
                tokens.setdefault(token, relative)
        declared_tokens = {f"materia-{secret}" for secret in secrets}
        for secret in secrets:
            token = f"materia-{secret}"
            if token not in tokens:
                errors.append(
                    f"{name}: declares secret {secret!r} but no component resource consumes {token}"
                )
        for token, relative in sorted(tokens.items()):
            if token in declared_tokens:
                continue
            other = [
                owner
                for owner, owner_secrets in declarations.items()
                if owner != name and token in {f"materia-{secret}" for secret in owner_secrets}
            ]
            if other:
                errors.append(f"{name}/{relative}: consumes {token} declared by {', '.join(other)}")
            else:
                errors.append(
                    f"{name}/{relative}: consumes undeclared Materia secret token {token}"
                )

    assert errors == [], "\n".join(errors)


def test_podman_secret_container_references_are_declared_in_the_owner(
    state_root: Path,
) -> None:
    errors: list[str] = []
    components_dir = state_root / "components"
    for name in component_names(state_root):
        component_dir = components_dir / name
        manifest = load_toml(component_dir / "MANIFEST.toml")
        declared = {f"materia-{secret}" for secret in manifest.get("Secrets", [])}
        for relative in resource_files(component_dir):
            if not relative.endswith(".container"):
                continue
            unit = parse_unit_file(component_dir / relative)
            for spec in unit.values("Container", "Secret"):
                token = spec.split(",", 1)[0].strip()
                if token not in declared:
                    errors.append(
                        f"{name}/{relative}: Podman Secret={token} is not declared by {name}"
                    )
                fields = dict(part.split("=", 1) for part in spec.split(",")[1:] if "=" in part)
                if fields.get("type") not in {"mount", "env"}:
                    errors.append(
                        f"{name}/{relative}: Podman Secret={token} must use mount or env type"
                    )
    assert errors == [], "\n".join(errors)


def test_no_plaintext_secret_env_files_or_values_reach_native_resources(
    state_root: Path,
) -> None:
    errors: list[str] = []
    components_dir = state_root / "components"
    for name in component_names(state_root):
        component_dir = components_dir / name
        for relative in resource_files(component_dir):
            path = component_dir / relative
            if path.name.endswith((".env", ".secret")):
                errors.append(f"{name}/{relative}: plaintext secret file in native state")
            if path.suffix in BINARY_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "EnvironmentFile=" in text:
                errors.append(f"{name}/{relative}: EnvironmentFile= is not allowed")
            if "postgres://" in text:
                errors.append(
                    f"{name}/{relative}: inline postgres:// connection URL is not allowed"
                )
            if path.suffix in {".container", ".service", ".network", ".timer"}:
                unit = parse_unit_file(path)
                for section in unit.sections:
                    if unit.has_key(section, "EnvironmentFile"):
                        errors.append(
                            f"{name}/{relative}: [{section}] EnvironmentFile is not allowed"
                        )
                    for raw_environment in unit.values(section, "Environment"):
                        for key, value in environment_assignments(raw_environment).items():
                            if not SENSITIVE_ENV_NAME.search(key):
                                continue
                            allowed = value.startswith("/run/secrets/") or value.startswith(
                                ("$", "${")
                            )
                            if not allowed:
                                errors.append(
                                    f"{name}/{relative}: sensitive environment {key} "
                                    "must reference a /run/secrets path or variable"
                                )
    assert errors == [], "\n".join(errors)
