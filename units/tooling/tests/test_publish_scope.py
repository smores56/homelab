"""The publish split: one derivation decides boot and runtime scopes and callers."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling._publish import copy_sources, derive_scope, machine_tracked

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
        ("server", "boot", "units/hosts/server/image/modules.txt"),
        ("server", "boot", "units/hosts/server/image/fragments/host.Containerfile"),
        ("server", "boot", "units/platform/state/modules/Containerfile.in"),
        ("server", "boot", "units/platform/state/modules/core-boot/module.toml"),
        ("server", "boot", "units/platform/state/modules/hardware-nvidia/module.toml"),
        ("laptop", "neither", "units/platform/state/modules/hardware-nvidia/module.toml"),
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
        ("server", "neither", "units/materia/state/secrets/vault.yml"),
        ("server", "boot", "units/tooling/src/homelab/tooling/images.py"),
        ("server", "boot", "units/tooling/src/homelab/tooling/_publish.py"),
        ("server", "boot", "units/tooling/src/homelab/tooling/cli.py"),
        ("server", "boot", ".github/workflows/publish-bootc.yml"),
        ("server", "boot", ".github/workflows/publish.yml"),
        ("server", "boot", "units/tooling/src/homelab/tooling/ci_plan.py"),
        ("laptop", "both", ".github/workflows/publish.yml"),
        ("server", "boot", "units/platform/state/pins.env"),
        ("server", "boot", "units/python-base/image/Containerfile"),
        ("server", "neither", "units/python-base/README.md"),
        ("server", "neither", "units/materia/state/components/agent/agent-local.container"),
        ("server", "neither", "units/tooling/src/homelab/tooling/sysext_update.py"),
        ("server", "boot", "units/boot-helper/src/homelab/boot_helper/sysext_update.py"),
        ("server", "boot", "units/boot-helper/src/homelab/boot_helper/storage.py"),
        (
            "server",
            "boot",
            "units/platform/state/modules/boot-helper-runtime/scripts/deploy-page",
        ),
        ("server", "neither", "units/tooling/src/homelab/tooling/storage.py"),
        ("server", "neither", "units/hosts/laptop/state/sysext/build.sh"),
        ("server", "neither", ".github/workflows/publish-sysext.yml"),
        ("server", "neither", "units/hosts/server/state/sysext/payload.tsv"),
        ("server", "neither", "units/hosts/server/tests/test_check.py"),
        ("server", "boot", "units/hosts/server/state/scripts/update-restart.sh"),
        ("server", "neither", "units/tooling/tests/test_cli.py"),
        (
            "server",
            "neither",
            "units/agents/data-plane/src/homelab/data_plane/collectors/raw/browsing_sync.py",
        ),
        ("server", "neither", "units/homelab/src/homelab/core/proxy_core.py"),
        ("server", "neither", "units/secrets/tests/test_policy.py"),
        ("server", "neither", "docs/conventions.md"),
        ("edge", "boot", "units/hosts/edge/image/modules.txt"),
        ("tang", "boot", "units/hosts/tang/image/modules.txt"),
        ("laptop", "boot", "units/hosts/laptop/image/modules.txt"),
        ("laptop", "boot", "units/platform/state/modules/desktop-login/module.toml"),
        ("laptop", "boot", "units/hosts/laptop/state/rootfs/etc/profile"),
        ("laptop", "boot", "units/hosts/laptop/state/scripts/sysext-update.sh"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/build.sh"),
        ("laptop", "runtime", "units/hosts/laptop/state/sysext/stage.sh"),
        (
            "laptop",
            "both",
            "units/hosts/laptop/state/sysext/layers/laptop-session-apps/payload.tsv",
        ),
        (
            "laptop",
            "both",
            "units/hosts/laptop/state/sysext/layers/laptop-session-apps/usr/share/umbriel/config.toml",
        ),
        (
            "laptop",
            "both",
            "units/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/packages.txt",
        ),
        ("laptop", "both", "units/hosts/laptop/state/sysext/layers/laptop-network/tailscale.env"),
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


def test_each_host_boot_set_derives_from_its_module_selection() -> None:
    from homelab.tooling.modules import HOSTS, load_catalog, load_selection

    catalog = load_catalog(REPO)
    selected = {
        host: {module.name for module in load_selection(REPO, host, catalog)} for host in HOSTS
    }
    for host in HOSTS:
        scope = derive_scope(REPO, host)
        assert scope.scope_of(f"units/hosts/{host}/image/modules.txt") == "boot"
        assert scope.scope_of("units/platform/state/modules/Containerfile.in") == "boot"
        assert scope.scope_of(f"units/hosts/{host}/image/fragments/host.Containerfile") == "boot"
        for module in selected[host]:
            assert scope.scope_of(f"units/platform/state/modules/{module}/module.toml") == "boot"
        for module in set(catalog) - selected[host]:
            assert scope.scope_of(f"units/platform/state/modules/{module}/module.toml") == "neither"
    assert (
        derive_scope(REPO, "server").scope_of(
            "units/agents/data-plane/src/homelab/data_plane/__init__.py"
        )
        == "neither"
    )


def test_payload_rows_are_runtime() -> None:
    sources = []
    for manifest in sorted((REPO / "units/hosts/laptop/state/sysext/layers").glob("*/payload.tsv")):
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
    # Layer files are both runtime payload sources and image build inputs: the
    # image generates its layer config from the same manifest tree.
    assert {row["scope"] for row in doc["paths"]} == {"both"}


def test_sets_only_laptop_has_a_runtime_set() -> None:
    laptop = run_cli(["publish-scope", "--sets", "--host", "laptop"])
    assert laptop.returncode == 0
    assert "boot\tunits/hosts/laptop/image/modules.txt\n" in laptop.stdout
    assert "boot\tunits/platform/state/modules/Containerfile.in\n" in laptop.stdout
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
    assert "\truntime\tunits/hosts/server/state/sysext" not in server.stdout


def test_each_host_has_a_valid_publish_scope() -> None:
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


def test_unknown_host_is_refused() -> None:
    proc = run_cli(["publish-scope", "--check", "--host", "nas"])
    assert proc.returncode == 2
    assert "publish-scope: unknown host: nas" in proc.stderr


def test_paths_file_and_json(tmp_path: Path) -> None:
    paths = tmp_path / "paths"
    paths.write_text(
        "units/hosts/laptop/image/modules.txt\n"
        "units/hosts/laptop/state/sysext/build.sh\n"
        "units/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/packages.txt\n"
        "docs/conventions.md\n"
        "no/such/path\n",
        encoding="utf-8",
    )
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(paths)])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "boot\tunits/hosts/laptop/image/modules.txt" in lines
    assert "runtime\tunits/hosts/laptop/state/sysext/build.sh" in lines
    assert (
        "both\tunits/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/packages.txt" in lines
    )
    assert "neither\tdocs/conventions.md" in lines
    assert "neither\tno/such/path" in lines

    no_newline = tmp_path / "no-newline"
    no_newline.write_text("units/hosts/laptop/image/modules.txt", encoding="utf-8")
    proc = run_cli(["publish-scope", "--host", "laptop", "--paths", str(no_newline)])
    assert proc.returncode == 0
    assert proc.stdout == "boot\tunits/hosts/laptop/image/modules.txt\n"

    proc = run_cli(
        ["publish-scope", "--host", "laptop", "--paths", "-", "--json"],
        input_text=paths.read_text(encoding="utf-8"),
    )
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["host"] == "laptop"
    assert doc["counts"] == {"boot": 1, "runtime": 1, "both": 1, "neither": 2}
    scopes = {row["path"]: row["scope"] for row in doc["paths"]}
    assert scopes["units/hosts/laptop/image/modules.txt"] == "boot"
    assert scopes["units/hosts/laptop/state/sysext/build.sh"] == "runtime"
    assert (
        scopes["units/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/packages.txt"]
        == "both"
    )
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
    good = tmp_path / "publish.yml"
    good.write_text(
        "jobs:\n"
        "  plan:\n"
        "    steps:\n"
        "      - run: python3 -m homelab.tooling.cli plan-publish\n"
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
    assert "units/hosts/server/image/modules.txt" in tracked
    assert not any(path.startswith("units/dotfiles/") for path in tracked)
    assert not any(
        path.startswith("units/hosts/") and "/state/dotfiles/" in path for path in tracked
    )


def test_machine_tracked_excludes_grouped_user_units_in_git_fixture(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for relative in (
        "units/dotfiles/work/state/file",
        "units/hosts/laptop/state/dotfiles/desktop-linux/home/file",
        "units/hosts/work/state/dotfiles/work/mise.work.toml",
        "units/hosts/server/image/modules.txt",
    ):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-f", "."], check=True)
    tracked = machine_tracked(repo)
    assert "units/hosts/server/image/modules.txt" in tracked
    assert not any(path.startswith("units/dotfiles/") for path in tracked)
    assert not any(
        path.startswith("units/hosts/") and "/state/dotfiles/" in path for path in tracked
    )
