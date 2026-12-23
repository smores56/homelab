"""Focused behavior tests for the Raspberry Pi OS Lite Tang bootstrap."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import textwrap
from collections.abc import Mapping
from pathlib import Path

UNIT = Path(__file__).resolve().parents[1]
BOOTSTRAP = UNIT / "state/scripts/bootstrap.sh"
CONFIG = UNIT / "state/config"
CHECK = UNIT / "state/scripts/check.sh"

SIGNING_KEY = {
    "alg": "ES512",
    "crv": "P-521",
    "key_ops": ["sign", "verify"],
    "kty": "EC",
    "x": "AfXhF3hF3iJWcRTca7lrK0Pcp4JoFbnCMvVTs0NrSPG5Kj1iH",
    "y": "ADuu6MOER_hsrBhNwzXUgA9iAkyzXh3vqv1ZAiwQm7ekdkXn",
}
EXCHANGE_KEY = {
    "alg": "ECMR",
    "crv": "P-521",
    "key_ops": ["deriveKey"],
    "kty": "EC",
    "x": "AfXhF3hF3iJWcRTca7lrK0Pcp4JoFbnCMvVTs0NrSPG5Kj1iA",
    "y": "ADuu6MOER_hsrBhNwzXUgA9iAkyzXh3vqv1ZAiwQm7ekdkXnB",
}


def jwk_thumbprint(key: Mapping[str, object]) -> str:
    kty = key["kty"]
    if kty == "EC":
        canonical = {
            "crv": key["crv"],
            "kty": kty,
            "x": key["x"],
            "y": key["y"],
        }
    else:
        raise AssertionError("test fixture only defines EC keys")
    payload = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode()
    digest = hashlib.sha256(payload).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


SIGNING_THUMBPRINT = jwk_thumbprint(SIGNING_KEY)
EXCHANGE_THUMBPRINT = jwk_thumbprint(EXCHANGE_KEY)


def write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def make_stub(
    root: Path,
    name: str,
    body: str,
) -> None:
    stub_dir = root / "bin"
    stub_dir.mkdir(exist_ok=True)
    write_executable(stub_dir / name, body)


def keygen_stub() -> str:
    signing_json = json.dumps(SIGNING_KEY, separators=(",", ":"))
    exchange_json = json.dumps(EXCHANGE_KEY, separators=(",", ":"))
    return textwrap.dedent(
        f"""\
        #!/bin/sh
        set -eu
        printf 'tangd-keygen %s\\n' "$*" >> "$TEST_LOG/tangd-keygen"
        dir=$1
        mkdir -p "$dir"
        printf '%s\\n' '{signing_json}' > "$dir/{SIGNING_THUMBPRINT}.jwk"
        printf '%s\\n' '{exchange_json}' > "$dir/{EXCHANGE_THUMBPRINT}.jwk"
        """
    )


def setup_fixture(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    root = tmp_path / "root"
    (root / "etc").mkdir(parents=True)
    (root / "etc/os-release").write_text(
        'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\n', encoding="utf-8"
    )
    (root / "etc/hosts").write_text("127.0.0.1 localhost\n", encoding="utf-8")
    log_dir = tmp_path / "log"
    log_dir.mkdir()
    for name, body in {
        "id": "#!/bin/sh\nprintf '0\\n'\n",
        "uname": "#!/bin/sh\nif [ \"$1\" = \"-m\" ]; then printf 'aarch64\\n'; else printf 'Linux\\n'; fi\n",
        "apt-get": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/apt-get"\n',
        "systemctl": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/systemctl"\n',
        "nft": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/nft"\n',
        "nmcli": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/nmcli"\n',
        "hostnamectl": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/hostnamectl"\n',
        "tailscale": '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$TEST_LOG/tailscale"\n',
        "tangd-keygen": keygen_stub(),
    }.items():
        make_stub(root, name, body)
    env = os.environ.copy()
    env["PATH"] = f"{root / 'bin'}:{env['PATH']}"
    env["TEST_LOG"] = str(log_dir)
    env["TANG_ROOT"] = str(root)
    return root, env


def run_bootstrap(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(BOOTSTRAP), "--config-dir", str(CONFIG), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def log_lines(root: Path, name: str) -> list[str]:
    path = root.parent / "log" / name
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def key_files(root: Path) -> dict[str, bytes]:
    keys_dir = root / "var/db/tang"
    return {path.name: path.read_bytes() for path in sorted(keys_dir.glob("*.jwk"))}


def backup_archive(extra_keys: dict[str, dict[str, object]] | None = None) -> bytes:
    keys = {
        f"{SIGNING_THUMBPRINT}.jwk": SIGNING_KEY,
        f"{EXCHANGE_THUMBPRINT}.jwk": EXCHANGE_KEY,
    }
    if extra_keys:
        keys.update(extra_keys)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for name, key in keys.items():
            data = json.dumps(key, separators=(",", ":")).encode()
            info = tarfile.TarInfo(f"./{name}")
            info.size = len(data)
            info.mode = 0o600
            archive.addfile(info, io.BytesIO(data))
    return base64.b64encode(raw.getvalue())


def test_fresh_bootstrap_generates_keys_once_and_prints_backup(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    proc = run_bootstrap(env)
    assert proc.returncode == 0, proc.stderr
    assert f"TANG_THUMBPRINT={SIGNING_THUMBPRINT}" in proc.stdout
    assert proc.stdout.count("TANG_KEYS_BASE64_BEGIN") == 1
    assert proc.stdout.count("TANG_KEYS_BASE64_END") == 1
    assert len(log_lines(root, "tangd-keygen")) == 1

    backup = re.search(
        r"TANG_KEYS_BASE64_BEGIN\n([A-Za-z0-9+/=]+)\nTANG_KEYS_BASE64_END", proc.stdout
    )
    assert backup is not None
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(backup.group(1))), mode="r:gz") as tar:
        names = sorted(member.name for member in tar.getmembers() if member.isfile())
    assert names == sorted([f"./{EXCHANGE_THUMBPRINT}.jwk", f"./{SIGNING_THUMBPRINT}.jwk"])
    assert (root / "etc/hostname").read_text().strip() == "smorespi"
    assert (root / "etc/nftables.conf").is_file()
    nm_dir = root / "etc/NetworkManager/system-connections"
    assert stat.S_IMODE(nm_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE((nm_dir / "homelab-eth0.nmconnection").stat().st_mode) == 0o600
    assert (
        stat.S_IMODE((root / "etc/ssh/sshd_config.d/10-homelab-tang.conf").stat().st_mode) == 0o644
    )
    assert (root / "etc/apt/apt.conf.d/20auto-upgrades").is_file()
    assert (root / "etc/apt/apt.conf.d/50unattended-upgrades").is_file()
    assert (root / "etc/systemd/system/tangd.socket.d/10-homelab.conf").is_file()
    keys_dir = root / "var/db/tang"
    assert stat.S_IMODE(keys_dir.stat().st_mode) == 0o750
    assert {stat.S_IMODE(path.stat().st_mode) for path in keys_dir.glob("*.jwk")} == {0o640}
    assert key_files(root) == {
        f"{SIGNING_THUMBPRINT}.jwk": (
            json.dumps(SIGNING_KEY, separators=(",", ":")) + "\n"
        ).encode(),
        f"{EXCHANGE_THUMBPRINT}.jwk": (
            json.dumps(EXCHANGE_KEY, separators=(",", ":")) + "\n"
        ).encode(),
    }
    apt_log = "\n".join(log_lines(root, "apt-get"))
    for package in ("tang", "nftables", "unattended-upgrades", "tailscale"):
        assert package in apt_log
    systemctl_log = log_lines(root, "systemctl")
    assert "enable --now unattended-upgrades.service" in systemctl_log
    assert "enable --now tailscaled.service" in systemctl_log
    assert "enable tangd.socket" in systemctl_log
    assert "restart tangd.socket" in systemctl_log
    assert "enable nftables.service" in systemctl_log
    assert "restart nftables.service" in systemctl_log
    assert "enable ssh.service" in systemctl_log
    assert any("-c -f " in line for line in log_lines(root, "nft"))
    assert any("homelab-eth0" in line for line in log_lines(root, "nmcli"))
    assert "set-hostname smorespi" in log_lines(root, "hostnamectl")
    assert not (root / "var/db/tang" / ".old.jwk").exists()


def test_rerun_keeps_existing_keys_and_does_not_reprint_backup(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    first = run_bootstrap(env)
    assert first.returncode == 0, first.stderr
    before = key_files(root)
    second = run_bootstrap(env)
    assert second.returncode == 0, second.stderr
    assert f"TANG_THUMBPRINT={SIGNING_THUMBPRINT}" in second.stdout
    assert "TANG_KEYS_BASE64_BEGIN" not in second.stdout
    assert len(log_lines(root, "tangd-keygen")) == 1
    assert key_files(root) == before


def test_restore_staged_keys_without_keygen(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    staged = tmp_path / "staged.b64"
    staged.write_bytes(backup_archive())
    proc = run_bootstrap(env, "--restore-keys", str(staged))
    assert proc.returncode == 0, proc.stderr
    assert f"TANG_THUMBPRINT={SIGNING_THUMBPRINT}" in proc.stdout
    assert "TANG_KEYS_BASE64_BEGIN" not in proc.stdout
    assert log_lines(root, "tangd-keygen") == []
    assert sorted(key_files(root)) == sorted(
        [f"{EXCHANGE_THUMBPRINT}.jwk", f"{SIGNING_THUMBPRINT}.jwk"]
    )


def test_restore_default_staged_boot_file(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    boot = root / "boot/firmware"
    boot.mkdir(parents=True)
    (boot / "tang-keys.tar.gz.b64").write_bytes(backup_archive())
    proc = run_bootstrap(env)
    assert proc.returncode == 0, proc.stderr
    assert log_lines(root, "tangd-keygen") == []
    assert f"{SIGNING_THUMBPRINT}.jwk" in key_files(root)


def test_restore_refuses_to_overwrite_existing_keys(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    first = run_bootstrap(env)
    assert first.returncode == 0, first.stderr
    before = key_files(root)
    staged = tmp_path / "staged.b64"
    staged.write_bytes(backup_archive())
    proc = run_bootstrap(env, "--restore-keys", str(staged))
    assert proc.returncode != 0
    assert "refusing to overwrite existing Tang keys" in proc.stderr
    assert len(log_lines(root, "tangd-keygen")) == 1
    assert key_files(root) == before


def test_wrong_architecture_or_missing_root_privilege_is_refused(tmp_path: Path) -> None:
    root, env = setup_fixture(tmp_path)
    wrong_arch = root / "bin/uname"
    write_executable(wrong_arch, "#!/bin/sh\nprintf 'x86_64\\n'\n")
    proc = run_bootstrap(env)
    assert proc.returncode != 0
    assert "requires 64-bit arm64" in proc.stderr
    assert log_lines(root, "apt-get") == []

    root2, env2 = setup_fixture(tmp_path / "second")
    write_executable(root2 / "bin/id", "#!/bin/sh\nprintf '1000\\n'\n")
    proc2 = run_bootstrap(env2)
    assert proc2.returncode != 0
    assert "run as root" in proc2.stderr


def test_static_check_script_passes_and_catches_a_mutated_rule(tmp_path: Path) -> None:
    proc = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert "all static checks passed" in proc.stdout

    copy = tmp_path / "tang"
    shutil.copytree(UNIT / "state", copy / "state")
    config = copy / "state/config/nftables.conf"
    config.write_text(
        config.read_text().replace("policy drop;", "policy accept;"), encoding="utf-8"
    )
    broken = subprocess.run(
        ["bash", str(copy / "state/scripts/check.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert broken.returncode != 0
    assert "nftables defaults to drop" in broken.stderr


def test_no_private_material_in_unit_tree() -> None:
    forbidden = re.compile(rb"BEGIN [A-Z ]*PRIVATE KEY|tskey-|AGE-SECRET-KEY")
    hits = [
        str(path.relative_to(UNIT))
        for path in sorted(UNIT.rglob("*"))
        if path.is_file()
        and "tests" not in path.relative_to(UNIT).parts
        and forbidden.search(path.read_bytes())
    ]
    assert hits == []


def test_nftables_config_is_accepted_by_nft_when_installed() -> None:
    nft = shutil.which("nft")
    if nft is None:
        return
    proc = subprocess.run(
        [nft, "-c", "-f", str(CONFIG / "nftables.conf")],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 and "Operation not permitted" in proc.stderr:
        return
    assert proc.returncode == 0, proc.stderr
