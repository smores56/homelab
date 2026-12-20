"""Ignition rendering keeps the operator values and refuses missing inputs."""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
import shutil
import stat
import subprocess
import urllib.parse
from pathlib import Path

import pytest
from homelab.tooling import tang_scripts

TANG = Path("units/hosts/tang")
TEMPLATE = TANG / "state/ignition/tang.bu"
KEY_ONE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOne homelab-fixture-one"
KEY_TWO = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureTwo homelab-fixture-two"
KEY_FIXTURE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOnlyForButaneValidation homelab-fixture"
SYNTHETIC_HASH = "$6$synthetic$" + ("a" * 86)
PSK_FIXTURE = "synthetic-smoresnet-psk"


def butane_path_or_skip() -> str:
    path = shutil.which(os.environ.get("BUTANE") or "butane")
    if path is None:
        pytest.skip("butane is not installed on this host")
    return path


def inline_text(entry: dict[str, object]) -> str:
    contents = entry.get("contents", {})
    source = contents.get("source", "") if isinstance(contents, dict) else ""
    if source.startswith("data:;base64,"):
        raw = base64.b64decode(source[len("data:;base64,") :])
        return gzip.decompress(raw).decode() if raw[:2] == b"\x1f\x8b" else raw.decode()
    if source.startswith("data:,"):
        return urllib.parse.unquote(source[len("data:,") :])
    return ""


def make_operator_dir(root: Path, *, keys: list[str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "piv-9a-key").write_text(
        "".join(f"{key}\n" for key in (keys if keys is not None else [KEY_ONE, KEY_TWO])),
        encoding="utf-8",
    )
    (root / "wifi-psk").write_text(PSK_FIXTURE + "\n", encoding="utf-8")
    (root / "password-hash").write_text(SYNTHETIC_HASH + "\n", encoding="utf-8")
    return root


def test_template_carries_every_operator_placeholder(repo_root: Path) -> None:
    template = (repo_root / TEMPLATE).read_text()
    for placeholder in ("__SMORES_PIV_9A_KEY__", "__SMORESNET_PSK__", "__SMORES_PASSWORD_HASH__"):
        assert placeholder in template


def test_butane_renders_the_tang_ignition_from_substituted_values(
    repo_root: Path, tmp_path: Path
) -> None:
    butane = butane_path_or_skip()
    work = tmp_path / "tang.bu"
    work.write_text(
        (repo_root / TEMPLATE)
        .read_text()
        .replace("__SMORES_PIV_9A_KEY__", KEY_FIXTURE)
        .replace("__SMORESNET_PSK__", PSK_FIXTURE)
        .replace("__SMORES_PASSWORD_HASH__", SYNTHETIC_HASH),
        encoding="utf-8",
    )
    out = tmp_path / "tang.ign"
    proc = subprocess.run(
        [butane, "--pretty", "--strict", str(work)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out.write_text(proc.stdout, encoding="utf-8")
    text = out.read_text()
    config = json.loads(text)
    problems: list[str] = []

    users = config.get("passwd", {}).get("users", [])
    if [user.get("name") for user in users] != ["smores"]:
        problems.append(f"accounts are {[user.get('name') for user in users]}, want ['smores']")
    else:
        user = users[0]
        if user.get("passwordHash") != SYNTHETIC_HASH:
            problems.append("passwordHash is not the substituted hash")
        if user.get("sshAuthorizedKeys") != [KEY_FIXTURE]:
            problems.append("sshAuthorizedKeys is not the PIV key")

    files = {entry.get("path"): entry for entry in config.get("storage", {}).get("files", [])}
    wifi = files.get("/etc/NetworkManager/system-connections/SmoresNet.nmconnection")
    if wifi is None:
        problems.append("the SmoresNet keyfile is missing")
    else:
        inline = inline_text(wifi)
        for want in ("zone=lan", f"psk={PSK_FIXTURE}"):
            if want not in inline:
                problems.append(f"the SmoresNet keyfile does not carry {want}")

    units = {unit.get("name"): unit for unit in config.get("systemd", {}).get("units", [])}
    for name in ("sshd.service", "tangd.socket"):
        if not units.get(name, {}).get("enabled"):
            problems.append(f"{name} is not enabled")
    if re.search(r"__[A-Z0-9_]+__", text):
        problems.append("an operator placeholder is still in the rendered document")
    assert problems == []


def test_renderer_writes_ignition_from_operator_inputs(repo_root: Path, tmp_path: Path) -> None:
    butane_path_or_skip()
    host = tmp_path / "host"
    (host / "ignition").mkdir(parents=True)
    shutil.copy2(repo_root / TEMPLATE, host / "ignition/tang.bu")
    operator = make_operator_dir(tmp_path / "operator")
    output = tmp_path / "tang.ign"
    result = tang_scripts.render_ignition(
        ["--operator-dir", str(operator), "--output", str(output)],
        host_dir=host,
    )
    assert result == 0
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    text = output.read_text(encoding="utf-8")
    assert not re.search(r"__[A-Z0-9_]+__", text)
    config = json.loads(text)
    users = config["passwd"]["users"]
    assert [user["name"] for user in users] == ["smores"]
    assert users[0]["passwordHash"] == SYNTHETIC_HASH
    assert users[0]["sshAuthorizedKeys"] == [KEY_ONE, KEY_TWO]
    files = {entry["path"]: entry for entry in config["storage"]["files"]}
    inline = inline_text(files["/etc/NetworkManager/system-connections/SmoresNet.nmconnection"])
    assert "zone=lan" in inline
    assert f"psk={PSK_FIXTURE}" in inline


def test_renderer_refuses_missing_operator_input(
    repo_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    host = tmp_path / "host"
    (host / "ignition").mkdir(parents=True)
    shutil.copy2(repo_root / TEMPLATE, host / "ignition/tang.bu")
    empty = tmp_path / "no-inputs"
    empty.mkdir()
    output = tmp_path / "never.ign"
    result = tang_scripts.render_ignition(
        ["--operator-dir", str(empty), "--output", str(output)],
        host_dir=host,
    )
    captured = capsys.readouterr()
    assert result == 1
    assert "missing or empty operator input" in captured.err
    assert "piv-9a-key" in captured.err
    assert not output.exists()
