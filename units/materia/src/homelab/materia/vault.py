"""Metadata-only parsing of the SOPS-encrypted Materia component vault.

Only component and secret names and whether each leaf is SOPS ciphertext are
returned. Ciphertext and plaintext values are never stored or reported.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VaultMetadata:
    root_keys: tuple[str, ...]
    components: dict[str, tuple[str, ...]]
    unencrypted_paths: tuple[tuple[str, str], ...]


def _is_sops_ciphertext(value: str) -> bool:
    return value.startswith("ENC[") and value.endswith("]") and ",data:" in value


def _unquote_key(raw: str) -> str:
    key = raw.strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in {'"', "'"}:
        return key[1:-1]
    return key


def parse_vault_metadata(path: Path) -> VaultMetadata:
    root_keys: list[str] = []
    components: dict[str, list[str]] = {}
    unencrypted: list[tuple[str, str]] = []
    in_components = False
    component_indent: int | None = None
    current_component: str | None = None
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if indent == 0:
            key, separator, _rest = stripped.partition(":")
            if not separator:
                raise ValueError(f"{path}:{line_number}: expected a mapping key")
            name = _unquote_key(key)
            root_keys.append(name)
            in_components = name == "components"
            component_indent = None
            current_component = None
            continue
        if not in_components:
            continue
        key, separator, rest = stripped.partition(":")
        if not separator:
            raise ValueError(f"{path}:{line_number}: expected a mapping entry")
        if component_indent is None:
            component_indent = indent
        if indent == component_indent:
            if rest.strip():
                raise ValueError(f"{path}:{line_number}: expected a component map")
            current_component = _unquote_key(key)
            components.setdefault(current_component, [])
            continue
        if indent > component_indent and current_component is not None:
            secret = _unquote_key(key)
            value = rest.strip().strip("\"'")
            if _is_sops_ciphertext(value):
                components[current_component].append(secret)
            else:
                unencrypted.append((current_component, secret))
            continue
        raise ValueError(f"{path}:{line_number}: unexpected vault structure")
    return VaultMetadata(
        root_keys=tuple(root_keys),
        components={component: tuple(sorted(keys)) for component, keys in components.items()},
        unencrypted_paths=tuple(unencrypted),
    )
