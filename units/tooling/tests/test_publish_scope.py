"""The publish split: one derivation decides boot and runtime scopes and callers."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling._publish import copy_sources, derive_scope, expand_source, machine_tracked

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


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
        [sys.executable, "-m", "homelab.tooling.cli", *args],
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
        r"^publish-scope: [1-9][0-9]* boot, [1-9][0-9]* runtime, [0-9]+ both, "
        r"[0-9]+ neither \([0-9]+ tracked paths\)$",
        laptop.stdout.strip().splitlines()[-1],
    )
    assert run_cli(["publish-scope", "--check"]).returncode == 0


def test_scope_of_path_is_the_artifact_it_can_change() -> None:
    cases = [
        ("server", "boot", "units/hosts/server/image/Containerfile"),
        ("server", "boot", "units/hosts/server/state/rootfs/etc/pam.d/sudo"),
        ("server", "boot", "units/hosts/server/state/systemd/sops-decrypt.service"),
        (
            "server",
            "boot",
            "units/hosts/server/state/rootfs/usr/lib/systemd/user/agent-image-update.timer",
        ),
        (
            "server",
            "boot",
            "units/hosts/server/state/rootfs/usr/lib/systemd/user/agent-image-update.service",
        ),
        ("server", "boot", "units/materia/state/secrets/vault.yml"),
        ("server", "boot", "units/tooling/src/homelab/tooling/images.py"),
        ("server", "boot", "units/tooling/src/homelab/tooling/_publish.py"),
        ("server", "boot", "units/tooling/src/homelab/tooling/cli.py"),
        ("server", "boot", ".github/workflows/publish-bootc.yml"),
        ("server", "boot", "units/platform/state/pins.env"),
        ("server", "boot", "units/python-base/image/Containerfile"),
        ("server", "boot", "units/python-base/README.md"),
        ("server", "neither", "units/materia/state/components/agent/agent-local.container"),
        ("server", "boot", "units/tooling/src/homelab/tooling/sysext_update.py"),
        ("server", "boot", "units/tooling/src/homelab/tooling/storage.py"),
        ("server", "neither", "units/hosts/laptop/state/sysext/build.sh"),
        ("server", "neither", ".github/workflows/publish-sysext.yml"),
        ("server", "neither", "units/hosts/server/state/sysext/payload.tsv"),
        ("server", "neither", "units/hosts/server/tests/test_check.py"),
        ("server", "boot", "units/hosts/server/state/scripts/update-restart.sh"),
        ("server", "neither", "units/tooling/tests/test_cli.py"),
        (
            "server",
            "boot",
            "units/agents/data-plane/src/homelab/data_plane/collectors/raw/browsing_sync.py",
        ),
        ("server", "boot", "units/homelab/src/homelab/core/proxy_core.py"),
        ("server", "neither", "units/secrets/tests/test_policy.py"),
        ("server", "neither", "docs/conventions.md"),
        ("edge", "boot", "units/hosts/edge/image/Containerfile"),
        ("tang", "boot", "units/hosts/tang/image/Containerfile"),
        ("laptop", "boot", "units/hosts/laptop/image/Containerfile"),
        ("laptop", "boot", "units/hosts/laptop/state/rootfs/etc/profile"),
        ("laptop", "boot", "units/hosts/laptop/state/scripts/sysext-update.sh"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/build.sh"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/stage.sh"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/payload.tsv"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/usr/share/umbriel/config.toml"),
        ("laptop", "both", "units/hosts/laptop/state/sysext/packages.txt"),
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


def test_each_host_boot_set_derives_from_its_containerfile_copies() -> None:
    for host in ("server", "edge", "laptop", "tang"):
        containerfile = REPO / "units" / "hosts" / host / "image" / "Containerfile"
        sources = copy_sources(containerfile)
        assert sources, host
        assert all(not token.startswith("--") for token in sources), host
        scope = derive_scope(REPO, host)
        for token in sources:
            for expanded in expand_source(token, REPO):
                source = expanded[:-1] if expanded.endswith("/") else expanded
                probe = (
                    f"{source}/fixture"
                    if token.endswith("/") or (REPO / source).is_dir()
                    else source
                )
                assert scope.scope_of(probe) in ("boot", "both"), (host, token, probe)


def test_payload_rows_are_runtime() -> None:
    manifest = REPO / "units/hosts/laptop/state/sysext/payload.tsv"
    sources = []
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
    assert "boot\tunits/hosts/laptop/image/Containerfile\n" in laptop.stdout
    assert "runtime\tunits/hosts/laptop/state/sysext/**\n" in laptop.stdout
    stage = run_cli(
        ["publish-scope", "--host", "laptop", "units/hosts/laptop/state/sysext/stage.sh"]
    )
    assert stage.returncode == 0
    assert stage.stdout == "runtime\tunits/hosts/laptop/state/sysext/stage.sh\n"
    server = run_cli(["publish-scope", "--sets", "--host", "server"])
    assert server.returncode == 0
    assert "\truntime\t" not in server.stdout
    assert "runtime\t" not in server.stdout
    assert "units/hosts/server/state/sysext" not in server.stdout


def test_two_triggers_are_separate_files() -> None:
    image = (REPO / ".github/workflows/publish-laptop-image.yml").read_text()
    sysext = (REPO / ".github/workflows/publish-laptop-sysext.yml").read_text()
    assert "publish-sysext" not in image
    assert "units/hosts/server/state/rootfs/**" not in sysext
    assert "uses: ./.github/workflows/publish-bootc.yml" in image
    assert "uses: ./.github/workflows/publish-sysext.yml" in sysext
    assert "host: laptop" in sysext


def test_each_host_caller_delegates_to_classifier() -> None:
    docs = REPO / ".github/workflows"
    for host in ("server", "edge", "laptop", "tang"):
        driver = run_cli(["publish-scope", "--check", "--host", host])
        assert driver.returncode == 0, (host, driver.stderr)
        assert re.match(
            r"^publish-scope: [0-9]+ boot, [0-9]+ runtime, [0-9]+ both, "
            r"[0-9]+ neither \([0-9]+ tracked paths\)$",
            driver.stdout.strip().splitlines()[-1],
        )
        if host != "laptop":
            assert ", 0 runtime, 0 both, " in driver.stdout
        caller = (docs / f"publish-{host}-image.yml").read_text()
        assert "uses: ./.github/workflows/classify-push.yml" in caller
        assert "\n    paths:" not in caller
        assert f"host: {host}" in caller
        assert "artifact: image" in caller
        assert "needs.classify.outputs.image == 'true'" in caller
    sysext = (docs / "publish-laptop-sysext.yml").read_text()
    assert "uses: ./.github/workflows/classify-push.yml" in sysext
    assert "\n    paths:" not in sysext
    assert "host: laptop" in sysext
    assert "artifact: sysext" in sysext
    assert "needs.classify.outputs.sysext == 'true'" in sysext
    for host in ("server", "edge", "tang"):
        assert not (docs / f"publish-{host}-sysext.yml").exists()


def test_unknown_host_is_refused() -> None:
    proc = run_cli(["publish-scope", "--check", "--host", "nas"])
    assert proc.returncode == 2
    assert "publish-scope: unknown host: nas" in proc.stderr


def test_paths_file_and_json(tmp_path: Path) -> None:
    paths = tmp_path / "paths"
    paths.write_text(
        "units/hosts/laptop/image/Containerfile\n"
        "units/hosts/laptop/state/sysext/build.sh\n"
        "units/hosts/laptop/state/sysext/packages.txt\n"
        "docs/conventions.md\n"
        "no/such/path\n",
        encoding="utf-8",
    )
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(paths)])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "boot\tunits/hosts/laptop/image/Containerfile" in lines
    assert "runtime\tunits/hosts/laptop/state/sysext/build.sh" in lines
    assert "both\tunits/hosts/laptop/state/sysext/packages.txt" in lines
    assert "neither\tdocs/conventions.md" in lines
    assert "neither\tno/such/path" in lines

    no_newline = tmp_path / "no-newline"
    no_newline.write_text("units/hosts/laptop/image/Containerfile", encoding="utf-8")
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(no_newline)])
    assert proc.returncode == 0
    assert proc.stdout == "boot\tunits/hosts/laptop/image/Containerfile\n"

    proc = run_cli(
        ["publish-scope", "--host", "laptop", "--paths", "-", "--json"],
        input_text=paths.read_text(encoding="utf-8"),
    )
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["host"] == "laptop"
    assert doc["counts"] == {"boot": 1, "runtime": 1, "both": 1, "neither": 2}
    scopes = {row["path"]: row["scope"] for row in doc["paths"]}
    assert scopes["units/hosts/laptop/image/Containerfile"] == "boot"
    assert scopes["units/hosts/laptop/state/sysext/build.sh"] == "runtime"
    assert scopes["units/hosts/laptop/state/sysext/packages.txt"] == "both"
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
            bad.stderr.startswith("usage: homelab-tooling publish-scope")
            or "publish-scope:" in bad.stderr
        )


def test_laptop_runbook_is_neither() -> None:
    proc = run_cli(["publish-scope", "--host", "laptop", "units/hosts/laptop/runbook.md"])
    assert proc.returncode == 0
    assert proc.stdout == "neither\tunits/hosts/laptop/runbook.md\n"


def test_workflow_fixtures_complaints(tmp_path: Path) -> None:
    good = tmp_path / "classify.yml"
    good.write_text(
        "on:\n  push:\n    branches: [main]\n"
        "jobs:\n  classify:\n    uses: ./.github/workflows/classify-push.yml\n"
        "  publish:\n    needs: classify\n"
        "    if: needs.classify.outputs.image == 'true' || "
        "needs.classify.outputs.sysext == 'true'\n",
        encoding="utf-8",
    )
    for flag in ("--image-workflow", "--sysext-workflow"):
        proc = run_cli(["publish-scope", "--check", "--host", "laptop", flag, str(good)])
        assert proc.returncode == 0, (flag, proc.stderr)

    silent = tmp_path / "silent.yml"
    silent.write_text(
        "on:\n  push:\n    branches: [main]\n"
        "jobs:\n  publish:\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - run: true\n",
        encoding="utf-8",
    )
    proc = run_cli(["publish-scope", "--check", "--image-workflow", str(silent)])
    assert proc.returncode != 0
    assert "has no classifier" in proc.stderr
    assert "does not gate its image job on the classifier" in proc.stderr


def test_classifier_workflow_wiring() -> None:
    workflow = (REPO / ".github/workflows/classify-push.yml").read_text()
    assert "fetch-depth: 0" in workflow
    assert "persist-credentials: false" in workflow
    assert (
        'PYTHONPATH="$GITHUB_WORKSPACE/units/tooling/src" python3 -m homelab.tooling.cli classify-push'
        in workflow
    )
    assert "HOST: ${{ inputs.host }}" in workflow
    assert "ARTIFACT: ${{ inputs.artifact }}" in workflow
    assert "BEFORE: ${{ inputs.before }}" in workflow
    assert "SHA: ${{ inputs.sha }}" in workflow


def test_machine_tracked_excludes_the_user_units() -> None:
    tracked = machine_tracked(REPO)
    assert "units/hosts/server/image/Containerfile" in tracked
    assert not any(path.startswith(("units/user/", "units/dotfiles/")) for path in tracked)


def test_machine_tracked_excludes_grouped_user_units_in_git_fixture(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for relative in (
        "units/user/state/file",
        "units/dotfiles/work/state/file",
        "units/hosts/server/image/Containerfile",
    ):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-f", "."], check=True)
    tracked = machine_tracked(repo)
    assert "units/hosts/server/image/Containerfile" in tracked
    assert not any(path.startswith(("units/user/", "units/dotfiles/")) for path in tracked)
