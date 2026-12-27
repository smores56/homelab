"""Read the one image catalog at `images/catalog.toml`.

The application Quadlet table, the publish planner's rows, the state digest
rewriter and the built-image helpers all read this declaration. A built row's
runtime reference is `ghcr.io/smores56/homelab/<name>:latest`; a third-party row
names its exact upstream reference, with a version tag as the deliberate hold.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any


def _catalog_path() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "images" / "catalog.toml"
        if candidate.is_file():
            return candidate
    cwd = Path.cwd().resolve()
    for parent in (cwd, *cwd.parents):
        candidate = parent / "images" / "catalog.toml"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("images/catalog.toml not found")


def _load() -> dict[str, Any]:
    return tomllib.loads(_catalog_path().read_text(encoding="utf-8"))


_DATA = _load()
APP_REPO: str = _DATA["app_repo"]
_PUBLISH_PLAN_ORDER: tuple[str, ...] = tuple(_DATA.get("publish_plan_order", ()))
_ROWS = _DATA.get("images", [])


def _row_tuple(row: dict[str, Any]) -> str:
    name = row["name"]
    if "built" in row:
        return f"{name}|built:{row['built']}"
    return f"{name}|{row['upstream']}"


APP_IMAGES: tuple[str, ...] = tuple(_row_tuple(row) for row in _ROWS if row.get("plane") == "app")
INFRA_IMAGES: tuple[str, ...] = tuple(
    _row_tuple(row) for row in _ROWS if row.get("plane") == "infra"
)
PUBLISH_PLAN_ORDER: tuple[str, ...] = _PUBLISH_PLAN_ORDER
DERIVES_FROM: dict[str, str] = {
    row["name"]: row["derives_from"] for row in _ROWS if "derives_from" in row
}


def image_rows() -> tuple[str, ...]:
    return APP_IMAGES + INFRA_IMAGES


def _rows(rows: tuple[str, ...]) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for row in rows:
        name, _, upstream = row.partition("|")
        if name:
            parsed.append((name, upstream))
    return parsed


def app_image_names() -> list[str]:
    return [name for name, _ in _rows(APP_IMAGES)]


def image_names() -> list[str]:
    return [name for name, _ in _rows(image_rows())]


def app_image_upstream(name: str) -> str | None:
    for row_name, upstream in _rows(image_rows()):
        if row_name == name:
            return upstream
    return None


def app_image_ref(name: str) -> str | None:
    upstream = app_image_upstream(name)
    if upstream is None:
        return None
    if upstream.startswith("built:"):
        return f"{APP_REPO}/{name}:latest"
    return upstream


def app_image_built(name: str) -> str | None:
    upstream = app_image_upstream(name)
    if upstream is None or not upstream.startswith("built:"):
        return None
    return upstream.removeprefix("built:")


BUILT_DIGEST_REF = re.compile(r"@sha256:[0-9a-f]{64}$")


def app_image_matches(ref: str) -> bool:
    for name in image_names():
        if app_image_ref(name) == ref:
            return True
        if app_image_built(name) is not None and BUILT_DIGEST_REF.search(ref):
            if ref.startswith(f"{APP_REPO}/{name}@"):
                return True
    return False


def built_dockerfile(name: str) -> str:
    built = app_image_built(name)
    if built is None:
        raise KeyError(name)
    return built
