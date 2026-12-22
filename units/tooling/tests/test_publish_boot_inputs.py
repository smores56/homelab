"""boot-inputs hashes the publish boot set and records build arguments."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(args: list[str], *, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def digest(*args: str, cwd: Path = REPO) -> str:
    proc = run_cli(["boot-inputs", *args], cwd=cwd)
    assert proc.returncode == 0, proc.stderr
    assert re.fullmatch(r"[0-9a-f]{64}", proc.stdout.strip()), proc.stdout
    return proc.stdout.strip()


def test_hash_is_deterministic_and_base_and_args_are_inputs() -> None:
    first = digest("--host", "server", "--base", "sha256:aaa")
    assert first == digest("--host", "server", "--base", "sha256:aaa")
    assert digest("--host", "server", "--base", "sha256:bbb") != first
    with_arg = digest(
        "--host",
        "server",
        "--base",
        "sha256:aaa",
        "--arg",
        "PAM_RSSH_VERSION=pam_rssh-v0.3.2",
    )
    assert with_arg != first
    assert (
        digest(
            "--host",
            "server",
            "--base",
            "sha256:aaa",
            "--arg",
            "PAM_RSSH_VERSION=pam_rssh-v0.3.3",
        )
        != with_arg
    )
    bad_arg = run_cli(["boot-inputs", "--host", "server", "--arg", "NO_EQUALS"])
    assert bad_arg.returncode == 2
    assert "boot-inputs: --arg takes NAME=VALUE" in bad_arg.stderr


def test_listed_inputs_are_boot_set_not_runtime_or_app_tree() -> None:
    proc = run_cli(["boot-inputs", "--host", "server", "--list"])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "units/hosts/server/image/modules.txt" in lines
    assert "units/hosts/server/image/fragments/host.Containerfile" in lines
    assert "units/platform/state/modules/Containerfile.in" in lines
    assert "units/platform/state/modules/core-boot/module.toml" in lines
    assert "units/platform/state/modules/hardware-nvidia/module.toml" in lines
    assert "units/hosts/server/state/systemd/sops-decrypt.service" in lines
    assert "units/platform/state/pins.env" in lines
    assert "units/tooling/src/homelab/tooling/images.py" in lines
    assert "units/tooling/src/homelab/tooling/publish.py" in lines
    assert "units/python-base/image/Containerfile" in lines
    tang = run_cli(["boot-inputs", "--host", "tang", "--list"])
    assert tang.returncode == 0, tang.stderr
    tang_lines = tang.stdout.splitlines()
    assert "units/hosts/tang/image/modules.txt" in tang_lines
    assert "units/platform/state/sysext/layer.py" in tang_lines
    assert not any("units/python-base/" in line for line in tang_lines)
    assert not any("units/boot-helper/" in line for line in tang_lines)
    assert not any(line.startswith("units/hosts/tang/src/") for line in tang_lines)
    assert not any(line.startswith("units/hosts/server/image/Containerfile") for line in lines)
    assert not any(line.startswith("units/hosts/laptop/state/sysext/") for line in lines)
    assert not any(line.startswith("units/tooling/tests/") for line in lines)
    assert "units/hosts/server/image/boot-allowlist.toml" in lines
    # Runtime-only and documentation trees never enter the boot set.
    for excluded in (
        "units/materia/state/secrets/vault.yml",
        "units/python-base/README.md",
        "units/homelab/src/homelab/core/proxy_core.py",
        "units/tooling/src/homelab/tooling/storage.py",
        "units/tooling/src/homelab/tooling/change_impact.py",
        "units/agents/agent-runtime/image/Containerfile",
    ):
        assert excluded not in lines

    laptop = run_cli(["boot-inputs", "--host", "laptop", "--list"])
    assert laptop.returncode == 0, laptop.stderr
    laptop_lines = laptop.stdout.splitlines()
    assert "units/platform/state/modules/desktop-login/module.toml" in laptop_lines
    assert not any("hardware-nvidia" in line for line in laptop_lines)
    assert not any("units/hosts/server/state/" in line for line in laptop_lines)
    for layer in (
        "laptop-desktop-runtime",
        "laptop-session-apps",
        "laptop-credential-apps",
        "laptop-network",
    ):
        assert f"units/hosts/laptop/state/sysext/layers/{layer}/packages.txt" in laptop_lines
        assert f"units/hosts/laptop/state/sysext/layers/{layer}/manifest.toml" in laptop_lines
    assert "units/hosts/laptop/state/sysext/packages.txt" not in laptop_lines
    assert "units/hosts/laptop/state/sysext/payload.tsv" not in laptop_lines


def test_symlink_input_is_hashed_by_target_without_following() -> None:
    proc = run_cli(["boot-inputs", "--host", "laptop", "--base", "sha256:aaa", "--list"])
    assert proc.returncode == 0, proc.stderr
    assert "units/hosts/laptop/state/rootfs/etc/umbriel/config.toml" in proc.stdout.splitlines()
    value = digest("--host", "laptop", "--base", "sha256:aaa")
    assert re.fullmatch(r"[0-9a-f]{64}", value)


def test_help_and_unknown_host() -> None:
    help_proc = run_cli(["boot-inputs", "--help"])
    assert help_proc.returncode == 0
    assert "homelab-tooling boot-inputs --host <host>" in help_proc.stdout
    unknown = run_cli(["boot-inputs", "--host", "nas"])
    assert unknown.returncode == 2
    assert "boot-inputs: unknown host: nas" in unknown.stderr


def test_build_labels_and_push_compares_the_hash() -> None:
    images = (SRC / "homelab" / "tooling" / "images.py").read_text()
    assert "org.smores.boot-inputs" in images
    assert "boot-inputs={boot_inputs_value}" in images
    workflows = (REPO / ".github" / "workflows" / "publish-bootc.yml").read_text()
    assert "BOOT_INPUTS: ${{ steps.build.outputs.boot-inputs }}" in workflows
    assert "boot inputs unchanged" in workflows
    assert workflows.count('echo "digest=') == 2


def test_digest_tracks_byte_changing_boot_inputs_only(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    def put(relative: str, text: str) -> None:
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    put("units/platform/state/modules/Containerfile.in", "{{HOST_FRAGMENT}}\n")
    put(
        "units/platform/state/modules/core-boot/module.toml",
        'name = "core-boot"\nrequires = []\nfragments = []\ninputs = []\nfiles = []\n',
    )
    put(
        "units/platform/state/modules/sysext-support/module.toml",
        'name = "sysext-support"\nrequires = ["core-boot"]\n'
        "fragments = []\ninputs = []\nfiles = []\n",
    )
    put("units/hosts/server/image/modules.txt", "core-boot\nsysext-support\n")
    put(
        "units/hosts/server/image/fragments/host.Containerfile",
        "FROM scratch\nCOPY units/hosts/server/state/rootfs/ /\n",
    )
    put(
        "units/hosts/server/image/fragments/inputs.toml",
        'paths = ["units/hosts/server/state/rootfs/**"]\n',
    )
    put("units/hosts/server/state/rootfs/etc/profile", "export A=1\n")
    put(
        "units/hosts/server/image/boot-allowlist.toml",
        'schema = 1\nhost = "server"\n'
        'modules = ["core-boot", "sysext-support"]\n'
        "sources = [\n"
        '  "units/hosts/server/image/modules.txt",\n'
        '  "units/platform/state/modules/Containerfile.in",\n'
        '  "units/hosts/server/image/fragments/**",\n'
        '  "units/hosts/server/state/rootfs/**",\n'
        '  "units/platform/state/modules/core-boot/**",\n'
        '  "units/platform/state/modules/sysext-support/**",\n'
        "]\n"
        'destinations = ["/etc/profile"]\npackages = []\nenabled_units = []\n',
    )
    before = digest("--host", "server", "--base", "sha256:aaa", cwd=repo)

    put("units/materia/state/secrets/vault.yml", "runtime\n")
    put("units/python-base/README.md", "docs\n")
    put("units/homelab/src/homelab/core/proxy_core.py", "runtime\n")
    assert digest("--host", "server", "--base", "sha256:aaa", cwd=repo) == before

    put("units/hosts/server/state/rootfs/etc/profile", "export A=2\n")
    assert digest("--host", "server", "--base", "sha256:aaa", cwd=repo) != before
