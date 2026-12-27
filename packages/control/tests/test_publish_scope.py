"""The publish split: one derivation decides boot and runtime scopes and callers."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.control.inventory._publish import copy_sources, derive_scope, machine_tracked

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "packages" / "control" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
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
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
    )


def test_tree_derives_sets_and_callers_delegate() -> None:
    laptop = run_cli(["publish-scope", "--check", "--host", "laptop"])
    assert laptop.returncode == 0, laptop.stderr
    assert re.match(
        r"^publish-scope: [1-9][0-9]* boot, [1-9][0-9]* runtime, [1-9][0-9]* both, "
        r"[0-9]+ neither \([0-9]+ tracked paths\)$",
        laptop.stdout.strip().splitlines()[-1],
    )
    assert run_cli(["publish-scope", "--check"]).returncode == 0


def test_scope_of_path_is_the_artifact_it_can_change() -> None:
    cases = [
        ("server", "boot", "hosts/server/image/Containerfile"),
        ("server", "boot", "hosts/server/boot/rootfs/etc/pam.d/sudo"),
        ("server", "boot", "hosts/server/boot/systemd/sops-decrypt.service"),
        (
            "server",
            "boot",
            "hosts/server/boot/rootfs/usr/lib/systemd/user/agent-image-update.timer",
        ),
        ("server", "boot", "hosts/shared/containers/policy.json"),
        ("server", "boot", "hosts/shared/scripts/deploy-page"),
        ("server", "boot", "hosts/shared/systemd/boot-counter.service"),
        ("server", "boot", "packages/boot/src/homelab/boot/storage.py"),
        ("server", "boot", "packages/boot/src/homelab/boot/sysext_update.py"),
        ("server", "boot", "pyproject.toml"),
        ("server", "boot", "uv.lock"),
        ("server", "boot", ".github/workflows/publish-bootc.yml"),
        ("server", "boot", ".github/workflows/publish.yml"),
        ("server", "boot", "hosts/shared/pins.env"),
        ("server", "boot", "hosts/server/boot/scripts/update-restart.sh"),
        ("server", "neither", "secrets/vault.yml"),
        ("server", "neither", "packages/control/src/homelab/control/release/images.py"),
        ("server", "neither", "packages/control/src/homelab/control/operate/storage.py"),
        ("server", "neither", "components/agent/resources/agent-local.container"),
        ("server", "neither", "hosts/laptop/layers/build.sh"),
        ("server", "neither", ".github/workflows/publish-sysext.yml"),
        ("server", "neither", "hosts/server/tests/test_check.py"),
        (
            "server",
            "neither",
            "hosts/server/tests/test_collectors.py",
        ),
        ("server", "neither", "packages/proxy/src/homelab/proxy/__init__.py"),
        ("server", "neither", "docs/conventions.md"),
        ("edge", "boot", "hosts/edge/image/Containerfile"),
        ("edge", "boot", "hosts/shared/systemd/firewall-zones.service"),
        ("server", "neither", "hosts/shared/systemd/firewall-zones.service"),
        ("laptop", "boot", "hosts/laptop/image/Containerfile"),
        ("laptop", "boot", "hosts/laptop/boot/rootfs/etc/profile"),
        ("laptop", "boot", "hosts/laptop/boot/systemd/sysext-update.service"),
        ("laptop", "boot", "hosts/shared/systemd/sysext-update.timer"),
        ("laptop", "boot", "hosts/shared/pins.env"),
        ("laptop", "both", ".github/workflows/publish.yml"),
        ("laptop", "both", "hosts/laptop/layers/layers.toml"),
        ("laptop", "both", "hosts/shared/sysext/sysext-update.sh"),
        ("laptop", "runtime", "hosts/laptop/layers/build.sh"),
        ("laptop", "runtime", "hosts/laptop/layers/stage.sh"),
        ("laptop", "runtime", "hosts/shared/sysext/layer.py"),
        ("laptop", "runtime", ".github/workflows/publish-sysext.yml"),
        (
            "laptop",
            "runtime",
            "hosts/laptop/layers/laptop-session-apps/payload.tsv",
        ),
        (
            "laptop",
            "runtime",
            "hosts/laptop/layers/laptop-session-apps/usr/share/umbriel/config.toml",
        ),
        (
            "laptop",
            "runtime",
            "hosts/laptop/layers/laptop-desktop-runtime/packages.txt",
        ),
        ("laptop", "neither", "hosts/server/image/Containerfile"),
    ]
    for host, expected, path in cases:
        proc = run_cli(["publish-scope", "--host", host, path])
        assert proc.returncode == 0, (host, path, proc.stderr)
        assert proc.stdout == f"{expected}\t{path}\n", (host, path, proc.stdout)


def test_copy_source_parser_handles_continuations_stage_flags_and_destinations(
    tmp_path: Path,
) -> None:
    containerfile = tmp_path / "Containerfile"
    containerfile.write_text(
        "FROM scratch\n"
        "COPY --from=build /stage /out\n"
        "COPY first.txt second.txt \\\n"
        "     /etc/\n"
        "ADD extra \\\n"
        "    /opt/\n",
        encoding="utf-8",
    )
    assert copy_sources(containerfile) == ["first.txt", "second.txt"]
    assert copy_sources(containerfile, allow_add=True) == ["first.txt", "second.txt", "extra"]


def test_each_host_boot_set_derives_from_its_static_containerfile() -> None:
    for host in ("server", "edge", "laptop"):
        scope = derive_scope(REPO, host)
        assert scope.scope_of(f"hosts/{host}/image/Containerfile") == "boot"
        assert scope.scope_of("hosts/shared/pins.env") == "boot"
        assert scope.scope_of("pyproject.toml") == "boot"
        assert scope.scope_of("hosts/shared/modules/Containerfile.in") == "neither"
        assert scope.scope_of(f"hosts/{host}/image/modules.txt") == "neither"
        assert scope.scope_of(f"hosts/{host}/image/fragments/host.Containerfile") == "neither"
        if host == "laptop":
            assert scope.runtime_patterns
        else:
            assert scope.runtime_patterns == ()
    assert (
        derive_scope(REPO, "server").scope_of("hosts/server/tests/test_collectors.py") == "neither"
    )


def test_payload_rows_are_runtime() -> None:
    sources = []
    for manifest in sorted((REPO / "hosts/laptop/layers").glob("*/payload.tsv")):
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line or line.lstrip().startswith("#"):
                continue
            source = line.split("\t", 1)[0]
            if source:
                sources.append(source)
    assert sources
    proc = run_cli(
        ["publish-scope", "--host", "laptop", "--paths", "-", "--json"],
        input_text="\n".join(sources) + "\n",
    )
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert {row["scope"] for row in doc["paths"]} == {"runtime"}


def test_sets_only_laptop_has_a_runtime_set() -> None:
    laptop = run_cli(["publish-scope", "--sets", "--host", "laptop"])
    assert laptop.returncode == 0
    assert "boot\thosts/laptop/image/Containerfile\n" in laptop.stdout
    assert "boot\thosts/laptop/layers/layers.toml\n" in laptop.stdout
    assert "runtime\thosts/laptop/layers/**\n" in laptop.stdout
    assert "runtime\thosts/shared/sysext/**\n" in laptop.stdout
    stage = run_cli(["publish-scope", "--host", "laptop", "hosts/laptop/layers/stage.sh"])
    assert stage.returncode == 0
    assert stage.stdout == "runtime\thosts/laptop/layers/stage.sh\n"
    server = run_cli(["publish-scope", "--sets", "--host", "server"])
    assert server.returncode == 0
    assert "runtime\t" not in server.stdout


def test_each_image_host_has_a_valid_publish_scope() -> None:
    for host in ("server", "edge", "laptop"):
        driver = run_cli(["publish-scope", "--check", "--host", host])
        assert driver.returncode == 0, (host, driver.stderr)
        assert re.match(
            r"^publish-scope: [0-9]+ boot, [0-9]+ runtime, [0-9]+ both, "
            r"[0-9]+ neither \([0-9]+ tracked paths\)$",
            driver.stdout.strip().splitlines()[-1],
        )
        if host != "laptop":
            assert ", 0 runtime, 0 both, " in driver.stdout
    tang = run_cli(["publish-scope", "--check", "--host", "tang"])
    assert tang.returncode == 2
    assert "publish-scope: unknown host: tang" in tang.stderr


def test_unknown_host_is_refused() -> None:
    proc = run_cli(["publish-scope", "--check", "--host", "nas"])
    assert proc.returncode == 2
    assert "publish-scope: unknown host: nas" in proc.stderr


def test_paths_file_and_json(tmp_path: Path) -> None:
    paths = tmp_path / "paths"
    paths.write_text(
        "hosts/laptop/image/Containerfile\n"
        "hosts/laptop/layers/build.sh\n"
        "hosts/laptop/layers/laptop-desktop-runtime/packages.txt\n"
        "hosts/laptop/layers/layers.toml\n"
        "docs/conventions.md\n"
        "no/such/path\n",
        encoding="utf-8",
    )
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(paths)])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "boot\thosts/laptop/image/Containerfile" in lines
    assert "runtime\thosts/laptop/layers/build.sh" in lines
    assert "runtime\thosts/laptop/layers/laptop-desktop-runtime/packages.txt" in lines
    assert "both\thosts/laptop/layers/layers.toml" in lines
    assert "neither\tdocs/conventions.md" in lines
    assert "neither\tno/such/path" in lines

    no_newline = tmp_path / "no-newline"
    no_newline.write_text("hosts/laptop/image/Containerfile", encoding="utf-8")
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(no_newline)])
    assert proc.returncode == 0
    assert proc.stdout == "boot\thosts/laptop/image/Containerfile\n"

    proc = run_cli(
        ["publish-scope", "--host", "laptop", "--paths", "-", "--json"],
        input_text=paths.read_text(encoding="utf-8"),
    )
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["host"] == "laptop"
    assert doc["counts"] == {"boot": 1, "runtime": 2, "both": 1, "neither": 2}
    scopes = {row["path"]: row["scope"] for row in doc["paths"]}
    assert scopes["hosts/laptop/image/Containerfile"] == "boot"
    assert scopes["hosts/laptop/layers/build.sh"] == "runtime"
    assert scopes["hosts/laptop/layers/laptop-desktop-runtime/packages.txt"] == "runtime"
    assert scopes["hosts/laptop/layers/layers.toml"] == "both"
    assert scopes["docs/conventions.md"] == "neither"
    assert scopes["no/such/path"] == "neither"

    for args in (
        ["publish-scope", "--paths", str(paths), "--check"],
        ["publish-scope", "--json"],
        ["publish-scope", "--paths", "no-such-file"],
    ):
        bad = run_cli(args)
        assert bad.returncode == 2, args
        assert (
            bad.stderr.startswith("usage: homelab-control publish-scope")
            or "publish-scope:" in bad.stderr
        )


def test_laptop_runbook_is_neither() -> None:
    proc = run_cli(["publish-scope", "--host", "laptop", "hosts/laptop/runbook.md"])
    assert proc.returncode == 0
    assert proc.stdout == "neither\thosts/laptop/runbook.md\n"


def test_workflow_fixtures_complaints(tmp_path: Path) -> None:
    good = tmp_path / "publish.yml"
    good.write_text(
        "jobs:\n"
        "  plan:\n"
        "    steps:\n"
        "      - run: python3 -m homelab.control.cli plan-publish\n"
        "  publish-base:\n"
        "    uses: ./.github/workflows/publish-image.yml\n"
        "  publish-hosts:\n"
        "    uses: ./.github/workflows/publish-bootc.yml\n"
        "  publish-sysext:\n"
        "    uses: ./.github/workflows/publish-sysext.yml\n",
        encoding="utf-8",
    )
    for flag in ("--image-workflow", "--sysext-workflow"):
        proc = run_cli(["publish-scope", "--check", "--host", "laptop", flag, str(good)])
        assert proc.returncode == 0, (flag, proc.stderr)

    silent = tmp_path / "silent.yml"
    silent.write_text(
        "jobs:\n  publish:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n",
        encoding="utf-8",
    )
    proc = run_cli(["publish-scope", "--check", "--image-workflow", str(silent)])
    assert proc.returncode != 0
    assert "has no publish plan" in proc.stderr
    assert "does not call the shared bootc definition" in proc.stderr
    assert "does not call the shared image definition" in proc.stderr


def test_machine_tracked_excludes_the_user_units() -> None:
    tracked = machine_tracked(REPO)
    assert "hosts/shared/pins.env" in tracked
    assert not any(path.startswith("dotfiles/") for path in tracked)
    assert not any(path.startswith("hosts/") and "/state/dotfiles/" in path for path in tracked)


def test_machine_tracked_excludes_grouped_user_units_in_git_fixture(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for relative in (
        "dotfiles/profiles/work/file",
        "dotfiles/targets/desktop-linux/home/file",
        "dotfiles/profiles/work/mise.work.toml",
        "hosts/server/image/Containerfile",
    ):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-f", "."], check=True)
    tracked = machine_tracked(repo)
    assert "hosts/server/image/Containerfile" in tracked
    assert not any(path.startswith("dotfiles/") for path in tracked)
    assert not any(path.startswith("hosts/") and "/state/dotfiles/" in path for path in tracked)
