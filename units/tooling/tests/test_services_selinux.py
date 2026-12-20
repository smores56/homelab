"""Behavior tests for the selinux-policy-converge boot helper."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def fixture(tmp_path: Path) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    modules = tmp_path / "modules"
    ports = tmp_path / "ports"
    log.write_text("", encoding="utf-8")
    modules.write_text("", encoding="utf-8")
    ports.write_text("", encoding="utf-8")
    write_stub(
        bin_dir / "semodule",
        f"""#!/bin/sh
set -u
printf 'semodule %s\\n' "$*" >> "{log}"
case ${{1:-}} in
  -lfull) cat "{modules}" ;;
  --refresh) exit 0 ;;
  -X)
    [ "$#" -ge 4 ] || exit 64
    [ "${{FAKE_SEMODULE_FAIL:-}}" = refresh ] && exit 9
    exit 0
    ;;
  *) exit 64 ;;
esac
""",
    )
    write_stub(
        bin_dir / "semanage",
        f"""#!/bin/sh
set -u
printf 'semanage %s\\n' "$*" >> "{log}"
[ "${{1:-}}" = port ] || exit 64
case ${{2:-}} in
  -l) cat "{ports}" ;;
  -a)
    if [ -n "${{ADD_FAIL:-}}" ] && case " $* " in *" $ADD_FAIL "*) true;; *) false;; esac; then
      exit 1
    fi
    ;;
  -m) ;;
  *) exit 64 ;;
esac
""",
    )
    return {
        "tmp": tmp_path,
        "log": log,
        "modules": modules,
        "ports": ports,
    }


def run_helper(
    fixture: dict[str, Path], mode: str, **extra: str
) -> subprocess.CompletedProcess[str]:
    bin_dir = Path(fixture["tmp"]) / "bin"
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "MODULE_LISTING": str(fixture["modules"]),
        "PORT_LISTING": str(fixture["ports"]),
    }
    env.update(extra)
    return run_cli("selinux-policy-converge", mode, env=env)


def test_converged_module_store_is_read_once_and_never_written(
    fixture: dict[str, Path],
) -> None:
    Path(fixture["modules"]).write_text(
        "400\thomelab\t1.0\n100\tcontainer\t1.0\n", encoding="utf-8"
    )
    result = run_helper(fixture, "module")
    assert result.returncode == 0, result.stderr
    assert Path(fixture["log"]).read_text(encoding="utf-8").splitlines() == ["semodule -lfull"]
    assert result.stdout == "" and result.stderr == ""


def test_missing_homelab_is_installed_and_stale_map_removed(
    fixture: dict[str, Path],
) -> None:
    Path(fixture["modules"]).write_text(
        "100\thomelab\t1.0\n400\tagent-nvidia-map\t1.0\n", encoding="utf-8"
    )
    result = run_helper(fixture, "module")
    assert result.returncode == 0, result.stderr
    expected = [
        "semodule -lfull",
        "semodule -X 100 -r homelab",
        "semodule -X 400 -r agent-nvidia-map",
        "semodule -X 400 -i /usr/share/selinux/homelab/homelab.cil",
        "semodule --refresh",
    ]
    assert Path(fixture["log"]).read_text(encoding="utf-8").splitlines() == expected
    assert "removing homelab at priority 100" in result.stderr
    assert "removing obsolete agent-nvidia-map at priority 400" in result.stderr


def test_obsolete_map_is_retired_without_reinstalling_homelab(
    fixture: dict[str, Path],
) -> None:
    Path(fixture["modules"]).write_text(
        "400\thomelab\t1.0\n100\tagent-nvidia-map\t1.0\n", encoding="utf-8"
    )
    result = run_helper(fixture, "module")
    assert result.returncode == 0, result.stderr
    expected = [
        "semodule -lfull",
        "semodule -X 100 -r agent-nvidia-map",
        "semodule --refresh",
    ]
    assert Path(fixture["log"]).read_text(encoding="utf-8").splitlines() == expected


def test_module_repair_failure_propagates_without_refresh(fixture: dict[str, Path]) -> None:
    Path(fixture["modules"]).write_text("100\thomelab\t1.0\n", encoding="utf-8")
    result = run_helper(fixture, "module", FAKE_SEMODULE_FAIL="refresh")
    assert result.returncode != 0
    assert "semodule --refresh" not in Path(fixture["log"]).read_text(encoding="utf-8")


def test_converged_port_store_is_read_once_and_never_written(
    fixture: dict[str, Path],
) -> None:
    Path(fixture["ports"]).write_text(
        "SELinux Port Type              Proto    Port Number\n"
        "\n"
        "http_port_t                    tcp      80, 443, 8385, 8384\n",
        encoding="utf-8",
    )
    result = run_helper(fixture, "ports")
    assert result.returncode == 0, result.stderr
    assert Path(fixture["log"]).read_text(encoding="utf-8").splitlines() == ["semanage port -l"]
    assert result.stdout == "" and result.stderr == ""


def test_missing_port_labels_take_add_in_declared_order(fixture: dict[str, Path]) -> None:
    Path(fixture["ports"]).write_text(
        "http_port_t                    tcp      80, 443\n", encoding="utf-8"
    )
    result = run_helper(fixture, "ports")
    assert result.returncode == 0, result.stderr
    assert Path(fixture["log"]).read_text(encoding="utf-8").splitlines() == [
        "semanage port -l",
        "semanage port -a -t http_port_t -p tcp 8385",
        "semanage port -a -t http_port_t -p tcp 8384",
    ]


def test_defined_elsewhere_falls_through_to_modify(fixture: dict[str, Path]) -> None:
    Path(fixture["ports"]).write_text(
        "http_port_t                    tcp      80, 443, 8384\n"
        "unreserved_port_t              tcp      8385\n",
        encoding="utf-8",
    )
    result = run_helper(fixture, "ports", ADD_FAIL="8385")
    assert result.returncode == 0, result.stderr
    log = Path(fixture["log"]).read_text(encoding="utf-8")
    assert log.splitlines() == [
        "semanage port -l",
        "semanage port -a -t http_port_t -p tcp 8385",
        "semanage port -m -t http_port_t -p tcp 8385",
    ]
    assert "8384" not in log


def test_unknown_mode_is_a_usage_error_not_a_write(fixture: dict[str, Path]) -> None:
    result = run_helper(fixture, "nope")
    assert result.returncode == 2
    assert "usage: selinux-policy-converge module|ports" in result.stderr
    assert Path(fixture["log"]).read_text(encoding="utf-8") == ""


def test_boot_units_invoke_the_helper_with_their_mode_and_order() -> None:
    module_unit = (REPO / "units/hosts/server/state/systemd/selinux-nvidia-map.service").read_text(
        encoding="utf-8"
    )
    port_unit = (REPO / "units/hosts/server/state/systemd/selinux-caddy-proxy.service").read_text(
        encoding="utf-8"
    )
    containerfile = (REPO / "units/hosts/server/image/Containerfile").read_text(encoding="utf-8")
    assert "ExecStart=/usr/libexec/selinux-policy-converge module" in module_unit
    assert "Before=agent-model.service" in module_unit
    assert "ExecStart=/usr/libexec/selinux-policy-converge ports" in port_unit
    assert "Before=syncthing-gui-proxy.service" in port_unit
    assert "After=selinux-nvidia-map.service" in port_unit
    assert "selinux-nvidia-map.service" in containerfile
    assert "selinux-caddy-proxy.service" in containerfile
