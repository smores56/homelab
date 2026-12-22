"""build-image, verify-image, and the Quadlet image table."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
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
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


SERVER_PINS = """\
IMAGE_REPO=ghcr.io/example/server
UCORE_IMAGE=ghcr.io/ublue-os/ucore:stable-nvidia
SOPS_VERSION=1.0.0
SOPS_SHA256=aaa
AGE_VERSION=2.0.0
AGE_SHA256=bbb
RESTIC_VERSION=3.0.0
RESTIC_SHA256=ccc
ZELLIJ_VERSION=4.0.0
ZELLIJ_SHA256=ddd
PAM_RSSH_VERSION=5.0.0
PAM_RSSH_COMMIT=eee
"""


@pytest.fixture()
def build_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "units/hosts/server/state/rootfs/etc").mkdir(parents=True)
    (repo / "units/hosts/server/image/fragments").mkdir(parents=True)
    (repo / "units/hosts/server/image/modules.txt").write_text(
        "core-boot\nsysext-support\n", encoding="utf-8"
    )
    (repo / "units/hosts/server/image/fragments/host.Containerfile").write_text(
        "FROM scratch\nCOPY units/hosts/server/state/rootfs/ /\n", encoding="utf-8"
    )
    modules = repo / "units/platform/state/modules"
    (modules / "core-boot").mkdir(parents=True)
    (modules / "core-boot/module.toml").write_text(
        'name = "core-boot"\nrequires = []\ninputs = []\n', encoding="utf-8"
    )
    (modules / "sysext-support").mkdir(parents=True)
    (modules / "sysext-support/module.toml").write_text(
        'name = "sysext-support"\nrequires = []\ninputs = []\n', encoding="utf-8"
    )
    (modules / "Containerfile.in").write_text("{{HOST_FRAGMENT}}\n", encoding="utf-8")
    (repo / "units/hosts/server/state/rootfs/etc/profile").write_text("base\n", encoding="utf-8")
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/workflows/publish.yml").write_text("name: publish\n", encoding="utf-8")
    (repo / "units/platform/state/hosts.d").mkdir(parents=True)
    (repo / "units/platform/state").mkdir(parents=True, exist_ok=True)
    (repo / "units/platform/state/pins.env").write_text(SERVER_PINS, encoding="utf-8")
    (repo / "units/platform/state/containers").mkdir(parents=True)
    (repo / "units/platform/state/containers/cosign.pub").write_text(
        "-----BEGIN PUBLIC KEY-----\nkey\n-----END PUBLIC KEY-----\n",
        encoding="utf-8",
    )
    policy = (
        '{"default":[{"type":"reject"}],"transports":'
        '{"/etc/pki/containers/homelab.pub":{"type":"sigstoreSigned"}}}'
    )
    write_executable(
        repo / "units/platform/state/containers/render-policy.sh",
        f"#!/bin/sh\nprintf '%s\\n' '{policy}'\n",
    )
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
        },
    )
    assert proc.returncode == 0, proc.stderr
    args = log.read_text().splitlines()
    assert args[0] == "build"
    assert args[1:5] == [
        "--build-arg",
        "BASE_IMAGE=ghcr.io/ublue-os/ucore:stable-nvidia",
        "--build-arg",
        f"BASE_DIGEST={DIGEST}",
    ]
    assert "SOPS_VERSION=1.0.0" in args
    assert "PAM_RSSH_COMMIT=eee" in args
    assert args[-1] != str(build_repo)
    assert not Path(args[-1]).exists()
    assert "-f" in args
    rendered_containerfile = Path(args[args.index("-f") + 1])
    assert rendered_containerfile.name == "Containerfile"
    assert build_repo not in rendered_containerfile.parents
    assert not (build_repo / "units/hosts/server/image/Containerfile").exists()
    assert "-t" in args
    assert "ghcr.io/example/server:latest" in args
    revision_labels = [arg for arg in args if arg.startswith("org.opencontainers.image.revision=")]
    assert len(revision_labels) == 1
    boot_hash = run_cli(
        ["boot-inputs", "--host", "server", "--base", DIGEST], cwd=build_repo
    ).stdout.strip()
    assert f"org.smores.boot-inputs={boot_hash}" in args
    assert (
        f"built ghcr.io/example/server:latest on ghcr.io/ublue-os/ucore:stable-nvidia@{DIGEST}"
        in proc.stdout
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


def test_build_image_laptop_and_tang_platforms(tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    for host, expected_platform, extra_arg in (
        ("laptop", None, "BASE_IMAGE=quay.io/fedora/fedora-bootc:45"),
        ("tang", "linux/arm64", "TAILSCALE_SHA256_ARM64="),
    ):
        log = tmp_path / f"{host}.log"
        proc = run_cli(
            ["build-image", host],
            cwd=REPO,
            env={
                "ENGINE": str(engine),
                "ENGINE_LOG": str(log),
                "BASE_DIGEST": DIGEST,
            },
        )
        assert proc.returncode == 0, (host, proc.stderr)
        args = log.read_text().splitlines()
        if expected_platform is None:
            assert "--platform" not in args
        else:
            assert "--platform" in args
            assert args[args.index("--platform") + 1] == expected_platform
        if host == "laptop":
            assert extra_arg in args, args
        else:
            assert any(arg.startswith(extra_arg) for arg in args), (host, args)


def test_build_image_help_and_unknown_host(build_repo: Path) -> None:
    help_proc = run_cli(["build-image", "--help"], cwd=build_repo)
    assert help_proc.returncode == 0
    assert "homelab-tooling build-image [server|edge|laptop|tang]" in help_proc.stdout
    bad = run_cli(["build-image", "nosuch"], cwd=build_repo)
    assert bad.returncode == 2
    assert "build-image: unknown host nosuch" in bad.stderr
    missing = run_cli(["build-image", "server", "--cache-repo"], cwd=build_repo)
    assert missing.returncode == 2
    assert "build-image: --cache-repo takes a repository" in missing.stderr


def test_build_image_rejects_bad_bases_and_missing_engine(build_repo: Path, tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    pins = build_repo / "units/platform/state/pins.env"
    original = pins.read_text()
    try:
        for value, fragment in (
            ("ghcr.io/x/ucore:latest", "must be a stream tag, not :latest"),
            ("ghcr.io/x/ucore@sha256:abc", "must be a stream tag, not a digest"),
            ("ustream", "is not a tagged reference"),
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
    bin_dir.mkdir()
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


def test_build_image_refuses_missing_or_bad_key_and_pins(build_repo: Path, tmp_path: Path) -> None:
    engine = fake_engine(tmp_path)
    key = build_repo / "units/platform/state/containers/cosign.pub"
    key_text = key.read_text()
    pins = build_repo / "units/platform/state/pins.env"
    pins_text = pins.read_text()
    try:
        key.write_text("not a key\n")
        bad_key = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert bad_key.returncode == 1
        assert "is not a PEM public key" in bad_key.stderr

        key.unlink()
        missing_key = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert missing_key.returncode == 1
        assert "cosign.pub is missing" in missing_key.stderr

        key.write_text(key_text)
        pins.write_text(re.sub(r"^SOPS_VERSION=.*\n", "", pins_text, flags=re.M))
        missing_pin = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert missing_pin.returncode == 1
        assert "SOPS_VERSION is unset in units/platform/state/pins.env" in missing_pin.stderr

        pins.write_text(re.sub(r"^IMAGE_REPO=.*\n", "", pins_text, flags=re.M))
        missing_repo = run_cli(
            ["build-image", "server"],
            cwd=build_repo,
            env={"ENGINE": str(engine), "BASE_DIGEST": DIGEST},
        )
        assert missing_repo.returncode == 1
        assert "must name IMAGE_REPO" in missing_repo.stderr
    finally:
        key.write_text(key_text)
        pins.write_text(pins_text)


def make_verify_bin(tmp_path: Path) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "verify.log"
    write_executable(
        bin_dir / "cosign",
        '#!/bin/sh\nprintf "cosign %s\\n" "$*" >> "$VERIFY_LOG"\nexit "${COSIGN_EXIT:-0}"\n',
    )
    write_executable(
        bin_dir / "skopeo",
        "#!/bin/sh\n"
        'printf "skopeo %s\\n" "$*" >> "$VERIFY_LOG"\n'
        'case " $* " in\n'
        '  *" --raw "*) exit "${SKOPEO_RAW_EXIT:-0}" ;;\n'
        '  *) printf "%s\\n" "${SKOPEO_DIGEST}"; exit "${SKOPEO_INSPECT_EXIT:-0}" ;;\n'
        "esac\n",
    )
    return bin_dir, log


def test_verify_image_accepts_pinned_signed_ref(build_repo: Path, tmp_path: Path) -> None:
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
    assert "install/rollback: sudo bootc switch --enforce-container-sigpolicy" in proc.stdout
    calls = log.read_text()
    assert (
        f"cosign verify --key {build_repo}/units/platform/state/containers/cosign.pub {ref}"
        in calls
    )
    assert f"skopeo inspect --format {{{{.Digest}}}} docker://{ref}" in calls
    sig_digest = DIGEST.replace(":", "-", 1)
    assert f"skopeo inspect --raw docker://ghcr.io/example/server:{sig_digest}.sig" in calls


def test_verify_image_refuses_floating_bad_key_digest_mismatch_and_missing_sig(
    build_repo: Path, tmp_path: Path
) -> None:
    floating = run_cli(["verify-image", "ghcr.io/example/server:latest"], cwd=build_repo)
    assert floating.returncode == 1
    assert "verify-image: refusing a floating reference:" in floating.stderr

    usage = run_cli(["verify-image"], cwd=build_repo)
    assert usage.returncode == 2
    assert "usage: homelab-tooling verify-image" in usage.stderr

    bin_dir, log = make_verify_bin(tmp_path)
    ref = f"ghcr.io/example/server@{DIGEST}"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "VERIFY_LOG": str(log),
        "SKOPEO_DIGEST": DIGEST,
    }
    key = build_repo / "units/platform/state/containers/cosign.pub"
    key_text = key.read_text()
    key.unlink()
    missing_key = run_cli(["verify-image", ref], cwd=build_repo, env=env)
    assert missing_key.returncode == 1
    assert "cosign.pub is missing" in missing_key.stderr
    key.write_text(key_text)

    mismatch_env = {**env, "SKOPEO_DIGEST": "sha256:" + "b" * 64}
    mismatch = run_cli(["verify-image", ref], cwd=build_repo, env=mismatch_env)
    assert mismatch.returncode == 1
    assert "registry digest" in mismatch.stderr

    raw_fail_env = {**env, "SKOPEO_RAW_EXIT": "1"}
    raw_fail = run_cli(["verify-image", ref], cwd=build_repo, env=raw_fail_env)
    assert raw_fail.returncode == 1
    assert "no legacy .sig lookaside" in raw_fail.stderr

    cosign_fail_env = {**env, "COSIGN_EXIT": "1"}
    cosign_fail = run_cli(["verify-image", ref], cwd=build_repo, env=cosign_fail_env)
    assert cosign_fail.returncode == 1
    assert "verified" not in cosign_fail.stdout


def test_quadlet_images_table_queries() -> None:
    def quadlet(*args: str) -> subprocess.CompletedProcess[str]:
        return run_cli(["quadlet-images", *args], cwd=REPO)

    rows = quadlet("image-rows")
    assert rows.returncode == 0
    assert "assistant|built:units/agents/assistant/image/Containerfile\n" in rows.stdout
    assert "zot|ghcr.io/project-zot/zot:latest\n" in rows.stdout
    assert quadlet().stdout == rows.stdout
    apps = quadlet("app-images")
    assert "zot|" not in apps.stdout
    names = quadlet("app-image-names")
    assert "immich-server\n" in names.stdout
    assert "zot\n" not in names.stdout
    all_names = quadlet("image-names")
    assert "zot\n" in all_names.stdout
    assert quadlet("app-repo").stdout == "ghcr.io/smores56/homelab\n"

    assert quadlet("app-image-built", "assistant").stdout == (
        "units/agents/assistant/image/Containerfile\n"
    )
    assert quadlet("app-image-ref", "assistant").stdout == (
        "ghcr.io/smores56/homelab/assistant:latest\n"
    )
    assert quadlet("app-image-upstream", "assistant").stdout == (
        "built:units/agents/assistant/image/Containerfile\n"
    )
    assert quadlet("app-image-ref", "immich-server").stdout == (
        "ghcr.io/immich-app/immich-server:release\n"
    )
    assert quadlet("app-image-ref", "zot").stdout == "ghcr.io/project-zot/zot:latest\n"
    assert quadlet("app-image-matches", "ghcr.io/smores56/homelab/assistant:latest").returncode == 0
    assert quadlet("app-image-matches", "ghcr.io/smores56/homelab/assistant:old").returncode == 1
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
