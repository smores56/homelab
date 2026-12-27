"""Guard the generated workspace model and its committed projections."""

from __future__ import annotations

from pathlib import Path

from homelab.control.inventory import workspace


def _write_workspace_fixture(repo: Path) -> None:
    (repo / "hosts/shared").mkdir(parents=True)
    (repo / "hosts/shared/mise-tasks.toml").write_text(
        '[test]\ndescription = "Run test"\n', encoding="utf-8"
    )
    (repo / "pyproject.toml").write_text(
        """[project]
name = "fixture-workspace"
version = "0.0.0"
requires-python = ">=3.14"

# >>> workspace sync: uv_workspace
[tool.uv.workspace]
members = []
# <<< workspace sync: uv_workspace
""",
        encoding="utf-8",
    )
    (repo / "mise.toml").write_text(
        """monorepo_root = true

[monorepo]
lockfile = true
# >>> workspace sync: config_roots
config_roots = []
# <<< workspace sync: config_roots

# >>> workspace sync: task_config
[task_config]
cascade = true
# <<< workspace sync: task_config

[monorepo.task_defaults.test]
run = "true"
# >>> workspace sync: test_sources
sources = []
# <<< workspace sync: test_sources
""",
        encoding="utf-8",
    )
    for name, dependency in (("a", "homelab-b"), ("b", None)):
        root = repo / "packages" / name
        root.mkdir(parents=True)
        deps = f'["{dependency}"]' if dependency else "[]"
        extras = '["README.md"]' if name == "a" else "[]"
        (root / "pyproject.toml").write_text(
            f"""[project]
name = "homelab-{name}"
version = "0.0.1"
requires-python = ">=3.14"
dependencies = {deps}

[tool.uv.build-backend]
module-name = "homelab.{name}"
namespace = true

[tool.homelab.workspace]
test_inputs = {extras}
""",
            encoding="utf-8",
        )
        (root / "tests").mkdir()
        (root / "tests" / f"test_{name}.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8"
        )
    host = repo / "hosts" / "new"
    (host / "image").mkdir(parents=True)
    (host / "host.toml").write_text('role = "new"\nhostname = "new"\n', encoding="utf-8")
    (host / "mise.toml").write_text("[task_config.input_groups]\nextras = []\n", encoding="utf-8")
    (host / "image" / "Containerfile").write_text(
        "FROM scratch\nCOPY hosts/new/image/Containerfile /tmp/cf\n", encoding="utf-8"
    )
    catalog = repo / "images" / "catalog.toml"
    catalog.parent.mkdir(parents=True)
    catalog.write_text(
        'app_repo = "ghcr.io/example/repo"\n\n'
        "[[images]]\n"
        'name = "ffsclient"\n'
        'plane = "app"\n'
        'built = "images/ffsclient/Containerfile"\n',
        encoding="utf-8",
    )
    image = repo / "images" / "ffsclient"
    image.mkdir(parents=True)
    (image / "Containerfile").write_text(
        "FROM scratch\nCOPY images/ffsclient/script.sh /script.sh\n", encoding="utf-8"
    )
    (image / "script.sh").write_text("#!/bin/sh\n", encoding="utf-8")


def test_real_generated_workspace_is_up_to_date(repo_root: Path) -> None:
    assert workspace.drift(repo_root) == []
    model = workspace.load_model(repo_root)
    assert model.members == tuple(
        [
            "dotfiles/engine",
            "hosts/edge",
            "hosts/laptop",
            "hosts/server",
            "hosts/tang",
            "images/recovery",
            "packages/boot",
            "packages/control",
            "packages/proxy",
            "packages/sdlc",
            "packages/testing",
        ]
    )
    assert model.config_roots == model.members
    assert model.test_sources == (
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
    )


def test_real_workspace_generated_config_and_guard_contract(repo_root: Path) -> None:
    pyproject = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    assert "# >>> workspace sync: uv_workspace" in pyproject
    mise = (repo_root / "mise.toml").read_text(encoding="utf-8")
    assert "homelab-control workspace sync --check" in mise
    for group in ("packages", "hosts", "images", "dotfiles"):
        assert not (repo_root / group / "mise.toml").exists(), group
    for package in workspace.load_model(repo_root).packages:
        source = (repo_root / package.root / "pyproject.toml").read_text(encoding="utf-8")
        assert "[tool.homelab.workspace]" in source, package.root
        assert "# >>> workspace sync: uv_sources" in source, package.root
        generated_mise = (repo_root / package.root / "mise.toml").read_text(encoding="utf-8")
        assert "[task_config.input_groups]" in generated_mise
        assert "[test]" not in generated_mise


def test_sync_projects_all_derived_views_and_detects_drift(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_workspace_fixture(repo)
    changed = workspace.write_sync(repo)
    assert "workspace.toml" in changed
    assert workspace.drift(repo) == []

    model = workspace.load_model(repo)
    assert model.members == ("packages/a", "packages/b")
    assert model.config_roots == ("hosts/new", "packages/a", "packages/b")
    assert model.uv_sources["homelab-a"] == ("homelab-b",)
    assert model.build_contexts["new"].sources == ("hosts/new/image/Containerfile",)
    assert model.build_contexts["ffsclient"].sources == ("images/ffsclient/script.sh",)

    a_pyproject = (repo / "packages/a/pyproject.toml").read_text(encoding="utf-8")
    assert "homelab-b = { workspace = true }" in a_pyproject
    a_mise = (repo / "packages/a/mise.toml").read_text(encoding="utf-8")
    assert '"README.md"' in a_mise
    root_mise = (repo / "mise.toml").read_text(encoding="utf-8")
    assert '"packages/a"' in root_mise
    assert '"hosts/new"' in root_mise
    index = (repo / "workspace.toml").read_text(encoding="utf-8")
    assert '"hosts/new"' in index
    assert '"ffsclient"' in index

    (repo / "packages/a/pyproject.toml").write_text(
        a_pyproject.replace("homelab-b = { workspace = true }", ""), encoding="utf-8"
    )
    assert workspace.drift(repo) == ["packages/a/pyproject.toml"]
    workspace.write_sync(repo)
    assert workspace.drift(repo) == []

    new_package = repo / "packages" / "c"
    new_package.mkdir(parents=True)
    (new_package / "pyproject.toml").write_text(
        """[project]
name = "homelab-c"
version = "0.0.1"
requires-python = ">=3.14"
dependencies = ["homelab-a"]

[tool.uv.build-backend]
module-name = "homelab.c"
namespace = true
""",
        encoding="utf-8",
    )
    other_host = repo / "hosts" / "other"
    (other_host / "image").mkdir(parents=True)
    (other_host / "image" / "Containerfile").write_text(
        "FROM scratch\nCOPY hosts/other/image/Containerfile /tmp/cf\n", encoding="utf-8"
    )
    workspace.write_sync(repo)
    model = workspace.load_model(repo)
    assert model.members == ("packages/a", "packages/b", "packages/c")
    assert model.uv_sources["homelab-c"] == ("homelab-a",)
    assert "packages/c" in (repo / "pyproject.toml").read_text(encoding="utf-8")
    assert "other" in model.build_contexts
    assert (repo / "packages/c/mise.toml").is_file()

    # A stale generated block from the old members list fails the check.
    root_pyproject = (repo / "pyproject.toml").read_text(encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        root_pyproject.replace('"packages/c",\n', ""), encoding="utf-8"
    )
    assert workspace.drift(repo) == ["pyproject.toml"]
    workspace.write_sync(repo)
    assert workspace.drift(repo) == []


def test_workspace_sync_cli_check_reports_drift(tmp_path: Path) -> None:
    from homelab.control.cli import workspace_command

    repo = tmp_path / "repo"
    _write_workspace_fixture(repo)
    workspace.write_sync(repo)
    code = workspace_command.COMMANDS["workspace"](["sync", "--repo", str(repo), "--check"])
    assert code == 0
    (repo / "workspace.toml").write_text("stale\n", encoding="utf-8")
    code = workspace_command.COMMANDS["workspace"](["sync", "--repo", str(repo), "--check"])
    assert code == 1
