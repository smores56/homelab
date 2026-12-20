"""Metadata-only parsing of the SOPS-encrypted central secrets vault.

Only key names, component and secret names, leaf paths, and whether each leaf
is SOPS ciphertext are returned. Ciphertext and plaintext values are never
stored or reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class VaultMetadata:
    root_keys: tuple[str, ...]
    components: dict[str, tuple[str, ...]]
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
    """Split a YAML mapping line into its key and inline value.

    Quoted keys may contain colons; plain keys end at the first colon. Values
    are returned verbatim (stripped of one pair of surrounding quotes only at
    the caller) so callers can classify ciphertext without retaining them.
    """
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


def parse_vault_metadata(path: Path) -> VaultMetadata:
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

    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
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
            if name == "sops":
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
        close_frame(frame, len(path.read_text(encoding="utf-8").splitlines()))
    return VaultMetadata(
        root_keys=tuple(root_keys),
        components={component: tuple(sorted(keys)) for component, keys in components.items()},
        leaf_paths=tuple(leaf_paths),
        unencrypted_paths=tuple(unencrypted),
    )
