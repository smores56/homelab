"""The `bootstrap` task: the machine steps mise does not manage declaratively."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .common import (
    config_root,
    data_dir,
    digest_file,
    expand_tilde,
    home,
    log,
    profile_home,
    run,
    state_dir,
    state_root,
    uname_s,
)

PREFIX = "bootstrap"
FONT_VERSION = "3.5.1"
FONT_DIGEST = "ae598e9401e2846aa3ee364513715de0490b844a4b54f0768991f45f23aa8369"
FONT_URL = "https://github.com/ryanoasis/nerd-fonts/releases/download/v3.5.1/CascadiaCode.tar.xz"
FONT_FACES = tuple(
    f"CaskaydiaCoveNerdFontMono-{style}.ttf"
    for style in ("Regular", "Italic", "SemiBold", "SemiBoldItalic", "Bold", "BoldItalic")
)
OLD_FONT_FACES = (
    "GoogleSansCode-MONO-VF.ttf",
    "GoogleSansCode-Italic-MONO-VF.ttf",
    "IosevkaTerm-Regular.ttf",
    "GoogleSansCodeNerdFontMono-Regular.ttf",
    "GoogleSansCodeNerdFontMono-Italic.ttf",
    "GoogleSansCodeNerdFontMono-Bold.ttf",
    "GoogleSansCodeNerdFontMono-BoldItalic.ttf",
)
EMOJI_DIGEST = "15671215ab769fdc7162a045d56fd7d7e477c51b04e6b3c761d914d8fdd6cc44"
EMOJI_URL = "https://raw.githubusercontent.com/googlefonts/noto-emoji/99701e07d3d1fe1bdbcdb14964547f0fd592966f/2D/fonts/NotoColorEmoji.ttf"


def _sibling(name: str) -> Path:
    return state_root() / "scripts" / name


def _script(name: str) -> subprocess.CompletedProcess[str]:
    path = _sibling(name)
    if not path.is_file():
        return subprocess.CompletedProcess([str(path)], 1, "", f"{path} is missing")
    result = subprocess.run(["sh", str(path)], check=False)
    return subprocess.CompletedProcess(result.args, result.returncode, "", "")


def tighten_checkout_ssh() -> None:
    root = profile_home("personal") / ".ssh"
    for name in ("config", "smortress.conf"):
        path = root / name
        if path.exists():
            try:
                path.chmod(0o600)
            except OSError:
                pass


def remove_zellij_copy() -> None:
    path = home() / ".local" / "bin" / "zellij"
    if not path.is_file() or path.is_symlink():
        return
    shim = data_dir() / "mise" / "shims" / "zellij"
    if (
        not os.access("/usr/bin/zellij", os.X_OK)
        and not (shim.is_file() and os.access(shim, os.X_OK))
        and not (home() / "Applications" / "Zellij.app").is_dir()
    ):
        return
    path.unlink(missing_ok=True)
    log(PREFIX, "removed the setup screen's zellij copy from ~/.local/bin")


def _maintenance_scheduled() -> bool:
    stamp = state_dir() / "dotfiles" / "git-maintenance.version"
    version = run(["git", "--version"]).stdout.strip()
    if not stamp.is_file() or stamp.read_text(encoding="utf-8").strip() != version:
        return False
    if uname_s() == "Linux":
        if shutil.which("systemctl") is None:
            return False
        if not (config_root() / "systemd" / "user" / "git-maintenance@.service").is_file():
            return False
        for timer in ("hourly", "daily", "weekly"):
            result = run(
                ["systemctl", "--user", "is-enabled", "--quiet", f"git-maintenance@{timer}.timer"],
                capture=True,
            )
            if result.returncode != 0:
                return False
        return True
    if uname_s() == "Darwin":
        for freq in ("hourly", "daily", "weekly"):
            if not (
                home() / "Library" / "LaunchAgents" / f"org.git-scm.git.{freq}.plist"
            ).is_file():
                return False
            result = run(
                ["launchctl", "print", f"gui/{os.getuid()}/org.git-scm.git.{freq}"],
                capture=True,
            )
            if result.returncode != 0:
                return False
        return True
    return False


class _GitMaintenance:
    def __init__(self) -> None:
        self.local_cfg = home() / ".config" / "git" / "local.inc"
        self.first: str | None = None

    def register_checkout(self, directory: str) -> None:
        result = run(
            ["git", "-C", directory, "maintenance", "register"],
            env={"GIT_CONFIG_GLOBAL": str(self.local_cfg)},
            capture=True,
        )
        if result.returncode != 0:
            log(PREFIX, f"could not register {directory} for git maintenance")
        if self.first is None:
            self.first = directory

    def register_repos_root(self) -> None:
        root = os.environ.get("SMORES_REPOS_ROOT") or None
        if not root:
            result = run(["git", "config", "--get", "smores.reposRoot"], capture=True)
            root = result.stdout.strip() if result.returncode == 0 else ""
        root = expand_tilde(root)
        if not root or not Path(root).is_dir():
            return
        root_phys = Path(root).resolve()
        depth = os.environ.get("SMORES_REPOS_DEPTH")
        if not depth:
            result = run(["git", "config", "--get", "smores.reposDepth"], capture=True)
            depth = result.stdout.strip() if result.returncode == 0 else ""
        depth = depth or "3"
        if depth not in {"1", "2", "3", "4"}:
            log(
                PREFIX,
                f"smores.reposDepth '{depth}' names no layout; skipping maintenance registration",
            )
            return
        pattern = "/".join(["*"] * int(depth))
        for directory in sorted(root_phys.glob(pattern)):
            if not directory.is_dir() or not (directory / ".git").is_dir():
                continue
            physical = directory.resolve()
            if not physical.is_relative_to(root_phys):
                continue
            self.register_checkout(str(physical))

    def run(self) -> None:
        try:
            self.local_cfg.parent.mkdir(parents=True, exist_ok=True)
            self.local_cfg.touch(exist_ok=True)
        except OSError:
            return
        if (
            home() / ".config" / "systemd" / "user" / "dev.mise.git-fetch-timer.timer"
        ).is_file() or (home() / "Library" / "LaunchAgents" / "dev.mise.git-fetch.plist").is_file():
            result = run(
                [
                    "git",
                    "config",
                    "--file",
                    str(self.local_cfg),
                    "maintenance.prefetch.enabled",
                    "false",
                ],
                capture=True,
            )
            if result.returncode != 0:
                log(PREFIX, f"could not disable the scheduled prefetch in {self.local_cfg}")
        root = state_root()
        if (root / ".git").exists():
            self.register_checkout(str(root.resolve()))
        else:
            result = run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture=True)
            if result.returncode == 0 and result.stdout.strip():
                self.register_checkout(str(Path(result.stdout.strip()).resolve()))
        self.register_repos_root()
        if self.first is None:
            return
        if _maintenance_scheduled():
            return
        result = run(
            ["git", "-C", self.first, "maintenance", "start", "--scheduler=auto"],
            env={"GIT_CONFIG_GLOBAL": str(self.local_cfg)},
            capture=True,
        )
        if result.returncode == 0:
            version_file = state_dir() / "dotfiles" / "git-maintenance.version"
            version_file.parent.mkdir(parents=True, exist_ok=True)
            version_file.write_text(
                run(["git", "--version"]).stdout.strip() + "\n", encoding="utf-8"
            )
        else:
            log(PREFIX, "could not start the git maintenance scheduler; run it once by hand")


def _font_dir() -> Path:
    return (
        home() / "Library" / "Fonts"
        if uname_s() == "Darwin"
        else home() / ".local" / "share" / "fonts"
    )


def _fc_cache() -> None:
    if uname_s() == "Linux" and shutil.which("fc-cache"):
        run(["fc-cache", "-f"], capture=True)


def install_cascadia_nerd_font() -> int:
    directory = _font_dir()
    stamp = state_dir() / "dotfiles" / "CaskaydiaCoveNerdFont.version"
    if (
        stamp.is_file()
        and stamp.read_text(encoding="utf-8").strip() == FONT_VERSION
        and all((directory / face).is_file() for face in FONT_FACES)
    ):
        return 0
    log(PREFIX, f"installing CaskaydiaCove Nerd Font {FONT_VERSION}")
    with tempfile.TemporaryDirectory(prefix="cascadia-nerd.") as temporary:
        archive = Path(temporary) / "CascadiaCode.tar.xz"
        curl = shutil.which("curl")
        result = (
            subprocess.run(
                [curl, "-fsSL", "--retry", "3", "-o", str(archive), FONT_URL],
                capture_output=True,
                check=False,
            )
            if curl
            else None
        )
        if result is None or result.returncode != 0:
            log(PREFIX, "could not download CaskaydiaCove Nerd Font")
            return 1
        if digest_file(archive) != FONT_DIGEST:
            log(PREFIX, "CaskaydiaCove Nerd Font checksum mismatch; leaving the old files alone")
            return 1
        extracted = Path(temporary) / "faces"
        extracted.mkdir()
        try:
            with tarfile.open(archive, "r:xz") as tar:
                members = [tar.getmember(face) for face in FONT_FACES]
                tar.extractall(extracted, members=members, filter="data")
        except (OSError, KeyError, tarfile.TarError):
            log(PREFIX, "could not extract CaskaydiaCove Nerd Font")
            return 1
        directory.mkdir(parents=True, exist_ok=True)
        for old in OLD_FONT_FACES:
            (directory / old).unlink(missing_ok=True)
        (stamp.parent / "GoogleSansCodeNerdFont.version").unlink(missing_ok=True)
        for face in FONT_FACES:
            shutil.copyfile(extracted / face, directory / face)
            (directory / face).chmod(0o644)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(FONT_VERSION + "\n", encoding="utf-8")
    _fc_cache()
    return 0


def install_noto_color_emoji() -> int:
    directory = _font_dir()
    destination = directory / "NotoColorEmoji.ttf"
    if destination.is_file() and digest_file(destination) == EMOJI_DIGEST:
        return 0
    log(PREFIX, "installing Noto Color Emoji")
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / "NotoColorEmoji.ttf.new"
    temporary.unlink(missing_ok=True)
    curl = shutil.which("curl")
    result = (
        subprocess.run(
            [curl, "-fsSL", "--retry", "3", "-o", str(temporary), EMOJI_URL],
            capture_output=True,
            check=False,
        )
        if curl
        else None
    )
    if result is None or result.returncode != 0:
        log(PREFIX, "could not download Noto Color Emoji")
        temporary.unlink(missing_ok=True)
        return 1
    if not temporary.is_file() or digest_file(temporary) != EMOJI_DIGEST:
        log(PREFIX, "Noto Color Emoji checksum mismatch; leaving the old file alone")
        temporary.unlink(missing_ok=True)
        return 1
    os.replace(temporary, destination)
    _fc_cache()
    return 0


def _start_timers() -> None:
    if uname_s() != "Linux" or shutil.which("systemctl") is None:
        return
    for unit in (
        "dev.mise.git-fetch-timer.timer",
        "dev.mise.wallpapers-timer.timer",
        "dev.mise.flatpak-update-timer.timer",
    ):
        if (home() / ".config" / "systemd" / "user" / unit).is_file():
            if run(["systemctl", "--user", "start", unit], capture=True).returncode != 0:
                log(PREFIX, f"could not start {unit}")
    enabled = run(
        ["systemctl", "--user", "is-enabled", "--quiet", "dev.mise.yubikey-touch-detector.service"],
        capture=True,
    )
    if enabled.returncode == 0:
        if (
            run(
                ["systemctl", "--user", "start", "dev.mise.yubikey-touch-detector.service"],
                capture=True,
            ).returncode
            != 0
        ):
            log(PREFIX, "could not start the YubiKey touch notifier; touch prompts will not notify")


def _prepare_path() -> None:
    entries = [
        str(home() / ".local" / "bin"),
        str(data_dir() / "mise" / "shims"),
        os.environ.get("PATH", ""),
    ]
    os.environ["PATH"] = ":".join(entry for entry in entries if entry)


def main(argv: list[str] | None = None) -> int:
    del argv
    _prepare_path()
    tighten_checkout_ssh()
    try:
        remove_zellij_copy()
    except OSError:
        log(PREFIX, "could not remove the setup screen's zellij copy")
    secrets_failed = False
    if _script("decrypt-secrets.sh").returncode != 0:
        secrets_failed = True
        log(PREFIX, "secrets refresh failed; run scripts/decrypt-secrets.sh by hand to see why")
    _GitMaintenance().run()
    _start_timers()
    if install_cascadia_nerd_font() != 0:
        log(
            PREFIX, "the terminal font is missing; run scripts/bootstrap-task.sh by hand to see why"
        )
    if install_noto_color_emoji() != 0:
        log(
            PREFIX,
            "terminal emoji will not render; run scripts/bootstrap-task.sh by hand to see why",
        )
    if uname_s() == "Linux":
        _script("add-sudo-credential.sh")
        if _script("check-sudo-pins.sh").returncode != 0:
            log(PREFIX, "the sudo pin check needs attention; see the lines above")
    status = run(["mise", "dot", "status", "--missing", "--json"], capture=True)
    if status.returncode != 0:
        table = run(["mise", "dot", "status", "--missing"], capture=True)
        if table.stdout:
            print(table.stdout, file=sys.stderr, end="")
        if table.stderr:
            print(table.stderr, file=sys.stderr, end="")
        return 1
    return 1 if secrets_failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
