"""Guard the new named-source workspace and mise configuration.

The root uv workspace, mise config roots and root test source contract are
hand-maintained in PR4; PR5 replaces them with one generated workspace model
and a drift check. This guard holds the PR4 declarations to the named layout
and fails closed on stale group/unit configuration.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

EXPECTED_MEMBERS = ["packages/*", "hosts/*", "images/*", "dotfiles/*"]
EXPECTED_EXCLUDES = {
    "hosts/shared",
    "images/ffsclient",
    "images/github-capture",
    "dotfiles/profiles",
    "dotfiles/targets",
}
EXPECTED_CONFIG_ROOTS = ["packages/*", "images/*", "hosts/*", "dotfiles/*"]
EXPECTED_TEST_SOURCES = [
    "src/**",
    "tests/**",
    "state/**",
    "image/**",
    "boot/**",
    "layers/**",
    "host.toml",
    "pyproject.toml",
    "mise.toml",
    "@group:workspace",
    "@group:test_config",
    "^src/**",
    "^tests/fixtures/**",
    "^state/**",
    "^image/**",
    "^boot/**",
    "^layers/**",
    "^host.toml",
    "^pyproject.toml",
    "@group:extras",
    "!@gitignore",
]
GROUP_CONFIGS = (
    "packages/mise.toml",
    "hosts/mise.toml",
    "images/mise.toml",
    "dotfiles/mise.toml",
)
SOURCE_CONFIGS = (
    "packages/boot/mise.toml",
    "packages/control/mise.toml",
    "packages/proxy/mise.toml",
    "packages/sdlc/mise.toml",
    "packages/testing/mise.toml",
    "hosts/server/mise.toml",
    "hosts/edge/mise.toml",
    "hosts/laptop/mise.toml",
    "hosts/tang/mise.toml",
    "images/recovery/mise.toml",
    "dotfiles/engine/mise.toml",
)


def _load(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_root_workspace_and_mise_contract(repo_root: Path) -> None:
    pyproject = _load(repo_root / "pyproject.toml")
    workspace = pyproject["tool"]["uv"]["workspace"]
    assert workspace["members"] == EXPECTED_MEMBERS
    assert set(workspace["exclude"]) == EXPECTED_EXCLUDES
    assert "units/*" not in workspace["members"]

    mise = _load(repo_root / "mise.toml")
    assert mise["monorepo"]["config_roots"] == EXPECTED_CONFIG_ROOTS
    task_config = mise["task_config"]
    assert task_config["cascade"] is True
    assert task_config["input_groups"] == {
        "workspace": ["pyproject.toml", "uv.lock"],
        "test_config": [
            "mise.toml",
            "packages/mise.toml",
            "images/mise.toml",
            "hosts/mise.toml",
            "dotfiles/mise.toml",
            "hosts/shared/mise-tasks.toml",
        ],
        "extras": [],
    }
    test = mise["monorepo"]["task_defaults"]["test"]
    assert test["sources"] == EXPECTED_TEST_SOURCES
    assert "units/mise.toml" not in test["sources"]
    assert "hosts/shared/mise-tasks.toml" not in test["sources"]


def test_group_configs_cascade_the_shared_test_table(repo_root: Path) -> None:
    shared = repo_root / "hosts/shared/mise-tasks.toml"
    assert _load(shared) == {"test": {"description": "Run this source's pytest suite"}}
    for relative in GROUP_CONFIGS:
        path = repo_root / relative
        config = _load(path)
        assert set(config) == {"task_config"}, relative
        task_config = config["task_config"]
        assert task_config["cascade"] is True, relative
        includes = task_config["includes"]
        assert isinstance(includes, list) and len(includes) == 1, relative
        resolved = (path.parent / includes[0]).resolve()
        assert resolved == shared.resolve(), relative


def test_source_configs_only_add_in_repo_extras(repo_root: Path) -> None:
    for relative in SOURCE_CONFIGS:
        path = repo_root / relative
        config = _load(path)
        assert set(config) == {"task_config"}, relative
        task_config = config["task_config"]
        assert set(task_config) == {"input_groups"}, relative
        groups = task_config["input_groups"]
        assert set(groups) == {"extras"}, relative
        extras = groups["extras"]
        assert isinstance(extras, list) and all(isinstance(item, str) for item in extras)
        seen: set[str] = set()
        for extra in extras:
            assert extra and not extra.startswith(("!", "^", "@group:", "/")), (relative, extra)
            assert extra not in seen, (relative, extra)
            seen.add(extra)
            base = (path.parent / extra).resolve()
            if "*" in extra or "?" in extra:
                parts: list[str] = []
                for part in Path(extra).parts:
                    if "*" in part or "?" in part:
                        break
                    parts.append(part)
                base = (path.parent / Path(*parts)).resolve()
                assert base.exists(), (relative, extra)
            else:
                assert base.exists(), (relative, extra)
            try:
                base.relative_to(repo_root.resolve())
            except ValueError:
                raise AssertionError(f"{relative}: extra escapes repository: {extra}") from None
