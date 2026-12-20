"""Behavior tests for the Tang script commands."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest
from homelab.tooling import tang_scripts

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]

SIGNING_THP = "9zCJgoh544L7g3JzABp_Ypp0K7s31cYB5Eh1NiuRUVE"
EXCHANGE_THP = "_yhz0I6vSGupRMsRm0iqjyKSgo3LPkeZAwgkBQ7mnKM"
SIGNING_JWK = {
    "alg": "ES512",
    "crv": "P-521",
    "d": "ANF04zfIVxNldUi3xBgJnuIxLoXIxkBna13yXHg4AZ6ZAnsUJOjSDEM5ffFE77LOzQBZAAfV-Z6FFeH9c9GNH15h",
    "key_ops": ["sign", "verify"],
    "kty": "EC",
    "x": "AFtTx0lQyEyhofuF5b08vskNAhxTRwapc1d3DfUSu2QVm2Ug3VPB8RStOkepQ5BHpak12n_vYpe9tXqK30YbM2MI",
    "y": "ARvBXebens3f14B5n2g-4P1F60t0tWK7exIdSbiPcpHhdH_KulT0kZHKgRlnklDbcZRDLE-0MZOhLjmmLToJtUIy",
}
EXCHANGE_JWK = {
    "alg": "ECMR",
    "crv": "P-521",
    "d": "ACrmjv0t1j3lppaA_xPk8IrgXfHm4uhAXCwm6Co_2anjiW9c2GTxME37TXYR7HD72nzINRPJ6GjgcoX1WbLgXDSp",
    "key_ops": ["deriveKey"],
    "kty": "EC",
    "x": "AfXhF3hF3iJWcRTca7lrK0Pcp4JoFbnCMvVTs0NrSPG5Kj1iHQjzlyL1vckvhNuKEXtFl4iCg0iyTLqNEPtLgK0u",
    "y": "ADuu6MOER_hsrBhNwzXUgA9iAkyzXh3vqv1ZAiwQm7ekdkXnTA6AFdEwO5gvFqLpRL-cFVhVid6_CAkjntQNzS6v",
}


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


def staged_keys(directory: Path, signing_name: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / signing_name).write_text(json.dumps(SIGNING_JWK), encoding="utf-8")
    (directory / f"{EXCHANGE_THP}.jwk").write_text(json.dumps(EXCHANGE_JWK), encoding="utf-8")


# --- expected-thumbprint ----------------------------------------------------


def test_thumbprint_matches_the_known_key_set() -> None:
    assert tang_scripts.thumbprint(SIGNING_JWK) == SIGNING_THP
    assert tang_scripts.thumbprint(EXCHANGE_JWK) == EXCHANGE_THP
    assert tang_scripts.can_sign(SIGNING_JWK)
    assert not tang_scripts.can_sign(EXCHANGE_JWK)


def test_thumbprint_check_ties_signing_key_to_expected_file(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected = tmp_path / "expected"
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    result = run_cli(
        "expected-thumbprint",
        "--keys-dir",
        str(keys),
        "--expected",
        str(expected),
    )
    assert result.returncode == 0, result.stderr
    assert f"{SIGNING_THP} matches {SIGNING_THP}.jwk" in result.stdout


def test_thumbprint_check_trims_expected_whitespace(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected = tmp_path / "expected"
    expected.write_text(f"  {SIGNING_THP}\n\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 0, result.stderr


def test_thumbprint_check_refuses_unadvertised_exchange_pin(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected = tmp_path / "expected"
    expected.write_text(f"{EXCHANGE_THP}\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 1
    assert f"advertised signing keys carry {SIGNING_THP}" in result.stderr


def test_thumbprint_check_refuses_misnamed_key(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    staged_keys(keys, "renamed.jwk")
    expected = tmp_path / "expected"
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 1
    assert f"renamed.jwk is named renamed but its thumbprint is {SIGNING_THP}" in result.stderr


def test_thumbprint_check_ignores_hidden_rotated_key(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    staged_keys(keys, f".{SIGNING_THP}.jwk")
    expected = tmp_path / "expected"
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 1
    assert "no advertised signing key" in result.stderr


@pytest.mark.parametrize(
    ("jwk", "message"),
    [
        ({"kty": "OKP"}, "unsupported key type"),
        ({"kty": "EC", "crv": "P-521", "x": "a"}, "missing y"),
    ],
)
def test_thumbprint_rejects_unsupported_or_incomplete_keys(
    jwk: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        tang_scripts.thumbprint(jwk)


def test_thumbprint_check_reports_missing_keys_empty_expected_and_bad_json(tmp_path: Path) -> None:
    keys = tmp_path / "empty-keys"
    keys.mkdir()
    expected = tmp_path / "expected"
    expected.write_text(f"{SIGNING_THP}\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 1 and "no .jwk files" in result.stderr

    keys = tmp_path / "keys"
    staged_keys(keys, f"{SIGNING_THP}.jwk")
    expected.write_text("\n", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(keys), "--expected", str(expected))
    assert result.returncode == 1 and "is empty" in result.stderr

    result = run_cli(
        "expected-thumbprint", "--keys-dir", str(keys), "--expected", str(tmp_path / "missing")
    )
    assert result.returncode == 1 and "cannot read" in result.stderr

    bad = tmp_path / "bad-keys"
    bad.mkdir()
    (bad / "x.jwk").write_text("{not json", encoding="utf-8")
    result = run_cli("expected-thumbprint", "--keys-dir", str(bad), "--expected", str(expected))
    assert result.returncode == 1 and "cannot read" in result.stderr


# --- tang-render-ignition ---------------------------------------------------

SYNTHETIC_HASH = "$6$synthetic$" + ("a" * 86)
KEY_ONE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOne homelab-fixture-one"
KEY_TWO = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureTwo homelab-fixture-two"


def make_operator_dir(
    root: Path,
    *,
    keys: list[str] | None = None,
    psk: str = "synthetic-smoresnet-psk",
    password_hash: str = SYNTHETIC_HASH,
) -> Path:
    directory = root
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "piv-9a-key").write_text(
        "".join(f"{key}\n" for key in (keys if keys is not None else [KEY_ONE, KEY_TWO])),
        encoding="utf-8",
    )
    (directory / "wifi-psk").write_text(psk + "\n", encoding="utf-8")
    (directory / "password-hash").write_text(password_hash + "\n", encoding="utf-8")
    return directory


def butane_path_or_skip() -> str:
    path = shutil.which(os.environ.get("BUTANE") or "butane")
    if path is None:
        pytest.skip("butane is not installed on this host")
    return path


def inspect_inline(entry: dict[str, object]) -> str:
    contents = entry.get("contents", {})
    source = contents.get("source", "") if isinstance(contents, dict) else ""
    if source.startswith("data:;base64,"):
        raw = base64.b64decode(source[len("data:;base64,") :])
        return gzip.decompress(raw).decode() if raw[:2] == b"\x1f\x8b" else raw.decode()
    if source.startswith("data:,"):
        return urllib.parse.unquote(source[len("data:,") :])
    return ""


def test_renderer_writes_ignition_from_operator_inputs(tmp_path: Path) -> None:
    butane_path_or_skip()
    operator = make_operator_dir(tmp_path / "operator")
    output = tmp_path / "tang.ign"
    result = run_cli(
        "tang-render-ignition",
        "--operator-dir",
        str(operator),
        "--output",
        str(output),
    )
    assert result.returncode == 0, result.stderr
    assert f"wrote {output}" in result.stderr
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    text = output.read_text(encoding="utf-8")
    assert not re.search(r"__[A-Z0-9_]+__", text)
    config = json.loads(text)
    users = config["passwd"]["users"]
    assert [user["name"] for user in users] == ["smores"]
    assert users[0]["passwordHash"] == SYNTHETIC_HASH
    assert users[0]["sshAuthorizedKeys"] == [KEY_ONE, KEY_TWO]
    files = {entry["path"]: entry for entry in config["storage"]["files"]}
    wifi = files["/etc/NetworkManager/system-connections/SmoresNet.nmconnection"]
    inline = inspect_inline(wifi)
    assert "zone=lan" in inline and "psk=synthetic-smoresnet-psk" in inline


def test_renderer_check_validates_without_writing(tmp_path: Path) -> None:
    butane_path_or_skip()
    operator = make_operator_dir(tmp_path / "operator")
    output = tmp_path / "never.ign"
    result = run_cli(
        "tang-render-ignition",
        "--check",
        "--operator-dir",
        str(operator),
        "--output",
        str(output),
    )
    assert result.returncode == 0, result.stderr
    assert "butane accepted units/hosts/tang/state/ignition/tang.bu" in result.stderr
    assert not output.exists()


def test_renderer_refuses_missing_operator_input(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    result = run_cli(
        "tang-render-ignition",
        "--operator-dir",
        str(empty),
        "--output",
        str(tmp_path / "never.ign"),
    )
    assert result.returncode == 1
    assert "missing or empty operator input" in result.stderr
    assert "piv-9a-key" in result.stderr
    assert not (tmp_path / "never.ign").exists()


def test_renderer_reports_missing_butane(tmp_path: Path) -> None:
    operator = make_operator_dir(tmp_path / "operator")
    result = run_cli(
        "tang-render-ignition",
        "--operator-dir",
        str(operator),
        "--output",
        str(tmp_path / "never.ign"),
        env={"BUTANE": str(tmp_path / "no-such-butane")},
    )
    assert result.returncode == 1
    assert "butane is not installed; install butane or set BUTANE" in result.stderr


@pytest.mark.parametrize(
    ("mutation", "message", "secret_marker"),
    [
        ("no_keys", "piv-9a-key holds no public key", None),
        ("bad_key", "not an ssh-ed25519 public key", None),
        ("quote_key", "an ssh public key comment may not carry a single quote", None),
        ("short_psk", "wifi-psk must be 8-63 characters or 64 hex digits", "short"),
        ("multiline_psk", "wifi-psk must be one line", "lines"),
        ("nonhex_psk", "wifi-psk must be 8-63 characters or 64 hex digits", "z" * 64),
        ("bad_hash", "password-hash must be sha512crypt", "plaintext-password"),
    ],
)
def test_renderer_validates_values_without_leaking_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutation: str,
    message: str,
    secret_marker: str | None,
) -> None:
    keys = [KEY_ONE]
    psk = "synthetic-smoresnet-psk"
    password_hash = SYNTHETIC_HASH
    if mutation == "no_keys":
        keys = [""]
    elif mutation == "bad_key":
        keys = ["not-a-key"]
    elif mutation == "quote_key":
        keys = [KEY_ONE + "'"]
    elif mutation == "short_psk":
        psk = "short"
    elif mutation == "multiline_psk":
        psk = "two\nlines"
    elif mutation == "nonhex_psk":
        psk = "z" * 64
    elif mutation == "bad_hash":
        password_hash = "plaintext-password"

    operator = make_operator_dir(
        tmp_path / "operator",
        keys=keys,
        psk=psk,
        password_hash=password_hash,
    )
    monkeypatch.setenv("BUTANE", "/bin/true")
    result = tang_scripts.render_ignition(
        [
            "--operator-dir",
            str(operator),
            "--output",
            str(tmp_path / "never.ign"),
        ]
    )
    captured = capsys.readouterr()
    assert result == 1
    assert message in captured.err
    if secret_marker:
        assert secret_marker not in captured.err
        assert secret_marker not in captured.out


def test_renderer_refuses_broken_template_placeholders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BUTANE", "/bin/true")
    host = tmp_path / "host"
    (host / "ignition").mkdir(parents=True)
    operator = make_operator_dir(host / "ignition" / "operator")
    template = (REPO / "units/hosts/tang/state/ignition/tang.bu").read_text(encoding="utf-8")
    (host / "ignition" / "tang.bu").write_text(
        template.replace("        - __SMORES_PIV_9A_KEY__", "        - missing"),
        encoding="utf-8",
    )
    assert (
        tang_scripts.render_ignition(
            ["--operator-dir", str(operator), "--output", str(tmp_path / "out.ign")],
            host_dir=host,
        )
        == 1
    )
    captured = capsys.readouterr()
    assert "the template no longer carries one PIV key placeholder line" in captured.err

    (host / "ignition" / "tang.bu").write_text(
        template + "\n# __STILL_HERE__\n",
        encoding="utf-8",
    )
    assert (
        tang_scripts.render_ignition(
            ["--operator-dir", str(operator), "--output", str(tmp_path / "out.ign")],
            host_dir=host,
        )
        == 1
    )
    assert "an operator placeholder is still in the rendered document" in capsys.readouterr().err


def test_renderer_usage_and_missing_option_values(tmp_path: Path) -> None:
    help_result = run_cli("tang-render-ignition", "--help")
    assert help_result.returncode == 2
    assert "usage: homelab-tooling tang-render-ignition" in help_result.stderr
    unknown = run_cli("tang-render-ignition", "--unknown")
    assert unknown.returncode == 2
    missing = run_cli("tang-render-ignition", "--output")
    assert missing.returncode == 1
    assert "--output needs a value" in missing.stderr


# --- provision-sd -----------------------------------------------------------


def make_tang_host(
    root: Path,
    *,
    content: bytes,
    url: str = "https://download.example/Fedora-IoT-raw-1-20260101.0.aarch64.raw.xz",
    sha: str | None = None,
) -> Path:
    host = root / "host"
    (host / "ignition").mkdir(parents=True)
    (host / "pins.env").write_text(
        f"FEDORA_IOT_RAW_URL={url}\n"
        f"FEDORA_IOT_RAW_SHA256={sha if sha is not None else hashlib.sha256(content).hexdigest()}\n",
        encoding="utf-8",
    )
    shutil.copyfile(REPO / "units/hosts/tang/state/ignition/tang.bu", host / "ignition/tang.bu")
    make_operator_dir(host / "ignition/operator")
    return host


def make_provision_stubs(
    tmp_path: Path, *, content: bytes, installer_rc: str = "0"
) -> tuple[Path, Path, Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    curl_log = tmp_path / "curl.log"
    installer_log = tmp_path / "installer.log"
    installer_ignition = tmp_path / "installer-ignition"
    write_stub(
        bin_dir / "curl",
        f"""#!/bin/sh
printf '%s\\n' "$@" >> "{curl_log}"
printf '%s' '{content.decode("utf-8")}' > "{tmp_path / "download.bin.tmp"}"
out=
prev=
for arg in "$@"; do
  if [ "$prev" = "--output" ]; then out=$arg; fi
  prev=$arg
done
if [ "${{CURL_RC:-0}}" != "0" ]; then exit "${{CURL_RC:-0}}"; fi
if [ "${{CURL_BAD:-0}}" = "1" ]; then printf 'wrong bytes' > "$out"; exit 0; fi
cat "{tmp_path / "download.bin.tmp"}" > "$out"
""",
    )
    write_stub(
        bin_dir / "arm-image-installer",
        f"""#!/bin/sh
printf '%s\\n' "$@" > "{installer_log}"
for arg in "$@"; do
  case "$arg" in
    --ignition=*)
      ignition=${{arg#--ignition=}}
      if [ -s "$ignition" ]; then echo ok > "{installer_ignition}"; fi ;;
  esac
done
exit "{installer_rc}"
""",
    )
    write_stub(
        bin_dir / "butane",
        """#!/bin/sh
case " $* " in
  *" --check "*) exit 0 ;;
esac
printf '{"ignition":{"version":"3.4.0"}}\\n'
""",
    )
    return bin_dir, curl_log, installer_log, installer_ignition


def test_provision_verifies_before_writing_and_refuses_bad_checksum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content, sha="0" * 64)
    bin_dir, _, installer_log, _ = make_provision_stubs(tmp_path, content=content)
    image = tmp_path / "bad.raw.xz"
    image.write_bytes(b"wrong bytes")
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", str(tmp_path / "not-a-device")],
        host_dir=host,
    )
    assert result == 1
    assert "refusing to write" in capsys.readouterr().err
    assert not installer_log.exists()


def test_provision_verifies_only_without_media(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    image = tmp_path / "good.raw.xz"
    image.write_bytes(content)
    result = tang_scripts.provision_sd(["--image", str(image)], host_dir=host)
    captured = capsys.readouterr()
    assert result == 0
    assert f"verified {image}" in captured.err
    assert "no --media, so verification only" in captured.err
    assert not (tmp_path / "installer.log").exists()


def test_provision_refuses_missing_image_and_non_block_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    missing = tang_scripts.provision_sd(["--image", str(tmp_path / "absent")], host_dir=host)
    assert missing == 1
    assert "no image at" in capsys.readouterr().err

    image = tmp_path / "good.raw.xz"
    image.write_bytes(content)
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", str(tmp_path / "not-a-device")], host_dir=host
    )
    assert result == 1
    assert "--media is not a block device" in capsys.readouterr().err


def test_provision_refuses_missing_installer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    image = tmp_path / "good.raw.xz"
    image.write_bytes(content)
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))
    monkeypatch.setattr(tang_scripts, "_is_block_device", lambda path: True)
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", "/dev/fake"], host_dir=host
    )
    assert result == 1
    assert "arm-image-installer is not installed" in capsys.readouterr().err


def test_provision_renders_ignition_and_embeds_it_in_the_card(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    image = tmp_path / "good.raw.xz"
    image.write_bytes(content)
    bin_dir, _, installer_log, installer_ignition = make_provision_stubs(tmp_path, content=content)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("BUTANE", "butane")
    monkeypatch.setattr(tang_scripts, "_is_block_device", lambda path: True)
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", "/dev/fake", "--target", "rpi4"],
        host_dir=host,
    )
    captured = capsys.readouterr()
    assert result == 0, captured.err
    assert "wrote /dev/fake; the installer embedded /ignition/config.ign" in captured.err
    args = installer_log.read_text(encoding="utf-8").splitlines()
    assert f"--image={image}" in args
    assert "--target=rpi4" in args
    assert "--media=/dev/fake" in args
    assert "--resizefs" in args
    ignition_arg = next(arg for arg in args if arg.startswith("--ignition="))
    assert installer_ignition.read_text(encoding="utf-8").strip() == "ok"
    assert not Path(ignition_arg.split("=", 1)[1]).exists()


def test_provision_propagates_installer_failure_and_render_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    image = tmp_path / "good.raw.xz"
    image.write_bytes(content)
    bin_dir, _, installer_log, _ = make_provision_stubs(tmp_path, content=content, installer_rc="9")
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("BUTANE", "butane")
    monkeypatch.setattr(tang_scripts, "_is_block_device", lambda path: True)
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", "/dev/fake"], host_dir=host
    )
    assert result == 9
    assert "provision-sd: wrote" not in capsys.readouterr().err
    assert installer_log.exists()

    (host / "ignition/operator/piv-9a-key").unlink()
    installer_log.unlink()
    result = tang_scripts.provision_sd(
        ["--image", str(image), "--media", "/dev/fake"], host_dir=host
    )
    assert result == 1
    assert "missing or empty operator input" in capsys.readouterr().err
    assert not installer_log.exists()


def test_provision_downloads_verifies_caches_and_removes_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"raw image bytes"
    host = make_tang_host(tmp_path, content=content)
    bin_dir, curl_log, _, _ = make_provision_stubs(tmp_path, content=content)
    cache_base = tmp_path / "cache"
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_base))
    result = tang_scripts.provision_sd([], host_dir=host)
    captured = capsys.readouterr()
    assert result == 0, captured.err
    cached = cache_base / "homelab-tang" / "Fedora-IoT-raw-1-20260101.0.aarch64.raw.xz"
    assert cached.read_bytes() == content
    assert not Path(f"{cached}.part").exists()
    assert "provision-sd: downloading" in captured.err
    calls = curl_log.read_text(encoding="utf-8").splitlines()
    assert calls[:7] == ["--fail", "--location", "--proto", "=https", "--retry", "3", "--output"]
    assert calls[7] == f"{cached}.part"
    assert calls[8].startswith("https://download.example/")

    first_count = len(calls)
    result = tang_scripts.provision_sd([], host_dir=host)
    assert result == 0
    assert len(curl_log.read_text(encoding="utf-8").splitlines()) == first_count


def test_provision_download_failure_bad_hash_and_bad_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = b"raw image bytes"
    bin_dir, _, _, _ = make_provision_stubs(tmp_path, content=content)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    cache_base = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_base))

    host = make_tang_host(tmp_path / "curl-fail", content=content)
    monkeypatch.setenv("CURL_RC", "22")
    result = tang_scripts.provision_sd([], host_dir=host)
    assert result == 22
    cached = cache_base / "homelab-tang" / "Fedora-IoT-raw-1-20260101.0.aarch64.raw.xz"
    assert not cached.exists() and not Path(f"{cached}.part").exists()

    host = make_tang_host(tmp_path / "bad-hash", content=content)
    monkeypatch.delenv("CURL_RC")
    monkeypatch.setenv("CURL_BAD", "1")
    result = tang_scripts.provision_sd([], host_dir=host)
    assert result == 1
    assert "refusing to write" in capsys.readouterr().err
    assert not cached.exists() and not Path(f"{cached}.part").exists()

    bad_url = make_tang_host(
        tmp_path / "bad-url",
        content=content,
        url="http://download.example/Fedora-IoT-raw-1.raw.xz",
    )
    assert tang_scripts.provision_sd([], host_dir=bad_url) == 1
    assert "FEDORA_IOT_RAW_URL is not an https raw image URL" in capsys.readouterr().err
    bad_sha = make_tang_host(tmp_path / "bad-sha", content=content, sha="abc")
    assert tang_scripts.provision_sd([], host_dir=bad_sha) == 1
    assert "FEDORA_IOT_RAW_SHA256 is not a sha256" in capsys.readouterr().err


def test_provision_usage_and_missing_option_values() -> None:
    help_result = run_cli("provision-sd", "--help")
    assert help_result.returncode == 2
    assert "usage: homelab-tooling provision-sd" in help_result.stderr
    unknown = run_cli("provision-sd", "--nope")
    assert unknown.returncode == 2
    missing = run_cli("provision-sd", "--media")
    assert missing.returncode == 1
    assert "--media needs a value" in missing.stderr
