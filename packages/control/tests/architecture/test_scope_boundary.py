"""The machine/user boundary and control layer graph follow the named tree.

Machine runtime sources live under hosts/, components/, images/ and the
machine packages; user sources live under dotfiles/. No machine runtime source
reads the user tree except the public Caddy bootstrap redirect, and the engine
never imports a machine package. The control package keeps one direction:
inventory is the leaf, effect layers depend on it, and the CLI depends on all.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

RUNTIME_TOPS = (
    "hosts",
    "components",
    "images",
    "packages/boot",
    "packages/proxy",
    "packages/testing",
    "packages/control/src/homelab/control/render",
    "packages/control/src/homelab/control/operate",
    "packages/control/src/homelab/control/cli",
)
USER_ROOT = Path("dotfiles")
ENGINE = USER_ROOT / "engine"
BOOTSTRAP_REDIRECT = (
    "redir https://raw.githubusercontent.com/smores56/homelab/main/"
    "dotfiles/engine/state/scripts/bootstrap.sh 302"
)
CONTROL_LAYERS = ("inventory", "render", "release", "verify", "operate", "cli")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _runtime_files(repo_root: Path) -> list[Path]:
    found: list[Path] = []
    for top in RUNTIME_TOPS:
        root = repo_root / top
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if any(part in {"tests", "__pycache__", ".pytest_cache"} for part in path.parts):
                continue
            if path.name in {"README.md", "runbook.md", "mise.toml"}:
                continue
            if path.suffix in {".md", ".pyc", ".lock", ".toml"}:
                continue
            found.append(path)
    return found


def test_no_legacy_unit_tree_or_manifests_remain(repo_root: Path) -> None:
    assert not (repo_root / "units").exists()
    assert not (repo_root / "hosts.toml").exists()
    assert not list(repo_root.rglob("unit.toml"))


def test_machine_runtime_sources_do_not_read_the_dotfiles_tree(repo_root: Path) -> None:
    violations: list[str] = []
    for path in _runtime_files(repo_root):
        relative = path.relative_to(repo_root).as_posix()
        for line_no, line in enumerate(_text(path).splitlines(), 1):
            if "dotfiles/" not in line or line.lstrip().startswith("#"):
                continue
            if (
                relative == "components/gateway/resources/Caddyfile"
                and line.strip() == BOOTSTRAP_REDIRECT
            ):
                continue
            violations.append(f"{relative}:{line_no}: {line.strip()}")
    assert violations == [], "\n".join(violations)


def test_user_engine_does_not_import_machine_packages(repo_root: Path) -> None:
    violations: list[str] = []
    forbidden = (
        "homelab.control",
        "homelab.boot",
        "homelab.proxy",
        "homelab.server",
        "homelab.edge",
        "homelab.laptop",
        "homelab.recovery",
        "homelab.sdlc",
    )
    for path in sorted((repo_root / ENGINE).rglob("*.py")):
        if "tests" in path.parts:
            continue
        text = _text(path)
        for name in forbidden:
            if name in text:
                violations.append(f"{path.relative_to(repo_root)} imports {name}")
    assert violations == []


def test_machine_pyprojects_do_not_depend_on_dotfiles(repo_root: Path) -> None:
    import tomllib

    for top in ("packages", "hosts", "images"):
        root = repo_root / top
        for path in sorted(root.glob("*/pyproject.toml")):
            manifest = tomllib.loads(_text(path))
            project = manifest.get("project", {})
            dependency_text = repr(project.get("dependencies", [])) + repr(
                manifest.get("dependency-groups", {})
            )
            assert "homelab-dotfiles" not in dependency_text, path
            assert "dotfiles/" not in dependency_text, path
            assert "homelab-dotfiles" not in _text(path), path


def test_non_check_workflows_do_not_read_user_profiles(repo_root: Path) -> None:
    for path in sorted((repo_root / ".github/workflows").glob("*.yml")):
        if path.name == "check.yml":
            continue
        for line_no, line in enumerate(_text(path).splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if re.search(r"dotfiles/(profiles|targets)", line):
                raise AssertionError(f"{path.name}:{line_no}: {line.strip()}")


def test_work_pseudo_host_is_retired(repo_root: Path) -> None:
    assert not (repo_root / "hosts/work").exists()
    assert not (repo_root / "dotfiles/work").exists()
    assert not (repo_root / "dotfiles/desktop-linux").exists()
    assert not (repo_root / "dotfiles/desktop-macos").exists()
    assert sorted(p.name for p in (repo_root / "dotfiles/profiles").iterdir()) == [
        "common",
        "personal",
        "work",
    ]
    assert sorted(p.name for p in (repo_root / "dotfiles/targets").iterdir()) == [
        "desktop-linux",
        "desktop-macos",
    ]


def test_control_layers_only_import_downward(repo_root: Path) -> None:
    root = repo_root / "packages/control/src/homelab/control"
    violations: list[str] = []
    for layer in CONTROL_LAYERS:
        layer_dir = root / layer
        for path in sorted(layer_dir.rglob("*.py")):
            tree = ast.parse(_text(path), filename=str(path))
            imports: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(node.module)
            for module in imports:
                if module == "homelab.control":
                    target = "inventory"
                elif module.startswith("homelab.control."):
                    target = module.split(".", 3)[2]
                else:
                    continue
                if target not in CONTROL_LAYERS or target == layer:
                    continue
                if target == "inventory":
                    continue
                if layer == "cli":
                    continue
                violations.append(f"{path.relative_to(repo_root)}: {layer} imports {module}")
    assert violations == [], "\n".join(violations)
