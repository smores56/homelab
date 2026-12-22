"""Boot-contract helper runtime boundaries and build-context rendering invariants."""

from __future__ import annotations

import ast
import os
import subprocess
from pathlib import Path

from homelab.boot_helper.cli import COMMANDS

REPO = Path(__file__).resolve().parents[3]
HELPER_SRC = REPO / "units/boot-helper/src/homelab/boot_helper"
SCRIPTS = REPO / "units/platform/state/modules/boot-helper-runtime/scripts"
EXPECTED_COMMANDS = {
    "access-lockdown",
    "apply-cache-quota",
    "data-health",
    "firewall",
    "fix-crypttab",
    "init-data-luks",
    "init-zpool",
    "open-hdd",
    "selinux-policy-converge",
    "sops-decrypt",
    "ssh-agent-sock",
    "storage-layout",
    "sysext-update",
    "user-password",
    "warpgate-access",
    "zfs-ready",
}
DEV_ONLY_COMMANDS = {"agent-config-seed", "syncthing-hostcheck"}


def test_helper_cli_exposes_only_the_boot_contract_commands() -> None:
    assert set(COMMANDS) == EXPECTED_COMMANDS
    assert not (DEV_ONLY_COMMANDS & set(COMMANDS))


def test_helper_package_is_stdlib_only_and_does_not_import_tooling_or_checks() -> None:
    for path in sorted(HELPER_SRC.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                modules = [node.module or ""]
            else:
                continue
            for module in modules:
                assert not module.startswith(("homelab.tooling", "homelab.platform")), (
                    path.name,
                    module,
                )
                assert not module.startswith("homelab.") or module.startswith(
                    "homelab.boot_helper"
                ), (path.name, module)


def test_static_runtime_scripts_are_shell_without_python_or_tooling() -> None:
    path = SCRIPTS / "deploy-page"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert "homelab.tooling" not in text
    assert "venv/bin/python" not in text
    assert os.access(path, os.X_OK)
    # The boot image no longer renders or carries the runtime secrets index.
    assert not (SCRIPTS / "secrets-index").exists()


def test_deploy_page_shell_pages_through_curl_config(tmp_path: Path) -> None:
    script = SCRIPTS / "deploy-page"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(
        "#!/bin/sh\n"
        'while [ "$#" -gt 0 ]; do\n'
        "  case $1 in\n"
        '    --config) shift; cat >"$STUB_DIR/config" ;;\n'
        '    --data-binary) shift; cp "${1#@}" "$STUB_DIR/body" ;;\n'
        "  esac\n"
        "  shift\n"
        "done\n",
        encoding="utf-8",
    )
    curl.chmod(0o755)
    document = tmp_path / "notifications.yaml"
    document.write_text("smortress-deploy: https://hc.invalid/ping/deploy\n", encoding="utf-8")
    systemctl = bin_dir / "systemctl"
    systemctl.write_text("#!/bin/sh\nprintf 'failed detail\\n'\n", encoding="utf-8")
    systemctl.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "DEPLOY_PING_KEY": "smortress-deploy",
        "DEPLOY_PING_SECRET": str(document),
        "DEPLOY_CURL_BIN": str(curl),
        "DEPLOY_SYSTEMCTL_BIN": str(systemctl),
    }
    ok = subprocess.run(
        [str(script), "--ok", "image-update.service"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    assert 'url = "https://hc.invalid/ping/deploy"' in (tmp_path / "config").read_text()
    assert (tmp_path / "body").read_text() == "image-update.service ok\n"
    failed = subprocess.run(
        [str(script), "--fail", "image-update.service"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode == 0, failed.stderr
    assert 'url = "https://hc.invalid/ping/deploy/fail"' in (tmp_path / "config").read_text()
    body = (tmp_path / "body").read_text()
    assert body.startswith("image-update.service failed\n\n")
    assert "failed detail" in body
