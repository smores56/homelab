"""classify-push decisions over a fixture repository's commit ranges."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def classify(
    repo: Path,
    event: str,
    before: str,
    sha: str,
    artifact: str,
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("GITHUB_OUTPUT", None)
    env["PYTHONPATH"] = str(SRC)
    env.update(
        {
            "GITHUB_EVENT_NAME": event,
            "BEFORE": before,
            "SHA": sha,
            "ARTIFACT": artifact,
            "HOST": "laptop",
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "classify-push"],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.fixture()
def fixture_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    for directory in (
        "units/hosts/laptop/image",
        "units/hosts/laptop/state/rootfs/etc",
        "units/hosts/laptop/state/sysext/units",
        ".github/workflows",
        "docs",
    ):
        (repo / directory).mkdir(parents=True, exist_ok=True)
    (repo / "units/hosts/laptop/image/Containerfile").write_text(
        "FROM scratch\n"
        "COPY units/hosts/laptop/state/rootfs/ /\n"
        "COPY units/hosts/laptop/state/sysext/packages.txt /run/build/packages.txt\n",
        encoding="utf-8",
    )
    (repo / "units/hosts/laptop/state/sysext/payload.tsv").write_text(
        "# fixture payload\n"
        "units/hosts/laptop/state/sysext/units/x.container\t/usr/lib/systemd/user/x.container\n",
        encoding="utf-8",
    )
    for name in ("publish-laptop-image", "publish-laptop-sysext", "publish-sysext"):
        (repo / f".github/workflows/{name}.yml").write_text(
            "jobs:\n  publish:\n    uses: ./.github/workflows/classify-push.yml\n",
            encoding="utf-8",
        )
    (repo / ".github/workflows/publish-bootc.yml").write_text(
        "name: publish-bootc\non:\n  workflow_call:\n"
        "jobs:\n  publish:\n    name: build, push, sign, verify\n",
        encoding="utf-8",
    )
    (repo / "units/hosts/laptop/state/rootfs/etc/profile").write_text("base\n", encoding="utf-8")
    (repo / "units/hosts/laptop/state/sysext/units/x.container").write_text(
        "base\n", encoding="utf-8"
    )
    (repo / "units/hosts/laptop/state/sysext/packages.txt").write_text("base\n", encoding="utf-8")
    (repo / "docs/note.md").write_text("base\n", encoding="utf-8")

    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    base = commit(repo, "base")
    with (repo / "units/hosts/laptop/state/rootfs/etc/profile").open("a") as handle:
        handle.write("boot\n")
    boot = commit(repo, "boot")
    with (repo / "units/hosts/laptop/state/sysext/units/x.container").open("a") as handle:
        handle.write("runtime\n")
    runtime = commit(repo, "runtime")
    with (repo / "docs/note.md").open("a") as handle:
        handle.write("docs\n")
    docs = commit(repo, "docs")
    (repo / "tests").mkdir()
    git(repo, "mv", "units/hosts/laptop/state/rootfs/etc/profile", "docs/profile")
    renamed = commit(repo, "rename a boot file out of the image")
    with (repo / "units/hosts/laptop/state/sysext/packages.txt").open("a") as handle:
        handle.write("extra\n")
    both = commit(repo, "the manifest")
    return repo, {
        "base": base,
        "boot": boot,
        "runtime": runtime,
        "docs": docs,
        "renamed": renamed,
        "both": both,
    }


def test_push_publishes_artifacts_its_paths_can_change(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, shas = fixture_repo
    cases = [
        ("base", "boot", "image=true\nsysext=false\n"),
        ("boot", "runtime", "image=false\nsysext=true\n"),
        ("runtime", "docs", "image=false\nsysext=false\n"),
        ("renamed", "both", "image=true\nsysext=true\n"),
    ]
    for before, after, expected in cases:
        proc = classify(repo, "push", shas[before], shas[after], "image")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == expected


def test_renamed_boot_file_publishes_image(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, shas = fixture_repo
    proc = classify(repo, "push", shas["docs"], shas["renamed"], "image")
    assert proc.returncode == 0
    assert proc.stdout == "image=true\nsysext=false\n"


@pytest.mark.parametrize("event", ["workflow_dispatch", "schedule"])
def test_dispatch_and_schedule_take_caller_artifact(
    fixture_repo: tuple[Path, dict[str, str]], event: str
) -> None:
    repo, _ = fixture_repo
    proc = classify(repo, event, "", "", "sysext")
    assert proc.returncode == 0
    assert proc.stdout == "image=false\nsysext=true\n"
    assert "publishes the artifact it names" in proc.stderr
    proc = classify(repo, event, "", "", "image")
    assert proc.returncode == 0
    assert proc.stdout == "image=true\nsysext=false\n"


def test_push_with_no_usable_range_publishes_both(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, shas = fixture_repo
    for before, sha in (
        ("0000000000000000000000000000000000000000", shas["boot"]),
        (shas["boot"], shas["boot"]),
    ):
        proc = classify(repo, "push", before, sha, "image")
        assert proc.returncode == 0
        assert proc.stdout == "image=true\nsysext=true\n"
        assert "no usable push range" in proc.stderr


def test_unknown_artifact_is_refused(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, _ = fixture_repo
    proc = classify(repo, "schedule", "", "", "both")
    assert proc.returncode == 0
    assert proc.stdout == "image=true\nsysext=true\n"
    proc = classify(repo, "schedule", "", "", "nas")
    assert proc.returncode == 2
    assert "classify-push: unknown artifact: nas" in proc.stderr


def test_missing_push_env_is_refused(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, shas = fixture_repo
    proc = classify(repo, "push", shas["base"], "", "image")
    assert proc.returncode == 2
    assert "classify-push: SHA is unset" in proc.stderr


def test_github_output_is_written_when_present(
    fixture_repo: tuple[Path, dict[str, str]], tmp_path: Path
) -> None:
    repo, shas = fixture_repo
    output = tmp_path / "github-output"
    proc = classify(
        repo,
        "push",
        shas["base"],
        shas["boot"],
        "image",
        extra_env={"GITHUB_OUTPUT": str(output)},
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ""
    assert output.read_text() == "image=true\nsysext=false\n"


def test_classifier_failure_is_reported(
    fixture_repo: tuple[Path, dict[str, str]],
) -> None:
    repo, shas = fixture_repo
    (repo / "units/hosts/laptop/state/sysext/payload.tsv").write_text(
        "malformed\n", encoding="utf-8"
    )
    commit(repo, "malformed manifest")
    proc = classify(repo, "push", shas["base"], "HEAD", "image")
    assert proc.returncode == 2
    assert "malformed payload manifest" in proc.stderr
    assert "the classifier failed" in proc.stderr
