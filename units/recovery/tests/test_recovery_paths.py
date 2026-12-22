"""The recovery reader's documented service namespace is the layout's, not a copy."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.boot_helper.storage import StorageTable
from homelab.recovery.snapshots import LEGACY_LIVE_PATHS, view_path

DIRECTORY_ROW = re.compile(r"^\| service \| snapshot paths \| live paths \|$")


def declared_services(table: StorageTable) -> tuple[str, ...]:
    services = table.array_table("services")
    assert services is not None
    return services


def service_rows(document: str) -> list[tuple[str, list[str], list[str]]]:
    lines = document.splitlines()
    start = next(index for index, line in enumerate(lines) if DIRECTORY_ROW.match(line))
    rows: list[tuple[str, list[str], list[str]]] = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        service = cells[0].strip("` ")
        paths = [item.strip() for item in cells[1].replace("`", "").split(",")]
        lives = [item.strip() for item in cells[2].replace("`", "").split(",")]
        rows.append((service, paths, lives))
    return rows


def test_the_reader_documents_every_service_and_both_namespaces_the_layout_declares(
    repo_root: Path,
) -> None:
    table = StorageTable.from_env()
    document = (repo_root / "units/recovery/README.md").read_text(encoding="utf-8")
    assert table.array_table("lifecycle_snapshot_roots") == (
        "/raw:/var/srv",
        "/state:/var/lib/state",
    )

    rows = service_rows(document)
    assert rows
    seen: list[str] = []
    for service, paths, lives in rows:
        expected_paths = list(table.service_paths_for(service))
        assert paths == expected_paths, f"snapshot paths for {service}"
        expected_lives = [table.snapshot_path_live(path) for path in expected_paths]
        assert lives == expected_lives, f"live paths for {service}"
        seen.append(service)
    assert seen == list(declared_services(table))


def test_every_documented_raw_and_state_path_is_a_declared_service_path(repo_root: Path) -> None:
    table = StorageTable.from_env()
    declared = {
        path for service in declared_services(table) for path in table.service_paths_for(service)
    }
    for relative in ("units/recovery/README.md", "docs/recovery-kit.md"):
        document = (repo_root / relative).read_text(encoding="utf-8")
        for match in sorted(set(re.findall(r"`(/(?:raw|state)/[^`]*)`", document))):
            # A placeholder names the shape, not a path.
            if "<" in match or "..." in match:
                continue
            assert any(match == path or match.startswith(f"{path}/") for path in declared), (
                f"{relative} names {match}, which no service path declares"
            )


def test_every_legacy_mapping_target_belongs_to_a_declared_service_path() -> None:
    table = StorageTable.from_env()
    declared = {
        path for service in declared_services(table) for path in table.service_paths_for(service)
    }
    for target in sorted(set(LEGACY_LIVE_PATHS.values())):
        assert any(target == path or target.startswith(f"{path}/") for path in declared), (
            f"the reader maps to {target}, which no service path declares"
        )


def test_the_documented_legacy_mapping_is_the_readers_mapping(repo_root: Path) -> None:
    text = (repo_root / "units/recovery/README.md").read_text(encoding="utf-8")
    header = "| legacy snapshot path | view path |"
    assert header in text, "units/recovery/README.md has no legacy mapping table"
    rows: list[tuple[str, str]] = []
    for line in text[text.index(header) :].splitlines()[2:]:
        if not line.startswith("|"):
            break
        old, new = (cell.strip().strip("`") for cell in line.strip("|").split("|"))
        mapped = view_path(old)
        assert mapped == new, f"{old}: the reader maps {mapped}, the document says {new}"
        rows.append((old, new))
    assert len(rows) == 22, f"documented {len(rows)} legacy rows, expected 22"
