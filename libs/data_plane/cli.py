"""Command-line surface for the portable data-plane libraries.

Two offline commands: validate a source catalog, and render a normalized
operation with the hash the approval binds to. Both read a local fixture and
print to stdout; nothing here reaches a host, a network or a repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from .confirmation import NormalizedOperation, operation_hash, render
from .errors import DataPlaneError
from .model import (
    Authority,
    Capability,
    EffectClass,
    FidelityLimit,
    FieldAuthority,
    SourceContract,
    Visibility,
    validate_many,
)


def _load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _as_list(value: Any, key: str) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, Mapping) and isinstance(value.get(key), list):
        return list(value[key])
    raise DataPlaneError(f"expected a list or a mapping with {key!r}")


def _source(raw: Mapping[str, Any]) -> SourceContract:
    return SourceContract(
        source_id=str(raw["source_id"]),
        visibility=Visibility(str(raw["visibility"])),
        version=int(raw.get("version", 1)),
        recovery_group=str(raw["recovery_group"]),
        stable_id_fields=tuple(str(item) for item in raw.get("stable_id_fields", ())),
        capabilities=tuple(
            Capability(
                name=str(item["name"]),
                effect=EffectClass(str(item["effect"])),
                requires_confirmation=bool(item.get("requires_confirmation", False)),
                reversible=bool(item.get("reversible", True)),
                description=str(item.get("description", "")),
            )
            for item in raw.get("capabilities", ())
        ),
        authority=tuple(
            FieldAuthority(
                field=str(item["field"]),
                authority=Authority(str(item["authority"])),
                exportable=bool(item.get("exportable", True)),
                note=str(item.get("note", "")),
            )
            for item in raw.get("authority", ())
        ),
        revision_field=raw.get("revision_field"),
        tombstone_field=raw.get("tombstone_field"),
        attachment_hash_fields=tuple(
            str(item) for item in raw.get("attachment_hash_fields", ())
        ),
        fidelity_limits=tuple(
            FidelityLimit(field=str(item["field"]), reason=str(item["reason"]))
            for item in raw.get("fidelity_limits", ())
        ),
        epoch=int(raw.get("epoch", 1)),
        notes=str(raw.get("notes", "")),
    )


def _cmd_validate_catalog(args: argparse.Namespace) -> int:
    contracts = validate_many(
        _source(raw) for raw in _as_list(_load_json(args.path), "sources")
    )
    print(
        json.dumps(
            {"sources": len(contracts), "ids": [item.source_id for item in contracts]}
        )
    )
    return 0


def _cmd_render_confirmation(args: argparse.Namespace) -> int:
    operation = NormalizedOperation.from_normalized(_load_json(args.path))
    print(f"hash: {operation_hash(operation)}")
    print(render(operation))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="data_plane", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    catalog = sub.add_parser("validate-catalog", help="validate source contracts")
    catalog.add_argument("path")
    catalog.set_defaults(handler=_cmd_validate_catalog)

    confirmation = sub.add_parser(
        "render-confirmation", help="hash and render a normalized operation"
    )
    confirmation.add_argument("path")
    confirmation.set_defaults(handler=_cmd_render_confirmation)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except DataPlaneError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
