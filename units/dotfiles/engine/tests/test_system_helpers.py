"""Behavior of the user-domain helper modules and their file contracts."""

from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest
from conftest import write_executable

# --- install-user-dirs ------------------------------------------------------


def test_install_user_dirs_replaces_copies_creates_dirs_and_bookmarks(
    tmp_path: Path,
    state_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from homelab.dotfiles import user_dirs

    home = tmp_path / "home"
    config = home / ".config"
    (config / "gtk-3.0").mkdir(parents=True)
    (config / "user-dirs.dirs").write_text("package copy\n", encoding="utf-8")
    (config / "gtk-3.0/bookmarks").write_text(
        f"file://{home} Home\nfile://{home}/Documents Documents\nfile:///custom/place Custom\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("DOTFILES_ENVS", "desktop-linux,personal")
    assert user_dirs.main([]) == 0
    err = capsys.readouterr().err
    assert "replaced the copy" in err
    assert not (config / "user-dirs.dirs").exists()
    assert not (config / "user-dirs.conf").exists()
    for name in ("Downloads", "Documents", "Pictures", "Repos"):
        assert (home / name).is_dir()
    assert (home / "Sync").is_dir()
    assert stat.S_IMODE((home / "Sync").stat().st_mode) == 0o700
    bookmarks = (config / "gtk-3.0/bookmarks").read_text(encoding="utf-8")
    assert f"file://{home} Home" in bookmarks
    assert f"file://{home}/Repos Repos" in bookmarks
    assert "trash:/// Trash" in bookmarks
    assert "file:///custom/place Custom" in bookmarks
    assert bookmarks.count(f"file://{home} Home") == 1
    for relative in (".local/share/opencode", ".local/state/opencode", ".cache/opencode"):
        assert stat.S_IMODE((home / relative).stat().st_mode) == 0o700


def test_install_user_dirs_keeps_a_source_link_with_parent_segments(
    tmp_path: Path,
    state_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from homelab.dotfiles import user_dirs

    home = tmp_path / "home"
    config = home / ".config"
    config.mkdir(parents=True)
    group = state_root.parent.parent
    source = group / "common/state/home/.config/user-dirs.dirs"
    link = config / "user-dirs.dirs"
    link.symlink_to(group / "engine/state/../../common/state/home/.config/user-dirs.dirs")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("DOTFILES_ENVS", "personal")
    assert user_dirs.main([]) == 0
    assert "replaced the copy" not in capsys.readouterr().err
    assert link.is_symlink()
    assert link.resolve(strict=False) == source.resolve(strict=False)


def test_install_user_dirs_headless_has_no_sync_or_bookmarks(
    tmp_path: Path,
    state_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from homelab.dotfiles import user_dirs

    home = tmp_path / "home"
    config = home / ".config"
    config.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("DOTFILES_ENVS", "personal")
    (home / "Repos").symlink_to(tmp_path / "missing-repos")
    assert user_dirs.main([]) == 0
    assert not (home / "Sync").exists()
    assert not (config / "gtk-3.0/bookmarks").exists()
    assert "~/Repos" in capsys.readouterr().err


# --- sudo credential and pin helpers ----------------------------------------


class UnixSocket:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))

    def close(self) -> None:
        self.sock.close()


def test_add_sudo_credential_adds_only_enrolled_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import sudo

    home = tmp_path / "home"
    ssh = home / ".ssh"
    ssh.mkdir(parents=True)
    log = tmp_path / "ssh-add.log"
    fake = tmp_path / "bin"
    loaded_key = "sk-ssh-ed25519@openssh.com AAAALOADED loaded@key"
    write_executable(
        fake / "ssh-add",
        f'''#!/bin/sh
printf 'ssh-add %s\\n' "$*" >> "{log}"
if [ "${{1-}}" = -L ]; then
  printf '%s\\n' "{loaded_key}"
  exit 0
fi
exit 0
''',
    )
    (ssh / "id_smortress_sudo_1").write_text("private-one\n", encoding="utf-8")
    (ssh / "id_smortress_sudo_1.pub").write_text(
        "sk-ssh-ed25519@openssh.com AAAALOADED label\n", encoding="utf-8"
    )
    (ssh / "id_smortress_sudo_2").write_text("private-two\n", encoding="utf-8")
    (ssh / "id_smortress_sudo_2.pub").write_text(
        "sk-ssh-ed25519@openssh.com AAAATWO label2\n", encoding="utf-8"
    )
    (ssh / "id_smortress_sudo_1.bak").write_text("backup\n", encoding="utf-8")
    (ssh / "id_smortress_sudo").write_text("legacy\n", encoding="utf-8")
    sock = UnixSocket(ssh / "agent.sock")
    try:
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
        monkeypatch.setenv("SUDO_CREDENTIAL_WAIT", "0")
        assert sudo.add_credential_main([]) == 0
    finally:
        sock.close()
    calls = log.read_text(encoding="utf-8")
    assert str(ssh / "id_smortress_sudo_2") in calls
    assert str(ssh / "id_smortress_sudo_1") not in calls
    assert "id_smortress_sudo_1.bak" not in calls
    assert "private-one" not in calls
    assert "could not add" not in capsys.readouterr().err


def test_add_sudo_credential_is_quiet_without_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import sudo

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SUDO_CREDENTIAL_WAIT", "0")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert sudo.add_credential_main([]) == 0
    assert capsys.readouterr().err == ""


def test_check_sudo_pins_reports_drift_and_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import sudo

    home = tmp_path / "home"
    ssh = home / ".ssh"
    ssh.mkdir(parents=True)
    pins = tmp_path / "sudo_authorized_keys"
    pins.write_text(
        "sk-ssh-ed25519@openssh.com AAAAKEY smores-sudo-key1\n"
        "sk-ssh-ed25519@openssh.com AAAAKEY duplicate\n",
        encoding="utf-8",
    )
    (ssh / "id_smortress_sudo_1").write_text("private\n", encoding="utf-8")
    (ssh / "id_smortress_sudo_1.pub").write_text(
        "sk-ssh-ed25519@openssh.com AAAAKEY smores-sudo-key1\n", encoding="utf-8"
    )
    fake = tmp_path / "bin"
    write_executable(
        fake / "ssh-add",
        "#!/bin/sh\nprintf 'sk-ssh-ed25519@openssh.com AAAAKEY smores-sudo-key1\\n'\n",
    )
    sock = UnixSocket(ssh / "agent.sock")
    try:
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
        monkeypatch.setenv("SUDO_PINS_FILE", str(pins))
        assert sudo.check_pins_main([]) == 0
        (ssh / "id_smortress_sudo_2").write_text("other\n", encoding="utf-8")
        (ssh / "id_smortress_sudo_2.pub").write_text(
            "sk-ssh-ed25519@openssh.com AAAAOTHER unpinned\n", encoding="utf-8"
        )
        assert sudo.check_pins_main([]) == 1
        err = capsys.readouterr().err
        assert "not pinned on smortress" in err
        pins.unlink()
        assert sudo.check_pins_main([]) == 2
    finally:
        sock.close()


# --- install-desktop-theme --------------------------------------------------


def test_install_desktop_theme_installs_icons_and_flatpak_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import desktop_theme

    home = tmp_path / "home"
    home.mkdir()
    source = tmp_path / "icons-src"
    icons = source / "icons/rose-pine-moon-icons"
    icons.mkdir(parents=True)
    (icons / "index.theme").write_text("[Icon Theme]\n", encoding="utf-8")
    (icons / "._junk").write_text("junk\n", encoding="utf-8")
    archive = tmp_path / "icons.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source / "icons", arcname="icons")
    monkeypatch.setattr(desktop_theme, "ICON_URL", archive.as_uri())
    monkeypatch.setattr(desktop_theme, "ICON_SHA", hashlib.sha256(archive.read_bytes()).hexdigest())
    log = tmp_path / "calls.log"
    fake = tmp_path / "bin"
    write_executable(fake / "uname", "#!/bin/sh\necho Linux\n")
    write_executable(
        fake / "curl",
        f'''#!/bin/sh
out=
while [ $# -gt 0 ]; do
  case "$1" in -o) out=$2; shift 2 ;; *) shift ;; esac
done
cp "{archive}" "$out"
''',
    )
    write_executable(fake / "flatpak", f'#!/bin/sh\necho "flatpak $*" >> "{log}"\n')
    write_executable(fake / "gsettings", f'#!/bin/sh\necho "gsettings $*" >> "{log}"\n')
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    assert desktop_theme.main([]) == 0
    dest = home / ".local/share/icons/rose-pine-moon-icons"
    assert (dest / "index.theme").is_file()
    assert not (dest / "._junk").exists()
    calls = log.read_text(encoding="utf-8")
    assert "flatpak override --user --filesystem=xdg-config/gtk-3.0:ro" in calls
    assert "flatpak override --user --filesystem=xdg-data/icons:ro" in calls
    assert "gsettings set org.gnome.desktop.interface gtk-theme adw-gtk3-dark" in calls
    assert "gsettings set org.gnome.desktop.interface icon-theme rose-pine-moon-icons" in calls
    calls_before = log.read_text(encoding="utf-8").count("curl")
    assert desktop_theme.main([]) == 0
    assert log.read_text(encoding="utf-8").count("curl") == calls_before


def test_install_desktop_theme_digest_mismatch_skips_icons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import desktop_theme

    home = tmp_path / "home"
    home.mkdir()
    fake = tmp_path / "bin"
    log = tmp_path / "calls.log"
    write_executable(fake / "uname", "#!/bin/sh\necho Linux\n")
    write_executable(
        fake / "curl",
        f'#!/bin/sh\necho curl >> "{log}"\nfor a in "$@"; do last=$a; done\nprintf bad > "$last"\n',
    )
    write_executable(fake / "gsettings", f'#!/bin/sh\necho "gsettings $*" >> "{log}"\n')
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    assert desktop_theme.main([]) == 0
    assert not (home / ".local/share/icons/rose-pine-moon-icons").exists()
    calls = log.read_text(encoding="utf-8")
    assert "icon-theme" not in calls
    assert "gtk-theme" in calls


# --- install-opencode-desktop -----------------------------------------------


def _opencode_desktop_archive(tmp_path: Path, script: str) -> Path:
    source = tmp_path / "opencode-desktop-src"
    binary = source / "bin/opencode"
    write_executable(binary, script)
    share = source / "share/applications/ai.opencode.desktop.desktop"
    share.parent.mkdir(parents=True)
    share.write_text("[Desktop Entry]\nName=OpenCode\n", encoding="utf-8")
    archive = tmp_path / "opencode-desktop-linux-x86_64.tar.zst"
    with tarfile.open(archive, "w:zst") as tar:
        tar.add(binary, arcname="bin/opencode")
        tar.add(share, arcname="share/applications/ai.opencode.desktop.desktop")
    return archive


def _opencode_desktop_curl(
    tmp_path: Path,
    archive: Path,
    *,
    sha256: str | None = None,
    fail_download: bool = False,
) -> Path:
    digest = sha256 or hashlib.sha256(archive.read_bytes()).hexdigest()
    metadata = tmp_path / "latest.json"
    metadata.write_text(
        json.dumps(
            {
                "metadata": {
                    "targets": {
                        "linux-x64-zst": {
                            "url": (
                                "https://opencode.ai/files/bin/test/"
                                "opencode-desktop-linux-x86_64.tar.zst"
                            ),
                            "sha256": digest,
                            "size": archive.stat().st_size,
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    download = "exit 22" if fail_download else f'cp "{archive}" "$out"'
    fake = tmp_path / "bin"
    write_executable(
        fake / "curl",
        f'''#!/bin/sh
printf '%s\\n' "$*" >> "$CURL_LOG"
out=
url=
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out=$2; shift 2 ;;
    https://*) url=$1; shift ;;
    *) shift ;;
  esac
done
case "$url" in
  */update/api/latest/desktop/opencode) cp "{metadata}" "$out" ;;
  *) {download} ;;
esac
''',
    )
    return fake


def test_opencode_desktop_installs_once_with_upstream_installer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    home.mkdir()
    prefix = home / ".local/opt/opencode-desktop"
    prefix.mkdir(parents=True)
    for name in opencode_desktop.LEGACY_APPIMAGES:
        (prefix / name).write_text("old appimage\n", encoding="utf-8")
    legacy_desktop = home / ".local/share/applications/ai.opencode.desktop.desktop"
    legacy_desktop.parent.mkdir(parents=True)
    legacy_desktop.write_text("custom desktop\n", encoding="utf-8")
    legacy_icon = home / ".local/share/icons/hicolor/32x32/apps/opencode.png"
    legacy_icon.parent.mkdir(parents=True)
    legacy_icon.write_text("custom icon\n", encoding="utf-8")
    wrapper = home / ".local/bin/opencode"
    wrapper.parent.mkdir(parents=True)
    write_executable(wrapper, "#!/bin/sh\necho existing wrapper\n")

    archive = _opencode_desktop_archive(
        tmp_path,
        """#!/bin/sh
printf '%s\\n' "$*" >> "$OPENCODE_INSTALL_LOG"
prefix=
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) prefix=$2; shift 2 ;;
    *) shift ;;
  esac
done
[ -e "$(dirname "$0")/../share/applications/ai.opencode.desktop.desktop" ] || exit 3
mkdir -p "$prefix"
printf '{"schema": 1, "xdg_registered": true}\\n' > "$prefix/install.json"
""",
    )
    fake = _opencode_desktop_curl(tmp_path, archive)
    curl_log = tmp_path / "curl.log"
    install_log = tmp_path / "install.log"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(curl_log))
    monkeypatch.setenv("OPENCODE_INSTALL_LOG", str(install_log))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 0
    assert not (prefix / opencode_desktop.LEGACY_APPIMAGES[0]).exists()
    assert not (prefix / opencode_desktop.LEGACY_APPIMAGES[1]).exists()
    assert not legacy_desktop.exists()
    assert not legacy_icon.exists()
    assert wrapper.read_text(encoding="utf-8") == "#!/bin/sh\necho existing wrapper\n"
    assert (prefix / "install.json").is_file()
    assert install_log.read_text(encoding="utf-8").splitlines() == [
        f"--install-linux --prefix {prefix}"
    ]
    curl_call = curl_log.read_text(encoding="utf-8")
    assert opencode_desktop.METADATA_URL in curl_call
    assert "opencode.ai/files/bin/test/opencode-desktop-linux-x86_64.tar.zst" in curl_call
    assert "installed official OpenCode desktop" in capsys.readouterr().err

    # Once install.json exists, the app's updater owns everything. Bootstrap
    # neither downloads nor rewrites the upstream-managed XDG files.
    upstream_desktop = home / ".local/share/applications/ai.opencode.desktop.desktop"
    upstream_icon = home / ".local/share/icons/hicolor/32x32/apps/opencode.png"
    upstream_desktop.write_text("upstream desktop\n", encoding="utf-8")
    upstream_icon.write_text("upstream icon\n", encoding="utf-8")
    assert opencode_desktop.main([]) == 0
    assert curl_log.read_text(encoding="utf-8") == curl_call
    assert install_log.read_text(encoding="utf-8").splitlines() == [
        f"--install-linux --prefix {prefix}"
    ]
    assert upstream_desktop.read_text(encoding="utf-8") == "upstream desktop\n"
    assert upstream_icon.read_text(encoding="utf-8") == "upstream icon\n"


def test_opencode_desktop_retries_an_unregistered_existing_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    prefix = home / ".local/opt/opencode-desktop"
    prefix.mkdir(parents=True)
    (prefix / "install.json").write_text(
        '{"schema": 1, "xdg_registered": false}\n', encoding="utf-8"
    )
    archive = _opencode_desktop_archive(
        tmp_path,
        """#!/bin/sh
printf '%s\\n' "$*" >> "$OPENCODE_INSTALL_LOG"
prefix=
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) prefix=$2; shift 2 ;;
    *) shift ;;
  esac
done
printf '{"schema": 1, "xdg_registered": true}\\n' > "$prefix/install.json"
""",
    )
    fake = _opencode_desktop_curl(tmp_path, archive)
    install_log = tmp_path / "install.log"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(tmp_path / "curl.log"))
    monkeypatch.setenv("OPENCODE_INSTALL_LOG", str(install_log))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 0
    assert install_log.read_text(encoding="utf-8").strip() == f"--install-linux --prefix {prefix}"
    assert opencode_desktop._has_registered_install(prefix)


def test_opencode_desktop_keeps_legacy_files_when_download_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    prefix = home / ".local/opt/opencode-desktop"
    prefix.mkdir(parents=True)
    legacy_appimage = prefix / opencode_desktop.LEGACY_APPIMAGES[0]
    legacy_appimage.write_text("old appimage\n", encoding="utf-8")
    legacy_desktop = home / ".local/share/applications/ai.opencode.desktop.desktop"
    legacy_desktop.parent.mkdir(parents=True)
    legacy_desktop.write_text("custom desktop\n", encoding="utf-8")
    archive = _opencode_desktop_archive(tmp_path, "#!/bin/sh\nexit 0\n")
    fake = _opencode_desktop_curl(tmp_path, archive, fail_download=True)
    install_log = tmp_path / "install.log"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(tmp_path / "curl.log"))
    monkeypatch.setenv("OPENCODE_INSTALL_LOG", str(install_log))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 1
    assert "could not download" in capsys.readouterr().err
    assert legacy_appimage.is_file()
    assert legacy_desktop.is_file()
    assert not install_log.exists()
    assert not (prefix / "install.json").exists()


def test_opencode_desktop_rejects_checksum_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    home.mkdir()
    archive = _opencode_desktop_archive(tmp_path, "#!/bin/sh\nexit 0\n")
    fake = _opencode_desktop_curl(tmp_path, archive, sha256="0" * 64)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(tmp_path / "curl.log"))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 1
    assert "checksum mismatch" in capsys.readouterr().err
    assert not (home / ".local/opt/opencode-desktop/install.json").exists()


def test_opencode_desktop_refuses_unsafe_archive_and_usage_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    home.mkdir()
    archive = tmp_path / "unsafe.tar.zst"
    with tarfile.open(archive, "w:zst") as tar:
        info = tarfile.TarInfo("../escape")
        payload = b"escape\n"
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    fake = _opencode_desktop_curl(tmp_path, archive)
    curl_log = tmp_path / "curl.log"
    install_log = tmp_path / "install.log"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(curl_log))
    monkeypatch.setenv("OPENCODE_INSTALL_LOG", str(install_log))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 1
    assert "could not extract" in capsys.readouterr().err
    assert not (tmp_path / "escape").exists()
    assert not install_log.exists()

    assert opencode_desktop.main(["--help"]) == 2
    assert "usage: install-opencode-desktop.sh" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("body", "error"),
    (
        ("echo boom >&2\nexit 1", "upstream installer failed: boom"),
        (
            "printf 'not json\\n' > \"$prefix/install.json\"",
            "did not write a valid install.json",
        ),
        (
            'printf \'{"schema": 1, "xdg_registered": false}\\n\' > "$prefix/install.json"',
            "did not register the desktop entry",
        ),
    ),
)
def test_opencode_desktop_rejects_failed_or_unregistered_installs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    body: str,
    error: str,
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    home.mkdir()
    archive = _opencode_desktop_archive(
        tmp_path,
        f"""#!/bin/sh
prefix=
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) prefix=$2; shift 2 ;;
    *) shift ;;
  esac
done
mkdir -p "$prefix"
{body}
""",
    )
    fake = _opencode_desktop_curl(tmp_path, archive)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    monkeypatch.setenv("CURL_LOG", str(tmp_path / "curl.log"))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Linux")

    assert opencode_desktop.main([]) == 1
    assert error in capsys.readouterr().err


def test_opencode_desktop_skips_other_platforms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import opencode_desktop

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(opencode_desktop, "uname_s", lambda: "Darwin")
    assert opencode_desktop.main([]) == 0
    assert not (home / ".local/opt/opencode-desktop").exists()


# --- install-zjstatus -------------------------------------------------------


def test_zellij_plugin_verifies_pin_grants_permissions_and_reuses_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import zellij_plugin

    home = tmp_path / "home"
    release = tmp_path / "release"
    release.mkdir()
    wasm = release / "zjstatus.wasm"
    wasm.write_bytes(b"wasm bytes\n")
    digest = hashlib.sha256(wasm.read_bytes()).hexdigest()
    plugin_dir = tmp_path / "plugins"
    cache = tmp_path / "permissions.kdl"
    cache.write_text("other-plugin {\n    ReadApplicationState\n}\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local/state"))
    monkeypatch.setenv("ZJSTATUS_PLUGIN_DIR", str(plugin_dir))
    monkeypatch.setenv("ZJSTATUS_CACHE_FILE", str(cache))
    monkeypatch.setenv("ZJSTATUS_BASE_URL", release.as_uri())
    monkeypatch.setenv("ZJSTATUS_SHA256", digest)
    assert zellij_plugin.zjstatus_main([]) == 0
    assert (plugin_dir / "zjstatus.wasm").read_bytes() == b"wasm bytes\n"
    text = cache.read_text(encoding="utf-8")
    assert "other-plugin {" in text
    assert "zjstatus {" in text
    assert "    RunCommands" in text
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    # Matching stamp suppresses the download but still restores the grant.
    cache.unlink()
    monkeypatch.setenv("ZJSTATUS_BASE_URL", (tmp_path / "missing").as_uri())
    assert zellij_plugin.zjstatus_main([]) == 0
    assert "zjstatus {" in cache.read_text(encoding="utf-8")


def test_zellij_plugin_refuses_digest_mismatch_without_granting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import zellij_plugin

    home = tmp_path / "home"
    release = tmp_path / "release"
    release.mkdir()
    (release / "zjstatus.wasm").write_bytes(b"wasm bytes\n")
    plugin_dir = tmp_path / "plugins"
    cache = tmp_path / "permissions.kdl"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ZJSTATUS_PLUGIN_DIR", str(plugin_dir))
    monkeypatch.setenv("ZJSTATUS_CACHE_FILE", str(cache))
    monkeypatch.setenv("ZJSTATUS_BASE_URL", release.as_uri())
    monkeypatch.setenv("ZJSTATUS_SHA256", "0" * 64)
    assert zellij_plugin.zjstatus_main([]) == 1
    assert not (plugin_dir / "zjstatus.wasm").exists()
    assert not cache.exists()
    assert "checksum mismatch" in capsys.readouterr().err


# --- bootstrap-task helpers -------------------------------------------------


def test_bootstrap_remove_zellij_copy_and_git_maintenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import bootstrap

    home = tmp_path / "home"
    state = tmp_path / "state"
    local = home / ".local/bin/zellij"
    local.parent.mkdir(parents=True)
    local.write_text("copy", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state))
    bootstrap.remove_zellij_copy()
    assert local.exists()
    shim = home / ".local/share/mise/shims/zellij"
    shim.parent.mkdir(parents=True)
    write_executable(shim, "#!/bin/sh\nexit 0\n")
    bootstrap.remove_zellij_copy()
    assert not local.exists()
    local.write_text("copy", encoding="utf-8")
    shim.unlink()
    (home / "Applications/Zellij.app").mkdir(parents=True)
    bootstrap.remove_zellij_copy()
    assert not local.exists()
    local.symlink_to(tmp_path / "mise-zellij")
    bootstrap.remove_zellij_copy()
    assert local.is_symlink()

    # A fake git records maintenance registration and start calls.
    fake = tmp_path / "bin"
    log = tmp_path / "git.log"
    write_executable(
        fake / "git",
        f'''#!/bin/sh
printf 'git %s\\n' "$*" >> "{log}"
if [ "$1" = --version ]; then echo 'git version 2.45.0'; exit 0; fi
exit 0
''',
    )
    monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
    monkeypatch.setenv("SMORES_REPOS_ROOT", str(tmp_path))
    monkeypatch.setenv("SMORES_REPOS_DEPTH", "3")
    state.mkdir()
    (state / ".git").mkdir()
    repo1 = tmp_path / "github.com/smores56/homelab"
    repo1.mkdir(parents=True)
    (repo1 / ".git").mkdir()
    bootstrap._GitMaintenance().run()
    calls = log.read_text(encoding="utf-8")
    assert "maintenance register" in calls
    assert str(repo1.resolve()) in calls
    assert "maintenance start --scheduler=auto" in calls
    assert (home / ".local/state/dotfiles/git-maintenance.version").read_text(
        encoding="utf-8"
    ) == "git version 2.45.0\n"


def test_selected_profiles_reads_local_env_list_and_ignores_legacy_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import common

    home = tmp_path / "home"
    config = home / ".config"
    mise = config / "mise"
    mise.mkdir(parents=True)
    (mise / "miserc.local.toml").write_text(
        'env = ["desktop-linux", "personal"]\n', encoding="utf-8"
    )
    (mise / "config.local.toml").write_text(
        '[bootstrap]\ndotfile_groups = ["work"]\n', encoding="utf-8"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.delenv("MISE_ENV", raising=False)
    monkeypatch.delenv("DOTFILES_ENVS", raising=False)
    assert common.selected_profiles() == ["desktop-linux", "personal"]
    monkeypatch.setenv("MISE_ENV", "work")
    assert common.selected_profiles() == ["work"]
    monkeypatch.delenv("MISE_ENV")
    monkeypatch.setenv("DOTFILES_ENVS", "personal")
    assert common.selected_profiles() == ["personal"]
    monkeypatch.setenv("MISE_ENV", "work")
    assert common.selected_profiles() == ["personal"]
    monkeypatch.setenv("DOTFILES_ENVS", "")
    assert common.selected_profiles() == []


def test_install_user_dirs_reads_local_env_selection(
    tmp_path: Path, state_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import user_dirs

    home = tmp_path / "home"
    config = home / ".config"
    mise = config / "mise"
    mise.mkdir(parents=True)
    (mise / "miserc.local.toml").write_text(
        'env = ["desktop-linux", "personal"]\n', encoding="utf-8"
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.delenv("MISE_ENV", raising=False)
    monkeypatch.delenv("DOTFILES_ENVS", raising=False)
    assert user_dirs.main([]) == 0
    assert (home / "Sync").is_dir()
    assert (config / "gtk-3.0/bookmarks").is_file()


# --- wallpapers mirror ------------------------------------------------------


def test_wallpapers_syncs_fixed_public_url_and_releases_lock(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    log = tmp_path / "calls.log"
    rclone = tmp_path / "rclone"
    write_executable(
        rclone,
        f'''#!/bin/sh
printf '%s\\n' "$*" >> "{log}"
case "$1" in
  lsf) printf 'Standard/\\nUltrawide/\\n' ;;
  sync) mkdir -p "$3/Standard" ;;
esac
''',
    )
    home = tmp_path / "home"
    state = tmp_path / "state"
    dest = tmp_path / "wallpapers"
    env = {
        "HOME": str(home),
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "XDG_STATE_HOME": str(state),
        "WALLPAPERS_DEST": str(dest),
        "WALLPAPERS_RCLONE": str(rclone),
    }
    proc = subprocess.run(
        ["sh", str(dotfiles_group / "common/state/home/.local/bin/wallpapers"), "sync"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls[0].startswith("lsf :http,url='https://wallpapers.sammohr.dev/':")
    assert calls[1].startswith("sync :http,url='https://wallpapers.sammohr.dev/':")
    assert str(dest) in calls[1]
    assert not (state / "wallpapers/lock.d").exists()


def test_wallpapers_refuses_source_missing_aspect_without_syncing(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    log = tmp_path / "calls.log"
    rclone = tmp_path / "rclone"
    write_executable(
        rclone,
        f'''#!/bin/sh
printf '%s\\n' "$*" >> "{log}"
if [ "$1" = lsf ]; then
  printf 'Standard/\\n'
fi
''',
    )
    dest = tmp_path / "wallpapers/Standard"
    dest.mkdir(parents=True)
    (dest / "existing.jpg").write_bytes(b"wallpaper\n")
    env = {
        "HOME": str(tmp_path / "home"),
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "WALLPAPERS_DEST": str(tmp_path / "wallpapers"),
        "WALLPAPERS_RCLONE": str(rclone),
    }
    proc = subprocess.run(
        ["sh", str(dotfiles_group / "common/state/home/.local/bin/wallpapers"), "sync"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "missing Ultrawide/" in proc.stderr
    assert log.read_text(encoding="utf-8").startswith("lsf ")
    assert "sync " not in log.read_text(encoding="utf-8")
    assert (dest / "existing.jpg").is_file()


# --- profile layout helpers -------------------------------------------------


def test_profile_helpers_resolve_canonical_group_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import common

    state = tmp_path / "units" / "dotfiles" / "engine" / "state"
    state.mkdir(parents=True)
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state / ".." / ".." / "engine" / "state"))
    units = (tmp_path / "units").resolve()
    group = units / "dotfiles"
    assert common.group_root() == group
    assert common.profile_root("work") == units / "hosts/work/state/dotfiles/work"
    assert (
        common.profile_root("desktop-linux") == units / "hosts/laptop/state/dotfiles/desktop-linux"
    )
    assert (
        common.profile_state("desktop-linux") == units / "hosts/laptop/state/dotfiles/desktop-linux"
    )
    assert common.profile_home("desktop-macos") == (
        units / "hosts/work/state/dotfiles/desktop-macos/home"
    )
    assert common.profile_home("personal") == group / "personal" / "state" / "home"
    assert common.profile_config("common") == group / "common" / "state" / "mise.common.toml"
    assert common.profile_config("work") == (
        units / "hosts/work/state/dotfiles/work/mise.work.toml"
    )
    assert common.live_source_roots() == tuple(
        sorted(
            {
                root.resolve()
                for root in (
                    common.state_root(),
                    *(common.profile_state(name) for name in common.PROFILES),
                )
            }
        )
    )
    for path in (
        common.profile_root("work"),
        common.profile_state("desktop-linux"),
        common.profile_home("desktop-macos"),
        common.profile_config("work"),
        common.profile_root("personal"),
        common.profile_state("personal"),
        common.profile_home("personal"),
        common.profile_config("personal"),
    ):
        assert ".." not in path.parts
    with pytest.raises(ValueError, match="unknown dotfiles profile"):
        common.profile_home("other")
