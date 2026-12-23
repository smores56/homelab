"""GitHub capture driver, shims, askpass and host-job resource invariants."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = "units/materia/state/components/host-jobs/github-capture.sh"
UNIT = "units/materia/state/components/host-jobs/github-capture.service"
MANIFEST = "units/materia/state/components/host-jobs/MANIFEST.toml"
IMAGE = (
    "example.invalid/smores56/homelab/github-capture@sha256:"
    "1d3c2b3a4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8"
)
TOKEN = "ghp_testtoken"


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


PODMAN_FAKE = """#!@PYTHON@
import os
import sys
from pathlib import Path

args = sys.argv[1:]
log = Path(os.environ["PODMAN_LOG"])
with log.open("a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\\n")
if args[:2] == ["secret", "inspect"]:
    if os.environ.get("PODMAN_SECRET_FAIL") == "1":
        print("Error: no such secret", file=sys.stderr)
        raise SystemExit(1)
    print(os.environ.get("PODMAN_SECRET_TOKEN", os.environ.get("STUB_TOKEN", "")))
    raise SystemExit(0)
if not args or args[0] != "run":
    raise SystemExit(64)
container_env = dict(os.environ)
entrypoint = None
positionals = []
index = 1
value_options = {
    "--security-opt",
    "--network",
    "--user",
    "--cap-drop",
    "--secret",
    "--tmpfs",
    "--volume",
    "--pull",
    "--name",
    "--label",
}
while index < len(args):
    token = args[index]
    if token == "-e":
        key, value = args[index + 1].split("=", 1)
        container_env[key] = value
        index += 2
        continue
    if token == "--entrypoint":
        entrypoint = args[index + 1]
        index += 2
        continue
    if token in value_options:
        index += 2
        continue
    if token.startswith("-"):
        index += 1
        continue
    positionals = args[index + 1 :]
    break
if entrypoint is None:
    if not positionals:
        raise SystemExit(64)
    entrypoint = positionals.pop(0)
if entrypoint.endswith("/bin/cat") or entrypoint == "cat":
    os.execvpe("cat", ["cat", *positionals], container_env)
if entrypoint in ("/bin/sh", "sh"):
    os.execvpe(entrypoint, [entrypoint, *positionals], container_env)
os.execvpe(os.environ["STUB_TOOL"], [os.environ["STUB_TOOL"], *positionals], container_env)
"""

TOOL_STUB = r"""#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$@" >"$STUB_ARGV"
{ printf '%s\n' "$PATH"; command -v git; } >"$STUB_PATH"
out=.
while (($#)); do
    case $1 in -o | --output-directory) out=$2; shift 2 ;; *) shift ;; esac
done
printf 'Updating alpha from https://%s:x-oauth-basic@github.com/smores56/alpha.git\n' "$STUB_TOKEN"
repos=$STUB_REPOS
if [[ $STUB_MODE == skip ]]; then
    repos=alpha
    printf 'Skipping beta (repository not accessible - may be empty, private, or credentials invalid)\n'
fi
[[ $STUB_MODE == skipwiki ]] && printf 'Skipping alpha wiki (wiki is enabled but has no content)\n'
[[ $STUB_MODE == incremental ]] && printf "Skipping issue 7 because it wasn't modified\n"
[[ $STUB_MODE == skipresource ]] && printf 'Skipping remaining resources for smores56/alpha\n'
[[ $STUB_MODE == gitfailed ]] && printf 'git returned 128:\n\tfetch --all --force --tags --prune\n'
[[ $STUB_MODE == emptycapture ]] && repos=''
[[ $STUB_MODE == wronguser ]] && printf 'Authenticated user is different from user being backed up, thus private repositories cannot be accessed\n'
for name in $repos; do
    dir=$out/repositories/$name
    mkdir -p "$dir/issues"
    if [[ $STUB_MODE == badrepo ]]; then
        mkdir -p "$dir/repository"
        continue
    fi
    work=$STUB_OUT/work-$name
    rm -rf "$work" "$dir/repository"
    git init -q "$work"
    if [[ $STUB_MODE != empty && $name != beta ]]; then
        git -C "$work" commit -q --allow-empty -m capture
    fi
    git clone -q --bare "$work" "$dir/repository" 2>/dev/null
done
"""


def _setup_capture(
    repo_root: Path, tmp_path: Path, extra_env: dict[str, str] | None = None
) -> dict[str, Any]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    creds = tmp_path / "creds"
    root = tmp_path / "archive"
    bin_dir = tmp_path / "bin"
    mountinfo = tmp_path / "mountinfo"
    podman_log = tmp_path / "podman.log"
    for directory in (creds, root, bin_dir, tmp_path / "shim", tmp_path / "out"):
        directory.mkdir(parents=True, exist_ok=True)
    (creds / "github-token").write_text(TOKEN + "\n", encoding="utf-8")
    mountinfo.write_text(f"1 0 8:1 / {root} rw - zfs tank/raw/github rw\n", encoding="utf-8")
    real_git = shutil.which("git")
    assert real_git is not None
    pythonpath = f"{repo_root / 'units/tooling/src'}:{repo_root / 'units/platform/src'}"
    askpass = _write_exe(
        tmp_path / "askpass",
        "#!/bin/sh\n"
        f'PYTHONPATH="{pythonpath}" exec {sys.executable} -m homelab.tooling.cli github-backup-askpass "$@"\n',
    )
    shim_git = _write_exe(
        tmp_path / "shim/git",
        "#!/bin/sh\n"
        f'PYTHONPATH="{pythonpath}" exec {sys.executable} -m homelab.tooling.cli github-backup-git "$@"\n',
    )
    podman = _write_exe(bin_dir / "podman", PODMAN_FAKE.replace("@PYTHON@", sys.executable))
    _write_exe(
        tmp_path / "record-git",
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$@" >"$STUB_ARGV"\n',
    )
    _write_exe(
        bin_dir / "setpriv",
        "#!/usr/bin/env bash\n"
        "while (($#)) && [[ $1 == -* ]]; do\n"
        "  case $1 in --reuid | --regid) shift 2 ;; *) shift ;; esac\n"
        "done\n"
        "[[ ${1:-} == -- ]] && shift\n"
        'exec "$@"\n',
    )
    tool_path = _write_exe(bin_dir / "github-backup", TOOL_STUB)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "STUB_TOKEN": TOKEN,
        "STUB_ARGV": str(tmp_path / "argv"),
        "STUB_PATH": str(tmp_path / "path"),
        "STUB_OUT": str(tmp_path / "out"),
        "STUB_REPOS": "alpha beta",
        "STUB_MODE": "ok",
        "CREDENTIALS_DIRECTORY": str(creds),
        "GITHUB_CAPTURE_ROOT": str(root),
        "GITHUB_CAPTURE_MOUNTINFO": str(mountinfo),
        "GITHUB_CAPTURE_PATH": str(tool_path),
        "GITHUB_CAPTURE_VERSION_FILE": str(tmp_path / "version"),
        "GITHUB_CAPTURE_ASKPASS": str(askpass),
        "GITHUB_CAPTURE_SHIM_DIR": str(tmp_path / "shim"),
        "GITHUB_CAPTURE_IMAGE": IMAGE,
        "PODMAN_BIN": str(podman),
        "PODMAN_LOG": str(podman_log),
        "PODMAN_SECRET_TOKEN": TOKEN,
        "STUB_TOOL": str(tool_path),
    }
    if extra_env:
        env.update(extra_env)
    return {
        "env": env,
        "tmp": tmp_path,
        "creds": creds,
        "root": root,
        "bin": bin_dir,
        "podman": podman,
        "podman_log": podman_log,
        "mountinfo": mountinfo,
        "real_git": real_git,
        "askpass": askpass,
        "shim_git": shim_git,
        "record_git": tmp_path / "record-git",
        "tool": tool_path,
        "stdout_path": tmp_path,
    }


def _capture(
    repo_root: Path, spec: dict[str, Any], **overrides: str
) -> subprocess.CompletedProcess[str]:
    env = dict(spec["env"])  # type: ignore[arg-type]
    env.update(overrides)
    return subprocess.run(
        ["bash", str(repo_root / SCRIPT)],
        env=env,
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _manifest_path(spec: dict[str, Any]) -> Path:
    return spec["root"] / "github/manifest.json"  # type: ignore[operator]


def test_shims_strip_credentials_and_preserve_other_arguments(
    repo_root: Path, tmp_path: Path
) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    env = dict(spec["env"])  # type: ignore[arg-type]
    shim = spec["shim_git"]
    spec["env"]["GIT_REAL"] = str(spec["record_git"])  # type: ignore[index]
    env["GIT_REAL"] = str(spec["record_git"])
    for args, sentinel in (
        (
            [
                "clone",
                "--mirror",
                f"https://{TOKEN}:x-oauth-basic@github.com/smores56/alpha.git",
                str(tmp_path / "mirror"),
            ],
            "https://github.com/smores56/alpha.git",
        ),
        (
            [
                "remote",
                "set-url",
                "origin",
                f"https://oauth2:{TOKEN}@github.com/smores56/alpha.git",
            ],
            "https://github.com/smores56/alpha.git",
        ),
        (
            [
                "clone",
                f"https://x-access-token:{TOKEN}@github.com/smores56/alpha.git",
                str(tmp_path / "m2"),
            ],
            "https://github.com/smores56/alpha.git",
        ),
    ):
        completed = subprocess.run(
            [str(shim), *args], env=env, capture_output=True, text=True, check=False
        )
        assert completed.returncode == 0, completed.stderr
        recorded = (tmp_path / "argv").read_text(encoding="utf-8").splitlines()
        assert sentinel in recorded
        assert not any(TOKEN in line for line in recorded)
    completed = subprocess.run(
        [str(shim), "--git-dir=/tmp/x", "rev-parse", "--git-dir"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert (tmp_path / "argv").read_text(encoding="utf-8").splitlines() == [
        "--git-dir=/tmp/x",
        "rev-parse",
        "--git-dir",
    ]
    completed = subprocess.run(
        [str(shim), "ls-remote", "git@github.com:smores56/alpha.git"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert (tmp_path / "argv").read_text(encoding="utf-8").splitlines() == [
        "ls-remote",
        "git@github.com:smores56/alpha.git",
    ]

    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env["GIT_REAL"] = str(spec["real_git"])
    added = subprocess.run(
        [
            str(shim),
            "-C",
            str(repo),
            "remote",
            "add",
            "origin",
            f"https://{TOKEN}:x-oauth-basic@github.com/smores56/alpha.git",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert added.returncode == 0, added.stderr
    config = (repo / ".git/config").read_text(encoding="utf-8")
    assert TOKEN not in config
    assert "url = https://github.com/smores56/alpha.git" in config


def test_askpass_answers_password_and_username(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    env = dict(spec["env"])  # type: ignore[arg-type]
    password = subprocess.run(
        [str(spec["askpass"]), "Password for 'https://github.com': "],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert password.returncode == 0
    assert password.stdout.strip() == TOKEN
    username = subprocess.run(
        [str(spec["askpass"]), "Username for 'https://github.com': "],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert username.returncode == 0
    assert username.stdout.strip() == "x-access-token"


def test_capture_refuses_without_image_or_mount(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    no_image = _capture(repo_root, spec, GITHUB_CAPTURE_IMAGE="")
    assert no_image.returncode != 0
    assert "GITHUB_CAPTURE_IMAGE is unset" in no_image.stderr
    assert not spec["podman_log"].exists()  # type: ignore[union-attr]

    unmounted = _setup_capture(repo_root, tmp_path / "unmounted")
    unmounted["mountinfo"].write_text(  # type: ignore[union-attr]
        "1 0 8:1 / /elsewhere rw - zfs other rw\n", encoding="utf-8"
    )
    refused = _capture(repo_root, unmounted)
    assert refused.returncode != 0
    assert "is not a mountpoint" in refused.stderr


def test_capture_refuses_root_owned_or_unwritable_dataset(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    root = spec["root"]
    root.chmod(0o555)  # type: ignore[union-attr]
    try:
        refused = _capture(repo_root, spec)
    finally:
        root.chmod(0o755)  # type: ignore[union-attr]
    assert refused.returncode != 0
    assert "is not writable by its owner" in refused.stderr

    root_owned = _setup_capture(repo_root, tmp_path / "root-owned")
    stat_stub = _write_exe(tmp_path / "root-owned/stat", "#!/bin/sh\nprintf '0 0 750\\n'\n")
    refused = _capture(
        repo_root,
        root_owned,
        GITHUB_CAPTURE_STAT=str(stat_stub),
    )
    assert refused.returncode != 0
    assert "is owned by root" in refused.stderr


def test_capture_missing_secret_fails_closed(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    failed = _capture(repo_root, spec, PODMAN_SECRET_FAIL="1")
    assert failed.returncode != 0
    assert "Podman secret materia-host-jobs-github-token is missing or unreadable" in failed.stderr
    log = spec["podman_log"].read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert (
        "secret inspect --showsecret --format {{.SecretData}} materia-host-jobs-github-token" in log
    )
    assert "--entrypoint" not in log


def test_capture_container_boundary_and_secret_mount(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    completed = _capture(repo_root, spec)
    assert completed.returncode == 0, completed.stderr
    log = spec["podman_log"].read_text(encoding="utf-8")  # type: ignore[union-attr]
    tool_line = next(line for line in log.splitlines() if f"--entrypoint {spec['tool']}" in line)
    for needle in (
        "run --rm",
        "--read-only",
        "--security-opt label=disable",
        "--cap-drop=all",
        "--security-opt no-new-privileges",
        "--network host",
        f"--user {os.getuid()}:{os.getgid()}",
        "--tmpfs /tmp:rw,size=1g",
        "--tmpfs /run/secrets:rw,nosuid,nodev,mode=0755",
        f"--volume {spec['root']}:{spec['root']}:rw",
        f"--secret materia-host-jobs-github-token,type=mount,target=/run/secrets/github-token,uid={os.getuid()},gid={os.getgid()},mode=0400",
        "-e CREDENTIALS_DIRECTORY=/run/secrets",
        f"--entrypoint {spec['tool']} {IMAGE}",
    ):
        assert needle in tool_line, needle
    assert TOKEN not in log
    assert TOKEN not in completed.stdout + completed.stderr
    assert "<redacted>" in completed.stdout
    assert (spec["root"] / "github/repositories/alpha/repository").is_dir()  # type: ignore[operator]
    assert not (spec["root"] / "github/github-token").exists()  # type: ignore[operator]

    spec["env"]["GITHUB_CAPTURE_SECRET"] = "materia-custom-github-token"  # type: ignore[index]
    custom = _setup_capture(repo_root, tmp_path / "custom")
    custom["env"]["GITHUB_CAPTURE_SECRET"] = "materia-custom-github-token"  # type: ignore[index]
    completed_custom = _capture(repo_root, custom)
    assert completed_custom.returncode == 0, completed_custom.stderr
    custom_log = custom["podman_log"].read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert (
        "secret inspect --showsecret --format {{.SecretData}} materia-custom-github-token"
        in custom_log
    )
    assert (
        "--secret materia-custom-github-token,type=mount,target=/run/secrets/github-token"
        in custom_log
    )


def test_capture_git_resolution_argv_and_token_flags(repo_root: Path, tmp_path: Path) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    completed = _capture(repo_root, spec)
    assert completed.returncode == 0, completed.stderr
    path_lines = (tmp_path / "path").read_text(encoding="utf-8").splitlines()
    assert path_lines[1] == str(tmp_path / "shim/git")
    assert str(tmp_path / "shim") in path_lines[0]
    argv = (tmp_path / "argv").read_text(encoding="utf-8").splitlines()
    assert "file:///run/secrets/github-token" in argv
    assert not any(TOKEN in line for line in argv)
    for flag in (
        "-P",
        "-F",
        "--repositories",
        "--bare",
        "--lfs",
        "--gists",
        "--wikis",
        "--issues",
        "--issue-comments",
        "--pulls",
        "--pull-comments",
        "--releases",
        "--discussions",
        "--incremental",
    ):
        assert flag in argv, flag
    assert "--token" in argv
    assert "--token-fine" not in argv

    fine = _setup_capture(repo_root, tmp_path / "fine")
    fine["env"]["PODMAN_SECRET_TOKEN"] = "github_pat_testtoken"  # type: ignore[index]
    completed_fine = _capture(repo_root, fine)
    assert completed_fine.returncode == 0, completed_fine.stderr
    fine_argv = (tmp_path / "fine/argv").read_text(encoding="utf-8").splitlines()
    assert "--token-fine" in fine_argv
    assert "--token" not in fine_argv
    assert not any("github_pat_testtoken" in line for line in fine_argv)


@pytest.mark.parametrize(
    ("mode", "expected_rc", "needle"),
    [
        ("skip", 1, "skipped a resource"),
        ("skipresource", 1, "skipped a resource"),
        ("gitfailed", 1, "a git command failed"),
        ("emptycapture", 1, "found no repositories"),
        ("badrepo", 1, "not a git repository"),
        ("wronguser", 1, "private repositories were not captured"),
        ("skipwiki", 0, ""),
        ("incremental", 0, ""),
    ],
)
def test_capture_failure_modes(
    repo_root: Path, tmp_path: Path, mode: str, expected_rc: int, needle: str
) -> None:
    spec = _setup_capture(repo_root, tmp_path, extra_env={"STUB_MODE": mode})
    completed = _capture(repo_root, spec)
    assert (completed.returncode == 0) == (expected_rc == 0), (
        mode,
        completed.stdout,
        completed.stderr,
    )
    if needle:
        assert needle in completed.stdout + completed.stderr
    assert TOKEN not in completed.stdout + completed.stderr


def test_manifest_records_heads_refs_tool_version_and_is_atomic(
    repo_root: Path, tmp_path: Path
) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    (tmp_path / "version").write_text("0.69.1\n", encoding="utf-8")
    completed = _capture(repo_root, spec)
    assert completed.returncode == 0, completed.stderr
    manifest = _manifest_path(spec)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["repo_count"] == 2
    assert data["tool"] == "0.69.1"
    assert (
        data["repos"]["alpha"]["head"]
        == subprocess.run(
            [
                "git",
                "-C",
                str(spec["root"] / "github/repositories/alpha/repository"),  # type: ignore[operator]
                "rev-parse",
                "HEAD",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    assert data["repos"]["alpha"]["refs"] == 1
    assert data["repos"]["beta"]["head"] is None
    assert data["repos"]["beta"]["refs"] == 0
    log = spec["podman_log"].read_text(encoding="utf-8")  # type: ignore[union-attr]
    assert f"--entrypoint /bin/cat {IMAGE} {tmp_path / 'version'}" in log
    assert list(manifest.parent.glob("manifest.json.*")) == []


def test_capture_compares_with_previous_manifest_and_keeps_it_on_regression(
    repo_root: Path, tmp_path: Path
) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    first = _capture(repo_root, spec)
    assert first.returncode == 0, first.stderr
    manifest = _manifest_path(spec)
    before = manifest.read_text(encoding="utf-8")

    emptied = _capture(repo_root, spec, STUB_MODE="empty")
    assert emptied.returncode != 0
    assert "refusing to replace the previous manifest" in emptied.stderr
    assert manifest.read_text(encoding="utf-8") == before

    shutil.rmtree(spec["root"] / "github/repositories/beta")  # type: ignore[operator]
    fell = _capture(repo_root, spec, STUB_REPOS="alpha")
    assert fell.returncode != 0
    assert "refusing to replace the previous manifest" in fell.stderr
    assert manifest.read_text(encoding="utf-8") == before


def test_capture_derives_account_from_dataset_and_verifies_git_in_the_compose_container(
    repo_root: Path, tmp_path: Path
) -> None:
    spec = _setup_capture(repo_root, tmp_path)
    stat_stub = _write_exe(tmp_path / "stat", "#!/bin/sh\nprintf '4242 4343 750\\n'\n")
    completed = _capture(repo_root, spec, GITHUB_CAPTURE_STAT=str(stat_stub))
    assert completed.returncode == 0, completed.stderr
    log = spec["podman_log"].read_text(encoding="utf-8")  # type: ignore[union-attr]
    tool_line = next(line for line in log.splitlines() if f"--entrypoint {spec['tool']}" in line)
    assert "--user 4242:4343" in tool_line
    assert (
        "--secret materia-host-jobs-github-token,type=mount,target=/run/secrets/github-token,uid=4242,gid=4343,mode=0400"
        in tool_line
    )
    # Mirror verification runs in the same pinned image, as the dataset's owner,
    # with no network and the dataset read-only, so the host needs neither git
    # nor setpriv.
    assert "--entrypoint /bin/sh" in log
    for needle in (
        "--pull=never",
        "--read-only",
        "--network none",
        "--user 4242:4343",
        f"--volume {spec['root']}:{spec['root']}:ro",
        "rev-parse --git-dir",
        "rev-parse --verify -q HEAD",
        "for-each-ref",
    ):
        assert needle in log, needle
    script = _text(repo_root, SCRIPT)
    assert "setpriv" not in script
    assert "GITHUB_CAPTURE_GIT" not in script
    assert "git_read" not in script


def test_capture_script_and_host_job_unit_contracts(repo_root: Path) -> None:
    unit = _text(repo_root, UNIT)
    assert "ExecStart=/var/lib/materia/scripts/github-capture.sh" in unit
    assert "LoadCredential=" not in unit
    assert "RuntimeDirectory=" not in unit
    assert "GITHUB_CAPTURE_TOKEN_FILE" not in unit
    assert "Environment=GITHUB_CAPTURE_IMAGE=ghcr.io/smores56/homelab/github-capture:latest" in unit
    assert not any(line.startswith(("User=", "Group=")) for line in unit.splitlines())
    assert not any("1000" in line or "--user" in line for line in unit.splitlines())
    script = _text(repo_root, SCRIPT)
    assert "github_token_secret=${GITHUB_CAPTURE_SECRET:-materia-host-jobs-github-token}" in script
    assert "secret inspect --showsecret --format '{{.SecretData}}'" in script
    assert (
        '--secret "$github_token_secret,type=mount,target=$token_file,uid=$uid,gid=$gid,mode=0400"'
        in script
    )
    assert "root_uid" in script
    assert "GITHUB_CAPTURE_(UID|GID)" not in script
    assert "GITHUB_CAPTURE_GIT" not in script
    assert "setpriv" not in script
    manifest = _text(repo_root, MANIFEST)
    assert 'Secrets = ["host-jobs-github-token"]' in manifest
    assert 'Service = "github-capture.service"' in manifest
    assert 'Service = "github-capture.timer"' in manifest
    for name in ("github-capture.sh", "github-capture.service", "github-capture.timer"):
        assert (repo_root / "units/materia/state/components/host-jobs" / name).is_file()
    tmpfiles = _text(repo_root, "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf")
    assert "github-capture.timer" not in tmpfiles
    containerfile = _text(repo_root, "units/hosts/server/image/Containerfile")
    assert not any(
        "github-capture" in line
        for line in containerfile.splitlines()
        if not line.lstrip().startswith("#")
    )
    layout = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "storage-layout",
            "dataset_owner_for",
            "raw/github",
        ],
        env={
            **os.environ,
            "PYTHONPATH": f"{repo_root / 'units/tooling/src'}:{repo_root / 'units/platform/src'}",
        },
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert layout.returncode == 0
    assert layout.stdout.strip() == "smores:smores"


def test_github_capture_standalone_image_is_pinned_and_catalogued(repo_root: Path) -> None:
    from homelab.tooling._catalog import PUBLISH_PLAN_ORDER, app_image_ref

    containerfile = _text(repo_root, "units/github-capture/image/Containerfile")
    pins = dict(
        line.split("=", 1)
        for line in _text(repo_root, "units/platform/state/pins.env").splitlines()
        if "=" in line and not line.startswith("#")
    )
    for name in ("UV_IMAGE", "DEBIAN_IMAGE", "PYTHON_VERSION"):
        assert f"ARG {name}={pins[name]}" in containerfile, name
    for name in ("GITHUB_BACKUP_VERSION", "GITHUB_BACKUP_URL", "GITHUB_BACKUP_SHA256"):
        assert f"ARG {name}={pins[name]}" in containerfile, name
    assert "git git-lfs" in containerfile
    assert "pip install" not in containerfile  # the pinned wheel is unpacked, not resolved
    assert "github_backup.whl" in containerfile
    assert "sha256sum -c -" in containerfile
    assert (
        "COPY units/tooling/src/homelab/tooling/github_backup.py /usr/libexec/github-backup/github_backup.py"
        in containerfile
    )
    assert "github_backup_git" in containerfile
    assert "github_backup_askpass" in containerfile
    assert 'ENTRYPOINT ["/usr/libexec/github-backup/github-backup"]' in containerfile
    assert "USER 1000:1000" in containerfile
    assert (repo_root / "units/github-capture/unit.toml").read_text(
        encoding="utf-8"
    ) == 'kind = "image"\nscope = "machine"\n'
    assert app_image_ref("github-capture") == "ghcr.io/smores56/homelab/github-capture:latest"
    assert "github-capture" in PUBLISH_PLAN_ORDER
    assert "github-capture|built:units/github-capture/image/Containerfile" in _text(
        repo_root, "units/tooling/src/homelab/tooling/_catalog.py"
    )
