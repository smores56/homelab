"""build-image, verify-image, and the Quadlet image table."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "packages" / "control" / "src"
DIGEST = "sha256:" + "a" * 64


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env.pop("GITHUB_OUTPUT", None)
    full_env["PYTHONPATH"] = str(SRC)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def write_executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


BASE_PINS = """\
UCORE_TAG=stable
UCORE_IMAGE=ghcr.io/ublue-os/ucore-minimal:${UCORE_TAG}
EDGE_TAG=stable
EDGE_IMAGE=ghcr.io/ublue-os/ucore-minimal:${EDGE_TAG}
UV_VERSION=0.13.8
UV_IMAGE=ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85
DEBIAN_IMAGE=docker.io/library/debian:trixie-slim@sha256:353279db7fe205451ab3aaf24621c31ce51c344b72fc8a1e9e8003dc03833747
PYTHON_VERSION=3.14.10
SOPS_VERSION=3.13.3
SOPS_SHA256=e5bec3346a873ae91d871550f3e698c1aad962aff462a080e40f25fde17fef6b
AGE_VERSION=1.3.2
AGE_SHA256=cbe24006683f8eb669266162894b9a522a1af52f2665fbc63a4bb032ed26ac10
RESTIC_VERSION=0.19.1
RESTIC_SHA256=f415415624dcc452f2a02b8c33641791a8c6d6d3b65bbb3543fcf9a25151585c
PAM_RSSH_VERSION=v1.2.1
PAM_RSSH_COMMIT=e8dd046c423f85df266c23bcc3d7033bfee81255
"""


SERVER_CONTAINERFILE = """\
ARG BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85
ARG DEBIAN_IMAGE=docker.io/library/debian:trixie-slim@sha256:353279db7fe205451ab3aaf24621c31ce51c344b72fc8a1e9e8003dc03833747
ARG PYTHON_VERSION=3.14.10

FROM ${BASE_IMAGE} AS sudo-build
ARG BASE_IMAGE
ARG PAM_RSSH_VERSION
ARG PAM_RSSH_COMMIT

FROM ${BASE_IMAGE} AS image
ARG BASE_IMAGE
ARG BASE_DIGEST
ARG SOPS_VERSION
ARG AGE_VERSION
ARG RESTIC_VERSION
COPY hosts/server/boot/rootfs/ /
ARG PYTHON_VERSION
FROM image AS validate
COPY hosts/ /repo/hosts/
FROM image
"""


@pytest.fixture()
def build_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "hosts/server/boot/rootfs/etc").mkdir(parents=True)
    (repo / "hosts/server/image").mkdir(parents=True)
    (repo / "hosts/server/image/Containerfile").write_text(SERVER_CONTAINERFILE, encoding="utf-8")
    (repo / "hosts/server/boot/rootfs/etc/profile").write_text("base\n", encoding="utf-8")
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/workflows/publish.yml").write_text("name: publish\n", encoding="utf-8")
    (repo / "hosts/shared/containers").mkdir(parents=True)
    (repo / "hosts/shared/containers/policy.json").write_text(
        json.dumps({"default": [{"type": "insecureAcceptAnything"}]}) + "\n",
        encoding="utf-8",
    )
    for name in ("images", "packages", "components"):
        (repo / name).mkdir(parents=True, exist_ok=True)
    (repo / "hosts/shared/pins.env").write_text(BASE_PINS, encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\nname='fixture'\n", encoding="utf-8")
    (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=a@b",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    return repo


def fake_engine(tmp_path: Path) -> Path:
    path = tmp_path / "podman"
    write_executable(
        path,
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$ENGINE_LOG"\nexit "${ENGINE_EXIT:-0}"\n',
    )
    return path


def fake_skopeo(tmp_path: Path) -> Path:
    path = tmp_path / "skopeo"
    write_executable(
        path,
        "#!/bin/sh\n"
        'if [ "${SKOPEO_FAIL:-0}" = "1" ]; then exit 1; fi\n'
        'printf "%s\\n" "${SKOPEO_DIGEST:-}"\n',
    )
    return path


def test_build_image_invokes_engine_with_pins_digest_labels_and_context(
    build_repo: Path, tmp_path: Path
) -> None:
    engine = fake_engine(tmp_path)
    output = tmp_path / "github-output"
    log = tmp_path / "engine.log"
    proc = run_cli(
        ["build-image", "server"],
        cwd=build_repo,
        env={
            "ENGINE": str(engine),
            "ENGINE_LOG": str(log),
            "BASE_DIGEST": DIGEST,
            "GITHUB_OUTPUT": str(output),
            "IMAGE_REPO": "ghcr.io/example/server",
        },
    )
    assert proc.returncode == 0, proc.stderr
    args = log.read_text().splitlines()
    assert args[0] == "build"
    assert args[1:5] == [
        "--build-arg",
        "BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable",
        "--build-arg",
        f"BASE_DIGEST={DIGEST}",
    ]
    assert "SOPS_VERSION=3.13.3" in args
    assert "PAM_RSSH_COMMIT=e8dd046c423f85df266c23bcc3d7033bfee81255" in args
    assert "PYTHON_VERSION=3.14.10" in args
    assert args[-1] != str(build_repo)
    assert not Path(args[-1]).exists()
    assert "-f" in args
    containerfile = Path(args[args.index("-f") + 1])
    assert containerfile == build_repo / "hosts/server/image/Containerfile"
    assert "-t" in args
    assert "ghcr.io/example/server:latest" in args
    revision_labels = [arg for arg in args if arg.startswith("org.opencontainers.image.revision=")]
    assert len(revision_labels) == 1
    boot_hash = run_cli(
        ["boot-inputs", "--host", "server", "--base", DIGEST], cwd=build_repo
    ).stdout.strip()
    assert f"org.smores.boot-inputs={boot_hash}" in args
    assert (
        f"built ghcr.io/example/server:latest on "
        f"ghcr.io/ublue-os/ucore-minimal:stable@{DIGEST}" in proc.stdout
    )
    assert "next: " in proc.stdout
    assert f"boot-inputs={boot_hash}" in output.read_text()
    assert "image=ghcr.io/example/server:latest" in output.read_text()


def test_build_image_remote_cache_flags_use_layers_for_buildah(
    build_repo: Path, tmp_path: Path
) -> None:
    engine = fake_engine(tmp_path)
    log = tmp_path / "engine.log"
    repo = "ghcr.io/example/server-build-cache"
    proc = run_cli(
        ["build-image", "server", "--cache-repo", repo],
        cwd=build_repo,
        env={
            "ENGINE": str(engine),
            "ENGINE_LOG": str(log),
            "BASE_DIGEST": DIGEST,
        },
    )
    assert proc.returncode == 0, proc.stderr
    args = log.read_text().splitlines()
    assert args[0] == "build"
    assert "--layers" in args
    assert args[args.index("--cache-from") + 1] == repo
    assert args[args.index("--cache-to") + 1] == repo
    assert args[-1] != str(build_repo)
    assert not Path(args[-1]).exists()


def test_build_image_accepts_laptop_and_refuses_tang(tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    env = {
        "ENGINE": str(engine),
        "ENGINE_LOG": str(tmp_path / "laptop.log"),
        "BASE_DIGEST": DIGEST,
    }
    # The real tree's laptop Containerfile is committed statically.
    proc = run_cli(["build-image", "laptop"], cwd=REPO, env=env)
    assert proc.returncode == 0, proc.stderr
    args = Path(env["ENGINE_LOG"]).read_text().splitlines()
    assert "--platform" not in args
    assert "BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable" in args
    tang = run_cli(["build-image", "tang"], cwd=REPO, env=env)
    assert tang.returncode == 2
    assert "build-image: unknown host tang" in tang.stderr


def test_build_image_help_and_unknown_host(build_repo: Path) -> None:
    help_proc = run_cli(["build-image", "--help"], cwd=build_repo)
    assert help_proc.returncode == 0
    assert "homelab-control build-image [server|edge|laptop]" in help_proc.stdout
    bad = run_cli(["build-image", "nosuch"], cwd=build_repo)
    assert bad.returncode == 2
    assert "build-image: unknown host nosuch" in bad.stderr
    missing = run_cli(["build-image", "server", "--cache-repo"], cwd=build_repo)
    assert missing.returncode == 2
    assert "build-image: --cache-repo takes a repository" in missing.stderr


def test_build_image_rejects_bad_bases_and_missing_engine(build_repo: Path, tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    pins = build_repo / "hosts/shared/pins.env"
    original = pins.read_text()
    try:
        for value, fragment in (
            ("ghcr.io/ublue-os/ucore-minimal:latest", "must be a stream tag, not :latest"),
            ("ghcr.io/ublue-os/ucore-minimal@sha256:abc", "must be a stream tag, not a digest"),
            ("ustream", "is not a tagged reference"),
            ("ghcr.io/x/ucore:stable", "is not a ghcr.io/ublue-os/ucore-minimal stream tag"),
        ):
            pins.write_text(
                re.sub(r"^UCORE_IMAGE=.*$", f"UCORE_IMAGE={value}", original, flags=re.M)
            )
            proc = run_cli(
                ["build-image", "server"],
                cwd=build_repo,
                env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
            )
            assert proc.returncode == 1, value
            assert fragment in proc.stderr
    finally:
        pins.write_text(original)

    bad_digest = run_cli(
        ["build-image", "server"],
        cwd=build_repo,
        env={"ENGINE": str(engine), "BASE_DIGEST": "not-a-digest"},
    )
    assert bad_digest.returncode == 1
    assert "cannot resolve the base digest" in bad_digest.stderr

    missing_engine = run_cli(
        ["build-image", "server"],
        cwd=build_repo,
        env={"ENGINE": "definitely-no-such-engine", "BASE_DIGEST": DIGEST},
    )
    assert missing_engine.returncode == 1
    assert "is not installed" in missing_engine.stderr


def test_build_image_resolves_digest_with_skopeo(build_repo: Path, tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    bin_dir = tmp_path / "bin"
    fake_skopeo(bin_dir)
    log = tmp_path / "engine.log"
    proc = run_cli(
        ["build-image", "server"],
        cwd=build_repo,
        env={
            "ENGINE": str(engine),
            "ENGINE_LOG": str(log),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "SKOPEO_DIGEST": DIGEST,
        },
    )
    assert proc.returncode == 0, proc.stderr
    assert f"BASE_DIGEST={DIGEST}" in log.read_text().splitlines()

    proc = run_cli(
        ["build-image", "server"],
        cwd=build_repo,
        env={
            "ENGINE": str(engine),
            "ENGINE_LOG": str(log),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "SKOPEO_FAIL": "1",
        },
    )
    assert proc.returncode == 1


def test_build_image_refuses_missing_pins(build_repo: Path, tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    pins = build_repo / "hosts/shared/pins.env"
    pins_text = pins.read_text()
    try:
        pins.write_text(re.sub(r"^SOPS_VERSION=.*\n", "", pins_text, flags=re.M))
        missing_pin = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert missing_pin.returncode == 1
        assert "SOPS_VERSION is unset in the host pins" in missing_pin.stderr

        pins.write_text(re.sub(r"^UCORE_IMAGE=.*\n", "", pins_text, flags=re.M))
        missing_base = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert missing_base.returncode == 1
        assert "server pins do not declare UCORE_IMAGE" in missing_base.stderr
    finally:
        pins.write_text(pins_text)


def make_verify_bin(tmp_path: Path) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    log = tmp_path / "verify.log"
    write_executable(
        bin_dir / "skopeo",
        "#!/bin/sh\n"
        'printf "skopeo %s\\n" "$*" >> "$VERIFY_LOG"\n'
        'printf "%s\\n" "${SKOPEO_DIGEST}"\n'
        'exit "${SKOPEO_EXIT:-0}"\n',
    )
    return bin_dir, log


def test_verify_image_accepts_pinned_unsigned_ref(build_repo: Path, tmp_path: Path) -> None:
    bin_dir, log = make_verify_bin(tmp_path)
    ref = f"ghcr.io/example/server@{DIGEST}"
    proc = run_cli(
        ["verify-image", ref],
        cwd=build_repo,
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "VERIFY_LOG": str(log),
            "SKOPEO_DIGEST": DIGEST,
        },
    )
    assert proc.returncode == 0, proc.stderr
    assert f"verified {ref}" in proc.stdout
    assert f"install/rollback: sudo bootc switch {ref}" in proc.stdout
    assert "--enforce-container-sigpolicy" not in proc.stdout
    assert log.read_text().splitlines() == [
        f"skopeo inspect --format {{{{.Digest}}}} docker://{ref}"
    ]


def test_verify_image_refuses_floating_bad_policy_digest_mismatch_and_missing_tool(
    build_repo: Path, tmp_path: Path
) -> None:
    floating = run_cli(["verify-image", "ghcr.io/example/server:latest"], cwd=build_repo)
    assert floating.returncode == 1
    assert "verify-image: refusing a floating reference:" in floating.stderr

    usage = run_cli(["verify-image"], cwd=build_repo)
    assert usage.returncode == 2
    assert "usage: homelab-control verify-image" in usage.stderr

    bin_dir, log = make_verify_bin(tmp_path)
    ref = f"ghcr.io/example/server@{DIGEST}"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "VERIFY_LOG": str(log),
        "SKOPEO_DIGEST": DIGEST,
    }
    policy = build_repo / "hosts/shared/containers/policy.json"
    policy_text = policy.read_text()
    policy.write_text(
        json.dumps(
            {
                "default": [{"type": "insecureAcceptAnything"}],
                "transports": {"docker": {"sigstoreSigned": {}}},
            }
        ),
        encoding="utf-8",
    )
    bad_policy = run_cli(["verify-image", ref], cwd=build_repo, env=env)
    assert bad_policy.returncode == 1
    assert "container policy is not the minimal default-allow policy" in bad_policy.stderr
    policy.unlink()
    missing_policy = run_cli(["verify-image", ref], cwd=build_repo, env=env)
    assert missing_policy.returncode == 1
    assert "policy.json is missing or invalid" in missing_policy.stderr
    policy.write_text(policy_text, encoding="utf-8")

    mismatch_env = {**env, "SKOPEO_DIGEST": "sha256:" + "b" * 64}
    mismatch = run_cli(["verify-image", ref], cwd=build_repo, env=mismatch_env)
    assert mismatch.returncode == 1
    assert "registry digest" in mismatch.stderr

    inspect_fail = run_cli(["verify-image", ref], cwd=build_repo, env={**env, "SKOPEO_EXIT": "1"})
    assert inspect_fail.returncode == 1

    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    git = __import__("shutil").which("git")
    assert git is not None
    (empty_bin / "git").symlink_to(git)
    missing_skopeo = run_cli(
        ["verify-image", ref],
        cwd=build_repo,
        env={"PATH": str(empty_bin)},
    )
    assert missing_skopeo.returncode == 1
    assert "skopeo is not installed" in missing_skopeo.stderr


def test_quadlet_images_table_queries() -> None:
    def quadlet(*args: str) -> subprocess.CompletedProcess[str]:
        return run_cli(["quadlet-images", *args], cwd=REPO)

    rows = quadlet("image-rows")
    assert rows.returncode == 0
    assert "recovery|built:images/recovery/Containerfile\n" in rows.stdout
    assert "zot|ghcr.io/project-zot/zot:latest\n" in rows.stdout
    assert "assistant|" not in rows.stdout
    assert "python-base|" not in rows.stdout
    assert quadlet().stdout == rows.stdout
    apps = quadlet("app-images")
    assert "zot|" not in apps.stdout
    names = quadlet("app-image-names")
    assert "immich-server\n" in names.stdout
    assert "zot\n" not in names.stdout
    all_names = quadlet("image-names")
    assert "zot\n" in all_names.stdout
    assert quadlet("app-repo").stdout == "ghcr.io/smores56/homelab\n"

    assert quadlet("app-image-built", "recovery").stdout == ("images/recovery/Containerfile\n")
    assert quadlet("app-image-ref", "recovery").stdout == (
        "ghcr.io/smores56/homelab/recovery:latest\n"
    )
    assert quadlet("app-image-upstream", "recovery").stdout == (
        "built:images/recovery/Containerfile\n"
    )
    assert quadlet("app-image-ref", "immich-server").stdout == (
        "ghcr.io/immich-app/immich-server:release\n"
    )
    assert quadlet("app-image-ref", "zot").stdout == "ghcr.io/project-zot/zot:latest\n"
    assert quadlet("app-image-matches", "ghcr.io/smores56/homelab/recovery:latest").returncode == 0
    digest = "sha256:" + "a" * 64
    assert (
        quadlet("app-image-matches", f"ghcr.io/smores56/homelab/recovery@{digest}").returncode == 0
    )
    assert (
        quadlet("app-image-matches", "ghcr.io/smores56/homelab/recovery@sha256:bad").returncode == 1
    )
    assert quadlet("app-image-matches", "ghcr.io/smores56/homelab/recovery:old").returncode == 1
    assert quadlet("app-image-matches", "not-a-row").returncode == 1

    unknown = quadlet("app-image-ref", "no-such-image")
    assert unknown.returncode == 1
    assert "quadlet-images: unknown application image: no-such-image" in unknown.stderr
    unknown_upstream = quadlet("app-image-upstream", "no-such-image")
    assert unknown_upstream.returncode == 1
    assert "quadlet-images: unknown application image: no-such-image" in unknown_upstream.stderr
    not_built = quadlet("app-image-built", "immich-server")
    assert not_built.returncode == 1
    assert not_built.stdout == ""
    bad_subcommand = quadlet("no-such-subcommand")
    assert bad_subcommand.returncode == 2
    assert "quadlet-images:" in bad_subcommand.stderr
