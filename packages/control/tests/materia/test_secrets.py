"""SOPS vault metadata, component secret scoping and plaintext-env guards."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from homelab.control.inventory.materia_source import (
    BINARY_SUFFIXES,
    OWNER_MIGRATION_SECRETS,
    SECRET_TOKEN,
    component_names,
    environment_assignments,
    load_toml,
    parse_unit_file,
    resource_files,
)
from homelab.control.inventory.vault import parse_vault_metadata
from homelab.control.verify import materia_vault

EXPECTED_SECRETS: dict[str, set[str]] = {
    "agent-config": set(),
    "agent-laptop": {"agent-laptop-coding-password"},
    "agent": {
        "agent-assistant-password",
        "agent-coding-github-token",
        "agent-coding-password",
        "agent-immich-api-key",
        "agent-tinyfish-api-key",
    },
    "backups": set(),
    "beszel": {"beszel-agent-key", "beszel-agent-token"},
    "collectors": set(),
    "gateway": set(),
    "websites": set(),
    "host-jobs": {"host-jobs-github-token"},
    "immich": {"immich-db-password"},
    "navidrome": set(),
    "opdshelf": {"opdshelf-admin-password"},
    "owner-secrets": set(),
    "root-access": {"root-access-password-hash", "root-access-totp-secret"},
    "stremio": set(),
    "syncthing": set(),
    "syncthing-laptop": set(),
    "wallpapers": set(),
    "warpgate": {
        "warpgate-admin-password",
        "warpgate-admin-token",
        "warpgate-encryption-key",
    },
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
    assert metadata.root_keys == ("components", "dotfiles", "hosts", "recovery", "tofu", "sops")
    assert len(metadata.leaf_paths) == 42

    declared = {
        name: tuple(
            sorted(load_toml(state_root / "components" / name / "MANIFEST.toml").get("Secrets", []))
        )
        for name in component_names(state_root)
    }
    expected_vault = {name: secrets for name, secrets in declared.items() if secrets}
    pending = {
        (component, secret)
        for component, secrets in metadata.components.items()
        for secret in secrets
        if secret not in expected_vault.get(component, ())
    }
    assert pending == {
        ("agent", "agent-fastmail-api-token"),
        ("agent", "agent-fastmail-app-password"),
        ("agent", "agent-simplefin-access-url"),
        ("build-cache", "build-cache-db-password"),
        ("build-cache", "build-cache-db-url"),
    }
    assert set(materia_vault.PENDING_VAULT_CLEANUP) == {
        ("components", "agent", "agent-fastmail-api-token"),
        ("components", "agent", "agent-fastmail-app-password"),
        ("components", "agent", "agent-simplefin-access-url"),
        ("components", "build-cache", "build-cache-db-password"),
        ("components", "build-cache", "build-cache-db-url"),
    }
    assert {
        name: remaining
        for name, secrets in metadata.components.items()
        if (remaining := sorted(secret for secret in secrets if (name, secret) not in pending))
    } == {name: sorted(secrets) for name, secrets in declared.items() if secrets}

    tooling_manifests = materia_vault.manifests(repo_root)
    assert {name: sorted(values) for name, values in tooling_manifests.items()} == {
        name: list(secrets) for name, secrets in declared.items()
    }
    tooling_keys = materia_vault.vault_keys(repo_root)
    assert tooling_keys is not None
    assert {
        name: remaining
        for name, values in tooling_keys.items()
        if (remaining := sorted(secret for secret in values if (name, secret) not in pending))
    } == {name: list(secrets) for name, secrets in expected_vault.items()}


CENTRAL_VAULT = """\
components:
    agent:
        agent-immich-api-key: ENC[AES256_GCM,data:a,type:str]
        agent-assistant-password: ENC[AES256_GCM,data:b,type:str]
    beszel:
        beszel-agent-key: ENC[AES256_GCM,data:c,type:str]
dotfiles:
    engine:
        fastmail:
            calendar_app_password: ENC[AES256_GCM,data:d,type:str]
        tinyfish:
            api_key: ENC[AES256_GCM,data:e,type:str]
hosts:
    server:
        r2:
            access_key_id: ENC[AES256_GCM,data:f,type:str]
            secret_access_key: ENC[AES256_GCM,data:g,type:str]
        notifications:
            smortress-deploy: ENC[AES256_GCM,data:h,type:str]
recovery:
    cloudflare:
        r2_access_keys:
            restic_backup_ro:
                access_key_id: ENC[AES256_GCM,data:j,type:str]
tofu:
    cloudflare:
        api_tokens:
            platform_zone_rw: ENC[AES256_GCM,data:i,type:str]
sops:
    age:
        - enc: synthetic
          recipient: synthetic
    version: 3.12.0
"""


def _write_vault(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "vault.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_metadata_parser_accepts_unit_owner_roots_and_returns_all_leaf_paths(
    tmp_path: Path,
) -> None:
    metadata = parse_vault_metadata(_write_vault(tmp_path, CENTRAL_VAULT))

    assert metadata.root_keys == ("components", "dotfiles", "hosts", "recovery", "tofu", "sops")
    assert metadata.components == {
        "agent": ("agent-assistant-password", "agent-immich-api-key"),
        "beszel": ("beszel-agent-key",),
    }
    assert metadata.unencrypted_paths == ()
    assert metadata.leaf_paths == (
        ("components", "agent", "agent-immich-api-key"),
        ("components", "agent", "agent-assistant-password"),
        ("components", "beszel", "beszel-agent-key"),
        ("dotfiles", "engine", "fastmail", "calendar_app_password"),
        ("dotfiles", "engine", "tinyfish", "api_key"),
        ("hosts", "server", "r2", "access_key_id"),
        ("hosts", "server", "r2", "secret_access_key"),
        ("hosts", "server", "notifications", "smortress-deploy"),
        ("recovery", "cloudflare", "r2_access_keys", "restic_backup_ro", "access_key_id"),
        ("tofu", "cloudflare", "api_tokens", "platform_zone_rw"),
    )


@pytest.mark.parametrize(
    ("root", "path", "replacement"),
    [
        ("dotfiles", ("dotfiles", "engine", "tinyfish", "api_key"), "plaintext-dotfile"),
        (
            "hosts",
            ("hosts", "server", "r2", "secret_access_key"),
            "plaintext-host-secret",
        ),
        (
            "tofu",
            ("tofu", "cloudflare", "api_tokens", "platform_zone_rw"),
            "plaintext-tofu-token",
        ),
        (
            "recovery",
            ("recovery", "cloudflare", "r2_access_keys", "restic_backup_ro", "access_key_id"),
            "plaintext-recovery-key",
        ),
    ],
)
def test_metadata_parser_reports_a_plaintext_leaf_in_each_unit_owner_root(
    tmp_path: Path, root: str, path: tuple[str, ...], replacement: str
) -> None:
    text = CENTRAL_VAULT
    old = {
        "dotfiles": "api_key: ENC[AES256_GCM,data:e,type:str]",
        "hosts": "secret_access_key: ENC[AES256_GCM,data:g,type:str]",
        "tofu": "platform_zone_rw: ENC[AES256_GCM,data:i,type:str]",
        "recovery": "access_key_id: ENC[AES256_GCM,data:j,type:str]",
    }[root]
    new = old.split(":", 1)[0] + f": {replacement}"
    metadata = parse_vault_metadata(_write_vault(tmp_path, text.replace(old, new)))

    assert metadata.unencrypted_paths == (path,)
    assert path in metadata.leaf_paths


def test_metadata_parser_preserves_out_of_order_roots(tmp_path: Path) -> None:
    metadata = parse_vault_metadata(
        _write_vault(
            tmp_path,
            """\
sops:
    version: 3.12.0
tofu:
    cloudflare:
        api_tokens:
            platform_zone_rw: ENC[AES256_GCM,data:a,type:str]
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:b,type:str]
""",
        )
    )

    assert metadata.root_keys == ("sops", "tofu", "components")
    assert metadata.components == {"demo": ("demo-secret",)}
    assert metadata.leaf_paths == (
        ("tofu", "cloudflare", "api_tokens", "platform_zone_rw"),
        ("components", "demo", "demo-secret"),
    )


def test_metadata_parser_accepts_quoted_keys_and_quoted_ciphertext(tmp_path: Path) -> None:
    metadata = parse_vault_metadata(
        _write_vault(
            tmp_path,
            """\
"components":
    'demo':
        "demo-secret": "ENC[AES256_GCM,data:a,type:str]"
'hosts':
    "server":
        r2:
            access_key_id: ENC[AES256_GCM,data:b,type:str]
""",
        )
    )

    assert metadata.root_keys == ("components", "hosts")
    assert metadata.components == {"demo": ("demo-secret",)}
    assert metadata.unencrypted_paths == ()
    assert ("hosts", "server", "r2", "access_key_id") in metadata.leaf_paths


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:a,type:str]
    demo:
        other: ENC[AES256_GCM,data:b,type:str]
sops:
    version: 3.12.0
""",
            "duplicate key components.demo",
        ),
        (
            """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:a,type:str]
hosts:
    server:
        r2: ENC[AES256_GCM,data:a,type:str]
        r2: ENC[AES256_GCM,data:b,type:str]
sops:
    version: 3.12.0
""",
            "duplicate key hosts.server.r2",
        ),
        (
            """\
components:
    demo:
        demo-secret: ENC[AES256_GCM,data:a,type:str]
hosts:
    server:
        r2:
            access_key_id: ENC[AES256_GCM,data:a,type:str]
              nested: ENC[AES256_GCM,data:b,type:str]
sops:
    version: 3.12.0
""",
            "expected indentation",
        ),
        (
            """\
components:
    demo: ENC[AES256_GCM,data:a,type:str]
sops:
    version: 3.12.0
""",
            "component secrets must be",
        ),
        (
            """\
components:
    demo:
sops:
    version: 3.12.0
""",
            "empty mapping at components.demo",
        ),
    ],
)
def test_metadata_parser_rejects_malformed_structure_without_leaking_values(
    tmp_path: Path, body: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message) as raised:
        parse_vault_metadata(_write_vault(tmp_path, body))
    assert "ENC[" not in str(raised.value)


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

    gated = {
        f"materia-{secret}": owner
        for owner, secrets in OWNER_MIGRATION_SECRETS.items()
        for secret in secrets
    }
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
        for secret in OWNER_MIGRATION_SECRETS.get(name, ()):
            if f"materia-{secret}" not in tokens:
                errors.append(
                    f"{name}: owner-migration gated secret {secret!r} has no prepared consumer"
                )
            if secret in secrets:
                errors.append(
                    f"{name}: owner-migration gated secret {secret!r} must not be declared "
                    "before its vault leaf is encrypted"
                )
        for token, relative in sorted(tokens.items()):
            if token in declared_tokens:
                continue
            if gated.get(token) == name:
                continue
            other = [
                owner
                for owner, owner_secrets in declarations.items()
                if owner != name and token in {f"materia-{secret}" for secret in owner_secrets}
            ]
            if other:
                errors.append(f"{name}/{relative}: consumes {token} declared by {', '.join(other)}")
            elif token in gated:
                errors.append(
                    f"{name}/{relative}: consumes {token} owner-migration gated by {gated[token]}"
                )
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
    gated = {
        f"materia-{secret}": owner
        for owner, secrets in OWNER_MIGRATION_SECRETS.items()
        for secret in secrets
    }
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
                if token not in declared and gated.get(token) != name:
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
