"""Install the Linux desktop's pinned Rosé Pine icon pack and Flatpak overrides."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .common import digest_file, home, run, state_dir, uname_s

ICON_URL = "https://github.com/rose-pine/gtk/releases/download/v2.2.0/rose-pine-moon-icons.tar.gz"
ICON_SHA = "2953cecf761814cb429921f09832f32f38d80f5ee40acfd7bca5422979b44d40"


def _install_icons(icon_dir: Path, stamp: Path) -> None:
    if (
        stamp.is_file()
        and stamp.read_text(encoding="utf-8").strip() == ICON_SHA
        and (icon_dir / "rose-pine-moon-icons" / "index.theme").is_file()
    ):
        return
    with tempfile.TemporaryDirectory(prefix="rose-pine-icons.") as temporary:
        archive = Path(temporary) / "icons.tar.gz"
        curl = shutil.which("curl")
        ok = False
        if curl:
            result = subprocess.run(
                [curl, "-fsSL", ICON_URL, "-o", str(archive)],
                capture_output=True,
                check=False,
            )
            if result.returncode == 0 and archive.is_file() and digest_file(archive) == ICON_SHA:
                ok = True
        if not ok:
            print(
                "the Rosé Pine icon pack is unavailable; GTK icons stay Adwaita",
                file=sys.stderr,
            )
            return
        extracted = Path(temporary) / "unpacked"
        extracted.mkdir()
        try:
            with tarfile.open(archive, "r:gz") as tar:
                members = []
                for member in tar.getmembers():
                    name = Path(member.name)
                    if any(part.startswith("._") for part in name.parts):
                        continue
                    members.append(member)
                tar.extractall(extracted, members=members, filter="data")
        except (OSError, tarfile.TarError):
            print(
                "the Rosé Pine icon pack is unavailable; GTK icons stay Adwaita",
                file=sys.stderr,
            )
            return
        matches = [
            entry
            for entry in extracted.rglob("rose-pine-moon-icons")
            if entry.is_dir() and not any(part.startswith("._") for part in entry.parts)
        ]
        if matches:
            root = min(matches, key=lambda entry: len(entry.parts))
        else:
            roots = [entry for entry in extracted.iterdir() if entry.is_dir()]
            root = roots[0] if len(roots) == 1 else extracted
        icon_dir.mkdir(parents=True, exist_ok=True)
        destination = icon_dir / "rose-pine-moon-icons"
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(root, destination)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(ICON_SHA + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        print("usage: install-desktop-theme.sh", file=sys.stderr)
        return 2
    if uname_s() != "Linux":
        return 0
    icon_dir = home() / ".local" / "share" / "icons"
    stamp = state_dir() / "dotfiles" / "icons.sha256"
    _install_icons(icon_dir, stamp)
    flatpak = shutil.which("flatpak")
    if flatpak:
        for filesystem in (
            "xdg-config/gtk-3.0:ro",
            "xdg-config/gtk-4.0:ro",
            "xdg-data/icons:ro",
        ):
            result = run(
                [flatpak, "override", "--user", f"--filesystem={filesystem}"], capture=True
            )
            if result.returncode != 0:
                print(f"flatpak: could not set {filesystem} override", file=sys.stderr)
    gsettings = shutil.which("gsettings")
    if gsettings:
        run(
            [
                gsettings,
                "set",
                "org.gnome.desktop.interface",
                "gtk-theme",
                "adw-gtk3-dark",
            ],
            capture=True,
        )
        if (icon_dir / "rose-pine-moon-icons" / "index.theme").is_file():
            run(
                [
                    gsettings,
                    "set",
                    "org.gnome.desktop.interface",
                    "icon-theme",
                    "rose-pine-moon-icons",
                ],
                capture=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
