"""Behavior tests for the native sysext payload recipes."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
RPM_PAYLOAD = SYSEXT / "rpm-payload.sh"
ONEPASSWORD = SYSEXT / "onepassword-payload.sh"
ZEN = SYSEXT / "zen-payload.sh"
STAGE = SYSEXT / "stage.sh"
LAYERS = SYSEXT / "layers"
DESKTOP_LAYER = LAYERS / "laptop-desktop-runtime"
SESSION_LAYER = LAYERS / "laptop-session-apps"
CREDENTIAL_LAYER = LAYERS / "laptop-credential-apps"
PRINT_LAYER = LAYERS / "laptop-print-runtime"
ONEPASSWORD_CONFIG = CREDENTIAL_LAYER / "1password.env"
ZEN_CONFIG = CREDENTIAL_LAYER / "zen.env"
ZEN_POLICY = CREDENTIAL_LAYER / "zen" / "distribution" / "policies.json"
ICON_SIZES = (16, 32, 48, 64, 128)


def _run(
    script: Path,
    *args: str,
    env: dict[str, str] | None = None,
    umask: int | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    if env is not None:
        full_env.update(env)
    if umask is not None:
        return subprocess.run(
            [str(script), *args],
            cwd=REPO,
            env=full_env,
            text=True,
            capture_output=True,
            check=False,
            umask=umask,
        )
    return subprocess.run(
        [str(script), *args],
        cwd=REPO,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def _require(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        pytest.skip(f"{name} is absent")
    return found


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _env_value(path: Path, key: str) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1]
    raise AssertionError(f"{path} has no {key}")


def _rewrite_env(source: Path, destination: Path, replacements: dict[str, str]) -> Path:
    text = source.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text, count = re.subn(rf"(?m)^{re.escape(key)}=.*$", f"{key}={value}", text)
        assert count == 1, key
    destination.write_text(text, encoding="utf-8")
    return destination


def _stub_env(bin_dir: Path, **extra: str) -> dict[str, str]:
    return {"PATH": f"{bin_dir}:{os.environ['PATH']}", **extra}


def _cpio_archive(root: Path, archive: Path) -> Path:
    _require("cpio")
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        directory = Path(dirpath)
        relative = directory.relative_to(root)
        if relative == Path("."):
            entries.append(".")
        else:
            entries.append(f"./{relative.as_posix()}")
        for name in filenames:
            entries.append(f"./{(relative / name).as_posix()}")
    payload = ("\0".join(entries) + "\0").encode()
    proc = subprocess.run(
        ["cpio", "--null", "-o", "-H", "newc", "--quiet"],
        cwd=root,
        input=payload,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    archive.write_bytes(proc.stdout)
    return archive


def _rpm_file(tmp_path: Path) -> tuple[Path, str]:
    rpm = tmp_path / "pkg.rpm"
    rpm.write_bytes(b"fixture rpm bytes\n")
    return rpm, hashlib.sha256(rpm.read_bytes()).hexdigest()


def _stub_rpm_tools(
    bin_dir: Path,
    archive: Path,
    *,
    log: Path | None = None,
) -> None:
    _script(bin_dir / "rpm2cpio", f'#!/bin/sh\ncat "{archive}"\n')
    log_line = f'printf "%s\\n" "$*" >>"{log}"\n' if log is not None else ""
    _script(
        bin_dir / "rpmkeys",
        f'#!/bin/sh\n{log_line}printf "%s\\n" "${{STUB_SIG:-digests signatures OK}}"\n',
    )


def _populate_rpm_root(root: Path) -> None:
    _write(root / "usr/bin/umbriel", "#!/bin/sh\n")
    (root / "usr/bin/umbriel").chmod(0o755)
    (root / "usr/bin/umbriel-link").symlink_to("umbriel")
    _write(root / "usr/share/umbriel/config.toml", "upstream\n")
    _write(root / "etc/umbriel.conf", "shadow\n")
    _write(root / "opt/example/bin/example", "#!/bin/sh\n")
    (root / "opt/example/bin/example").chmod(0o4755)
    (root / "opt/example/bin/example-link").symlink_to("example")
    _write(root / "opt/example/share/data", "data\n")
    (root / "opt/example/share/data").chmod(0o640)
    _write(root / "opt/example/share/ignored", "ignored\n")
    _write(root / "var/lib/umbriel/state", "state\n")
    _write(root / "run/umbriel/sock", "runtime\n")


def _standard_rpm_fixture(tmp_path: Path) -> tuple[Path, str, dict[str, str]]:
    root = tmp_path / "root"
    _populate_rpm_root(root)
    archive = _cpio_archive(root, tmp_path / "pkg.cpio")
    bin_dir = tmp_path / "bin"
    _stub_rpm_tools(bin_dir, archive)
    rpm, sha = _rpm_file(tmp_path)
    return rpm, sha, _stub_env(bin_dir)


def test_rpm_payload_extracts_usr_and_opt_keeps_modes_and_drops_other_trees(
    tmp_path: Path,
) -> None:
    rpm, sha, env = _standard_rpm_fixture(tmp_path)
    out = tmp_path / "out"

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(out),
        "--exclude",
        "/usr/share/umbriel/config.toml",
        "--exclude",
        "/opt/example/share/ignored",
        env=env,
    )

    assert proc.returncode == 0, proc.stderr
    assert os.access(out / "usr/bin/umbriel", os.X_OK)
    link = out / "usr/bin/umbriel-link"
    assert link.is_symlink() and os.readlink(link) == "umbriel"
    assert os.access(out / "opt/example/bin/example", os.X_OK)
    assert stat.S_IMODE((out / "opt/example/bin/example").stat().st_mode) == 0o4755
    assert stat.S_IMODE((out / "opt/example/share/data").stat().st_mode) == 0o640
    opt_link = out / "opt/example/bin/example-link"
    assert opt_link.is_symlink() and os.readlink(opt_link) == "example"
    assert not (out / "opt/example/share/ignored").exists()
    assert not (out / "etc/umbriel.conf").exists()
    assert not (out / "var/lib/umbriel/state").exists()
    assert not (out / "run/umbriel/sock").exists()
    assert not (out / "usr/share/umbriel/config.toml").exists()


def test_rpm_payload_extracts_an_opt_only_tree(tmp_path: Path) -> None:
    root = tmp_path / "optonly"
    _write(root / "opt/example/file", "x\n")
    archive = _cpio_archive(root, tmp_path / "opt.cpio")
    bin_dir = tmp_path / "bin"
    _stub_rpm_tools(bin_dir, archive)
    rpm, sha = _rpm_file(tmp_path)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=_stub_env(bin_dir),
    )

    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "out/opt/example/file").is_file()
    assert not (tmp_path / "out/usr").exists()


def test_rpm_payload_refuses_output_that_already_carries_opt_tree(tmp_path: Path) -> None:
    rpm, sha, env = _standard_rpm_fixture(tmp_path)
    (tmp_path / "out/opt").mkdir(parents=True)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=env,
    )

    assert proc.returncode == 2
    assert "/opt tree" in proc.stderr


def test_rpm_payload_refuses_sha256_mismatch(tmp_path: Path) -> None:
    rpm, _sha, env = _standard_rpm_fixture(tmp_path)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        "0" * 64,
        "--out",
        str(tmp_path / "out"),
        env=env,
    )

    assert proc.returncode == 2
    assert "sha256" in proc.stderr


def test_rpm_payload_refuses_unsigned_rpm(tmp_path: Path) -> None:
    rpm, sha, env = _standard_rpm_fixture(tmp_path)
    env["STUB_SIG"] = "digests OK"

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=env,
    )

    assert proc.returncode == 2
    assert "not signed" in proc.stderr


def test_rpm_payload_refuses_exclude_outside_usr_and_opt(tmp_path: Path) -> None:
    rpm, sha, env = _standard_rpm_fixture(tmp_path)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        "--exclude",
        "/etc/umbriel.conf",
        env=env,
    )

    assert proc.returncode == 2
    assert "exclude" in proc.stderr


def test_rpm_payload_imports_key_into_private_rpmdb_before_signature_check(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    _write(root / "usr/bin/tool", "#!/bin/sh\n")
    (root / "usr/bin/tool").chmod(0o755)
    archive = _cpio_archive(root, tmp_path / "pkg.cpio")
    bin_dir = tmp_path / "bin"
    log = tmp_path / "rpmkeys.log"
    _stub_rpm_tools(bin_dir, archive, log=log)
    rpm, sha = _rpm_file(tmp_path)
    key = _write(tmp_path / "key.asc", "dummy key\n")

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--key",
        str(key),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=_stub_env(bin_dir),
    )

    assert proc.returncode == 0, proc.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert any("--dbpath" in call for call in calls)
    import_index = next(index for index, call in enumerate(calls) if f"--import {key}" in call)
    check_index = next(index for index, call in enumerate(calls) if f"--checksig {rpm}" in call)
    assert import_index < check_index


def test_rpm_payload_refuses_unreadable_key(tmp_path: Path) -> None:
    rpm, sha, env = _standard_rpm_fixture(tmp_path)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--key",
        str(tmp_path / "absent"),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=env,
    )

    assert proc.returncode == 2
    assert "cannot read key" in proc.stderr


def test_rpm_payload_refuses_package_with_no_usr_or_opt_tree(tmp_path: Path) -> None:
    root = tmp_path / "empty"
    root.mkdir()
    archive = _cpio_archive(root, tmp_path / "empty.cpio")
    bin_dir = tmp_path / "bin"
    _stub_rpm_tools(bin_dir, archive)
    rpm, sha = _rpm_file(tmp_path)

    proc = _run(
        RPM_PAYLOAD,
        "--rpm",
        str(rpm),
        "--sha256",
        sha,
        "--out",
        str(tmp_path / "out"),
        env=_stub_env(bin_dir),
    )

    assert proc.returncode == 2
    assert "no /usr" in proc.stderr


def _onepassword_fixture(tmp_path: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    root = tmp_path / "root"
    app = root / "opt/1Password"
    for name in ("1password", "1Password-BrowserSupport", "1password-mcp", "chrome-sandbox"):
        _write(app / name, "#!/bin/sh\n")
        (app / name).chmod(0o755)
    post_install = _write(
        app / "after-install.sh",
        f"#!/bin/sh\ntouch {tmp_path}/post-install-ran\n",
    )
    post_install.chmod(0o755)
    _write(root / "usr/share/applications/com.onepassword.OnePassword.desktop", "[Desktop Entry]\n")
    _write(root / "usr/share/icons/hicolor/512x512/apps/1password.png", "icon\n")
    _write(root / "etc/yum.repos.d/1password.repo", "[1password]\n")
    _write(root / "var/lib/1Password/state", "state\n")
    archive = _cpio_archive(root, tmp_path / "pkg.cpio")
    bin_dir = tmp_path / "bin"
    _stub_rpm_tools(bin_dir, archive)
    chgrp_log = tmp_path / "chgrp.log"
    _script(
        bin_dir / "chgrp",
        f'#!/bin/sh\nprintf "%s\\n" "$*" >>"{chgrp_log}"\n',
    )
    rpm, sha = _rpm_file(tmp_path)
    key = _write(tmp_path / "key.asc", "dummy key\n")
    config = _write(
        tmp_path / "1password.env",
        "ONEPASSWORD_VERSION=8.12.48\n"
        "ONEPASSWORD_RPM_URL=https://downloads.1password.com/linux/rpm/stable/x86_64/"
        "1password-8.12.48.x86_64.rpm\n"
        f"ONEPASSWORD_SHA256_AMD64={sha}\n"
        "ONEPASSWORD_KEY_URL=https://downloads.1password.com/linux/keys/1password.asc\n",
    )
    return config, rpm, key, _stub_env(bin_dir)


def test_onepassword_payload_extracts_app_reproduces_post_and_keeps_etc_out(
    tmp_path: Path,
) -> None:
    config, rpm, key, env = _onepassword_fixture(tmp_path)
    out = tmp_path / "payload"
    _write(out / "usr/share/umbriel/config.toml", "existing\n")
    other = out / "opt/other/bin/tool"
    _write(other, "#!/bin/sh\n")
    other.chmod(0o755)

    proc = _run(
        ONEPASSWORD,
        "--config",
        str(config),
        "--payload",
        str(out),
        "--rpm",
        str(rpm),
        "--key",
        str(key),
        env=env,
    )

    assert proc.returncode == 0, proc.stderr
    assert os.access(out / "opt/1Password/1password", os.X_OK)
    assert stat.S_IMODE((out / "opt/1Password/chrome-sandbox").stat().st_mode) == 0o4755
    assert stat.S_IMODE((out / "opt/1Password/1Password-BrowserSupport").stat().st_mode) == 0o2755
    assert stat.S_IMODE((out / "opt/1Password/1password-mcp").stat().st_mode) == 0o2755
    assert os.readlink(out / "usr/bin/1password") == "/opt/1Password/1password"
    assert os.readlink(out / "usr/bin/1password-mcp") == "/opt/1Password/1password-mcp"
    assert os.readlink(out / "opt/1Password/onepassword-mcp") == "/opt/1Password/1password-mcp"
    chgrp_log = (tmp_path / "chgrp.log").read_text(encoding="utf-8")
    assert re.search(
        r"^onepassword .*/opt/1Password/1Password-BrowserSupport$", chgrp_log, re.MULTILINE
    )
    assert re.search(r"^onepassword-mcp .*/opt/1Password/1password-mcp$", chgrp_log, re.MULTILINE)
    assert (out / "usr/share/applications/com.onepassword.OnePassword.desktop").stat().st_size > 0
    assert (out / "usr/share/icons/hicolor/512x512/apps/1password.png").stat().st_size > 0
    assert (out / "usr/share/umbriel/config.toml").read_text() == "existing\n"
    assert os.access(other, os.X_OK)
    assert not (out / "etc").exists()
    assert not (out / "etc/yum.repos.d/1password.repo").exists()
    assert not (out / "var").exists()
    assert not (tmp_path / "post-install-ran").exists()


def test_laptop_onepassword_pin_passes_config_check() -> None:
    config = ONEPASSWORD_CONFIG

    proc = _run(ONEPASSWORD, "--config", str(config), "--check")

    assert proc.returncode == 0, proc.stderr


def test_onepassword_payload_refuses_url_and_version_disagreement(tmp_path: Path) -> None:
    config = ONEPASSWORD_CONFIG
    bad = _rewrite_env(
        config,
        tmp_path / "bad.env",
        {
            "ONEPASSWORD_RPM_URL": "https://downloads.1password.com/linux/rpm/stable/x86_64/"
            "1password-8.12.47.x86_64.rpm"
        },
    )

    proc = _run(ONEPASSWORD, "--config", str(bad), "--check")

    assert proc.returncode == 2
    assert "not the stable x86_64 RPM" in proc.stderr


def test_onepassword_payload_refuses_malformed_sha256(tmp_path: Path) -> None:
    config = ONEPASSWORD_CONFIG
    bad = _rewrite_env(config, tmp_path / "bad.env", {"ONEPASSWORD_SHA256_AMD64": "not-a-hash"})

    proc = _run(ONEPASSWORD, "--config", str(bad), "--check")

    assert proc.returncode == 2
    assert "not a sha256" in proc.stderr


def test_print_layer_ships_cups_stack_and_tmpfiles_seeds(tmp_path: Path) -> None:
    packages = [
        line.strip()
        for line in (PRINT_LAYER / "packages.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert packages == ["cups", "cups-filters-driverless", "ipp-usb"]

    out = tmp_path / "payload"
    proc = _run(STAGE, "--host", "laptop", "--layer", "laptop-print-runtime", "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    assert not (out / "etc").exists()
    tmpfiles = (out / "usr/lib/tmpfiles.d/homelab-laptop-print.conf").read_text(encoding="utf-8")
    declared = {
        line.split()[1]
        for line in tmpfiles.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert declared == {
        "/etc/cups",
        "/etc/cups/ssl",
        "/etc/cups/ppd",
        "/etc/ipp-usb",
        "/etc/ipp-usb/quirks",
        "/var/cache/cups",
        "/var/cache/cups/rss",
        "/var/spool/cups",
        "/etc/cups/cupsd.conf",
        "/etc/cups/cups-files.conf",
        "/etc/cups/client.conf",
        "/etc/cups/snmp.conf",
        "/etc/pam.d/cups",
        "/etc/dbus-1/system.d/cups.conf",
        "/etc/ipp-usb/ipp-usb.conf",
    }
    for duplicate in ("/var/log/cups", "/var/spool/cups/tmp", "/run/cups"):
        assert duplicate not in declared
    for line in (
        "C /etc/cups/cupsd.conf 0640 root lp - /usr/share/homelab/print/cupsd.conf",
        "C /etc/cups/cups-files.conf 0640 root lp - /usr/share/homelab/print/cups-files.conf",
        "C /etc/cups/client.conf 0644 root lp - /usr/share/homelab/print/cups-client.conf",
        "C /etc/cups/snmp.conf 0644 root lp - /usr/share/homelab/print/cups-snmp.conf",
        "C /etc/pam.d/cups 0444 root root - /usr/share/homelab/print/cups-pam.conf",
        "C /etc/dbus-1/system.d/cups.conf 0444 root root - /usr/share/homelab/print/cups-dbus.conf",
        "C /etc/ipp-usb/ipp-usb.conf 0644 root root - /usr/share/homelab/print/ipp-usb.conf",
    ):
        assert line in tmpfiles
    # Verbatim stock Fedora 45 cups/ipp-usb configuration seeds.
    assert {
        name: hashlib.sha256((out / "usr/share/homelab/print" / name).read_bytes()).hexdigest()
        for name in (
            "cupsd.conf",
            "cups-files.conf",
            "cups-client.conf",
            "cups-snmp.conf",
            "cups-pam.conf",
            "cups-dbus.conf",
            "ipp-usb.conf",
        )
    } == {
        "cupsd.conf": "13cfbd482a5256fe19b450e82e1c47117e5868cab622616d541f74fd54386e77",
        "cups-files.conf": "2a19de451ca441f7228684d282b5ffe9df82735b53da4207d19aeecfa6278248",
        "cups-client.conf": "8976ceb87acf0b8de921c425707fc86e7a954aae6df8cd9d2c2ad124c0769f6e",
        "cups-snmp.conf": "1004acf5cb62b6cbedbf75250aa8a96355bcc5a49969af2095f6ac6e64081465",
        "cups-pam.conf": "f0a90b25245ed6a2f111cdf7c409227e4d5e60bc0323b49afac7aa050a4b5cbe",
        "cups-dbus.conf": "dd9a94c6a96e67e0ba0777339bbb5631746c45e233b40e5a327f147ca651c122",
        "ipp-usb.conf": "193dc121987fc07f5939392f4e1ee9394092156624f8b2bd1ada38e42c6c9fd1",
    }
    # cups-client's %post creates these names via alternatives; the layer ships
    # wrappers that exec the versioned .cups binaries instead.
    for name in ("cancel", "lp", "lpc", "lpq", "lpr", "lprm", "lpstat"):
        wrapper = out / "usr/bin" / name
        assert wrapper.is_file(), name
        assert os.access(wrapper, os.X_OK), name
        assert wrapper.read_text(encoding="utf-8").endswith(f'exec /usr/bin/{name}.cups "$@"\n'), (
            name
        )


def test_zellij_payload_and_pin_are_removed() -> None:
    assert not (SYSEXT / "zellij-payload.sh").exists()
    assert not (SESSION_LAYER / "zellij.env").exists()
    assert not (REPO / "units/platform/state/sysext/zellij-payload.sh").exists()


def _zen_version() -> str:
    return _env_value(ZEN_CONFIG, "ZEN_VERSION")


def _zen_url(version: str) -> str:
    return (
        "https://github.com/zen-browser/desktop/releases/download/"
        f"{version}/zen.linux-x86_64.tar.xz"
    )


def _make_zen_tarball(path: Path, tmp_path: Path) -> None:
    _require("tar")
    tar = shutil.which("tar")
    assert tar is not None
    tree = tmp_path / "zen-tree"
    if tree.exists():
        shutil.rmtree(tree)
    browser = tree / "zen"
    _write(browser / "zen", "#!/bin/sh\n")
    _write(browser / "zen-bin", "#!/bin/sh\n")
    (browser / "zen").chmod(0o755)
    (browser / "zen-bin").chmod(0o755)
    (browser / "zen-link").symlink_to("zen-bin")
    data = _write(browser / "browser/data", "data\n")
    data.chmod(0o640)
    icons = browser / "browser/chrome/icons/default"
    icons.mkdir(parents=True)
    for size in ICON_SIZES:
        _write(icons / f"default{size}.png", f"icon {size}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [tar, "-cJf", str(path), "-C", str(tree), "zen"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def _write_zen_config(directory: Path, url: str, sha: str) -> Path:
    policy = directory / "zen/distribution/policies.json"
    policy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ZEN_POLICY, policy)
    return _write(
        directory / "zen.env",
        f"ZEN_VERSION={_zen_version()}\nZEN_URL={url}\nZEN_SHA256_AMD64={sha}\n",
    )


def test_laptop_zen_config_is_valid(tmp_path: Path) -> None:
    proc = _run(
        ZEN,
        "--config",
        str(ZEN_CONFIG),
        "--payload",
        str(tmp_path),
        "--check",
    )

    assert proc.returncode == 0, proc.stderr


def test_zen_payload_verifies_checksum_and_stages_opt_and_usr(tmp_path: Path) -> None:
    _require("curl")
    version = _zen_version()
    asset = "zen.linux-x86_64.tar.xz"
    base = tmp_path / "release"
    base.mkdir()
    _make_zen_tarball(base / asset, tmp_path)
    sha = hashlib.sha256((base / asset).read_bytes()).hexdigest()
    config = _write_zen_config(tmp_path / "config", _zen_url(version), sha)
    payload = tmp_path / "payload"
    payload.mkdir()

    proc = _run(
        ZEN,
        "--config",
        str(config),
        "--payload",
        str(payload),
        "--base",
        f"file://{base}",
        umask=0o077,
    )

    assert proc.returncode == 0, proc.stderr
    assert os.access(payload / "opt/zen/zen-bin", os.X_OK)
    assert stat.S_IMODE((payload / "opt/zen/zen").stat().st_mode) == 0o755
    assert stat.S_IMODE((payload / "opt/zen/browser/data").stat().st_mode) == 0o640
    link = payload / "opt/zen/zen-link"
    assert link.is_symlink() and os.readlink(link) == "zen-bin"
    launcher = payload / "usr/bin/zen"
    assert launcher.is_symlink() and os.readlink(launcher) == "/opt/zen/zen"
    for size in ICON_SIZES:
        assert (payload / f"usr/share/icons/hicolor/{size}x{size}/apps/zen.png").is_file()
    policy = (payload / "opt/zen/distribution/policies.json").read_text(encoding="utf-8")
    assert '"installation_mode": "force_installed"' in policy
    assert '"{d634138d-c276-4fc8-924b-40a0ea21d284}"' in policy

    staged = _run(
        STAGE, "--host", "laptop", "--layer", "laptop-credential-apps", "--out", str(payload)
    )
    assert staged.returncode == 0, staged.stderr
    assert os.access(payload / "opt/zen/zen-bin", os.X_OK)
    assert (payload / "usr/bin/zen").is_symlink()
    assert (payload / "usr/share/applications/zen.desktop").is_file()
    assert (
        payload / "usr/lib64/mozilla/native-messaging-hosts/com.1password.1password.json"
    ).is_file()
    assert (
        payload / "usr/lib/mozilla/native-messaging-hosts/com.1password.1password.json"
    ).is_file()


def test_zen_payload_refuses_checksum_mismatch(tmp_path: Path) -> None:
    _require("curl")
    version = _zen_version()
    asset = "zen.linux-x86_64.tar.xz"
    base = tmp_path / "release"
    base.mkdir()
    _make_zen_tarball(base / asset, tmp_path)
    config = _write_zen_config(tmp_path / "config", _zen_url(version), "0" * 64)
    payload = tmp_path / "payload"
    payload.mkdir()

    proc = _run(
        ZEN,
        "--config",
        str(config),
        "--payload",
        str(payload),
        "--base",
        f"file://{base}",
    )

    assert proc.returncode == 2
    assert "sha256 mismatch" in proc.stderr


def test_zen_payload_refuses_non_https_url(tmp_path: Path) -> None:
    config = _write_zen_config(
        tmp_path / "config",
        "http://example.com/zen.linux-x86_64.tar.xz",
        "a" * 64,
    )

    proc = _run(ZEN, "--config", str(config), "--payload", str(tmp_path), "--check")

    assert proc.returncode == 2
    assert "not an https tarball URL" in proc.stderr


def test_zen_payload_refuses_url_for_another_release(tmp_path: Path) -> None:
    config = _write_zen_config(
        tmp_path / "config",
        _zen_url("0.0.0"),
        "a" * 64,
    )

    proc = _run(ZEN, "--config", str(config), "--payload", str(tmp_path), "--check")

    assert proc.returncode == 2
    assert "does not name release" in proc.stderr
