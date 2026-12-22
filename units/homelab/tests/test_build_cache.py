"""Caching contract for mise tasks, CI, workflows and Containerfiles."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"


def _instructions(text: str) -> list[str]:
    instructions: list[str] = []
    buffer: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not buffer and (not stripped or stripped.startswith("#")):
            continue
        buffer.append(line)
        if not line.rstrip().endswith("\\"):
            instructions.append("\n".join(buffer))
            buffer = []
    if buffer:
        instructions.append("\n".join(buffer))
    return instructions


def test_root_mise_config_caches_env_tree_checks_and_guards() -> None:
    config = tomllib.loads((REPO / "mise.toml").read_text(encoding="utf-8"))
    assert config["settings"]["env_cache"] is True
    test_defaults = config["monorepo"]["task_defaults"]["test"]
    assert test_defaults["cache"] == {"enabled": True}
    assert test_defaults["outputs"] == []
    for name in ("format", "lint:ruff", "ty", "lint:actions", "lint:shell", "guards"):
        task = config["tasks"][name]
        assert task["cache"] == {"enabled": True}, name
        assert task["outputs"] == [], name
        assert "**/*" in task["sources"], name
        assert "!@gitignore" in task["sources"], name
    remote = config["settings"]["task"]["cache"]
    assert "remote_url" not in remote
    assert "remote_oidc_audience" not in remote
    assert remote["remote_namespace"] == "smores56/homelab"
    assert remote["remote_mode"] == "read-write"


def test_check_workflows_cache_mise_downloads_and_remote_tasks() -> None:
    assert not (WORKFLOWS / "ci.yml").exists()
    assert not (WORKFLOWS / "user.yml").exists()
    text = (WORKFLOWS / "check.yml").read_text(encoding="utf-8")
    assert re.search(r"uses: actions/cache@[0-9a-f]{40}\b", text)
    assert "path: ~/.cache/mise/downloads-cas" in text
    assert (
        "key: mise-downloads-${{ runner.os }}-${{ runner.arch }}-${{ hashFiles('mise.lock') }}"
        in text
    )
    assert "jdx/mise-action@" in text
    assert "cache: false" in text
    assert "cache_key:" not in text
    assert "id-token: write" in text
    assert "MISE_TASK_CACHE_REMOTE_URL: https://cache.sammohr.dev" in text
    assert "MISE_TASK_CACHE_REMOTE_NAMESPACE: smores56/homelab" in text
    assert "MISE_TASK_CACHE_REMOTE_OIDC_AUDIENCE: https://cache.sammohr.dev" in text
    assert "path: ${{ runner.temp }}/mise-cache" in text
    assert "-e MISE_CACHE_DIR=/root/.cache/mise" in text


def test_containerfiles_cache_uv_and_apt_without_disabling_uv_cache() -> None:
    uv_command = re.compile(r"\buv\s+(?:build|sync|pip|venv|python\s+install)\b")
    found = False
    units = REPO / "units"
    containerfiles = sorted(
        (*units.glob("*/image/Containerfile"), *units.glob("*/*/image/Containerfile"))
    )
    for path in containerfiles:
        text = path.read_text(encoding="utf-8")
        assert "--no-cache" not in text, f"{path}: uv cache disabled"
        for instruction in _instructions(text):
            if instruction.startswith("RUN ") and uv_command.search(instruction):
                found = True
                assert "--mount=type=cache,target=/root/.cache/uv" in instruction, (
                    f"{path}: uv instruction runs without a cache mount:\n{instruction}"
                )
    assert found
    for unit in ("python-base", "agents/agent-runtime"):
        text = (REPO / "units" / unit / "image" / "Containerfile").read_text(encoding="utf-8")
        # Package-manager caches serialize concurrent builds; multi-platform
        # python-base builds otherwise fight over apt's lock in a shared cache.
        assert "--mount=type=cache,target=/var/cache/apt,sharing=locked" in text, unit
        assert "--mount=type=cache,target=/var/lib/apt/lists,sharing=locked" in text, unit

    def rendered_host(host: str) -> str:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO / "units/tooling/src")
        proc = subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "render-host", host],
            cwd=REPO,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        return proc.stdout

    for host in ("server", "edge", "laptop", "tang"):
        text = rendered_host(host)
        assert "--mount=type=cache,target=/var/cache/dnf,sharing=locked" in text, host
        assert "--mount=type=cache,target=/var/cache/libdnf5,sharing=locked" in text, host
        assert "dnf5 clean all" not in text, host


def test_publish_image_caches_every_buildx_build_in_github_actions() -> None:
    reusable = (WORKFLOWS / "publish-image.yml").read_text(encoding="utf-8")
    assert "uses: docker/setup-buildx-action@" in reusable
    assert 'cache_from="type=gha,scope=${NAME}"' in reusable
    assert 'cache_to="type=gha,mode=max,scope=${NAME}"' in reusable
    builds = re.findall(r"docker buildx build(?:[^\n]*\\\n)*[^\n]*", reusable)
    assert builds
    for build in builds:
        assert '--cache-from "$cache_from"' in build
        assert '--cache-to "$cache_to"' in build


def test_publish_bootc_wires_buildah_registry_cache() -> None:
    bootc = (WORKFLOWS / "publish-bootc.yml").read_text(encoding="utf-8")
    assert "podman login" in bootc
    assert "$RUNNER_TEMP/build-auth.json" in bootc
    assert "REGISTRY_AUTH_FILE: ${{ runner.temp }}/build-auth.json" in bootc
    assert '--cache-repo "ghcr.io/smores56/homelab/${IMAGE}-build-cache"' in bootc
