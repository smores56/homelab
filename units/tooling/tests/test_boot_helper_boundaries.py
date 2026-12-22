"""Boot-helper split invariants for bootc image rendering and runtime contents."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling.modules import HOSTS, render_host_text, stage_build_context

REPO = Path(__file__).resolve().parents[3]
POLICY_ROLES = {"server": "server", "edge": "server", "laptop": "laptop", "tang": "tang"}


def test_build_context_rendering_matches_the_platform_renderers(tmp_path: Path) -> None:
    unit_renderer = REPO / "units/platform/src/homelab/platform/render_units.py"
    policy_renderer = REPO / "units/platform/state/containers/render-policy.sh"
    for host in HOSTS:
        rendered = render_host_text(REPO, host)
        context = tmp_path / host
        containerfile = stage_build_context(REPO, host, rendered, context)
        assert containerfile.read_text(encoding="utf-8") == rendered

        expected_units = tmp_path / f"{host}-expected-units"
        completed = subprocess.run(
            [
                sys.executable,
                str(unit_renderer),
                "--facts",
                str(REPO / f"units/platform/state/hosts.d/{host}.env"),
                "--templates",
                str(REPO / "units/platform/state/systemd/units"),
                "--out",
                str(expected_units),
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        staged_units = context / ".rendered/systemd"
        expected_names = sorted(path.name for path in expected_units.iterdir())
        assert sorted(path.name for path in staged_units.iterdir()) == expected_names
        for name in expected_names:
            assert (staged_units / name).read_bytes() == (expected_units / name).read_bytes()

        policy = subprocess.run(
            ["bash", str(policy_renderer), POLICY_ROLES[host]],
            cwd=REPO,
            capture_output=True,
            check=False,
        )
        assert policy.returncode == 0, policy.stderr.decode(errors="replace")
        assert json.loads((context / ".rendered/containers/policy.json").read_text()) == json.loads(
            policy.stdout
        )
        assert (context / ".rendered/containers/policy.json").read_bytes() == policy.stdout


def test_final_bootc_images_ship_no_check_modules_or_full_tooling() -> None:
    check_import = re.compile(r"homelab\.[a-z0-9_]+\.check\b")
    for host in HOSTS:
        rendered = render_host_text(REPO, host)
        non_comment = "\n".join(
            line for line in rendered.splitlines() if not line.lstrip().startswith("#")
        )
        assert check_import.search(non_comment) is None, host
        assert "COPY units/tooling/src" not in non_comment, host
        assert "homelab.tooling.cli" not in non_comment, host
        assert "render_units.py" not in non_comment, host
        assert "render-policy.sh" not in non_comment, host
        assert "COPY .rendered/systemd/ /usr/lib/systemd/system/" in non_comment or (
            host == "tang" and "COPY .rendered/systemd/" in non_comment
        ), host
        assert "COPY .rendered/containers/policy.json /etc/containers/policy.json" in non_comment
        if host == "tang":
            assert "homelab.boot_helper.cli" not in non_comment, host
        else:
            assert "homelab.boot_helper.cli" in non_comment, host
        if host != "tang":
            assert "find /usr/libexec/homelab/venv -name 'check*.py'" in non_comment
            assert "site-packages/homelab/tooling" in non_comment


def test_tang_image_has_no_python_uv_venv_jq_or_tooling() -> None:
    rendered = render_host_text(REPO, "tang")
    non_comment = "\n".join(
        line for line in rendered.splitlines() if not line.lstrip().startswith("#")
    )
    for forbidden in (
        "python-runtime",
        "PYTHON_BASE_IMAGE",
        "uv sync",
        "/usr/libexec/homelab/venv",
        "/usr/libexec/homelab/python",
        "PYTHONPATH",
        "homelab-tooling",
        "homelab.tooling",
        "homelab.boot_helper",
        "jq ",
        "python3",
    ):
        assert forbidden not in non_comment, forbidden
    assert "COPY .rendered/systemd/ /usr/lib/systemd/system/" in non_comment
    assert "grep -q 'ghcr.io/smores56/homelab' /etc/containers/policy.json" in non_comment


def test_boot_helper_runtime_fragment_stages_only_the_helper_and_true_deps() -> None:
    module = REPO / "units/platform/state/modules/boot-helper-runtime"
    for host in ("server", "laptop"):
        fragment = (module / f"fragments/{host}.Containerfile").read_text(encoding="utf-8")
        copies = [
            line.strip()
            for line in fragment.splitlines()
            if line.strip().startswith("COPY ") and "--from=" not in line
        ]
        assert copies == [
            "COPY pyproject.toml uv.lock /src/",
            "COPY units/boot-helper/pyproject.toml /src/units/boot-helper/pyproject.toml",
            "COPY units/boot-helper/src/ /src/units/boot-helper/src/",
        ], host
        assert "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable" in fragment
        assert "homelab.boot_helper.cli" in fragment
        assert "check*.py" in fragment
        assert "site-packages/homelab/tooling" in fragment
    edge = (module / "fragments/edge.Containerfile").read_text(encoding="utf-8")
    copies = [
        line.strip()
        for line in edge.splitlines()
        if line.strip().startswith("COPY ") and "--from=" not in line
    ]
    assert copies == [
        "COPY pyproject.toml uv.lock /src/",
        "COPY units/boot-helper/pyproject.toml /src/units/boot-helper/pyproject.toml",
        "COPY units/boot-helper/src/ /src/units/boot-helper/src/",
    ]
    assert "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable" in edge
    assert "package homelab-edge" not in edge
    assert "import homelab.edge" not in edge
    assert "site-packages/homelab/edge" in edge
    assert "site-packages/homelab/tooling" in edge
    assert "site-packages/homelab/boot_helper" in edge
    assert "homelab.boot_helper.cli" in edge
    assert "homelab.recovery.server" not in edge
    assert "COPY units/recovery" not in edge
    assert "COPY units/hosts/edge" not in edge
