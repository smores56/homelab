#!/usr/bin/env bats
# The desktop-linux Flatpak lane is declared in mise: Bazaar and the app set
# come from the user Flathub remote, XDG_DATA_DIRS exposes their desktop
# entries, and the user timer updates them unattended.
load helpers

profile=$dotfiles_root/global/mise.desktop-linux.toml

@test "the desktop profile declares the GUI Flatpaks from Flathub" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import re, sys, tomllib
packages = tomllib.load(open(sys.argv[1], "rb"))["bootstrap"]["packages"]
expected = {
    "io.github.kolunmi.Bazaar",
    "com.valvesoftware.Steam",
    "com.discordapp.Discord",
    "org.kde.krita",
    "org.videolan.VLC",
    "com.transmissionbt.Transmission",
    "org.gnome.Evince",
    "md.obsidian.Obsidian",
    "org.gimp.GIMP",
    "com.fastmail.Fastmail",
    "org.gtk.Gtk3theme.adw-gtk3-dark",
}
flatpaks = {
    name.removeprefix("flatpak-user:"): spec
    for name, spec in packages.items()
    if name.startswith("flatpak-user:")
}
assert set(flatpaks) == expected, sorted(flatpaks)
for name, spec in flatpaks.items():
    assert spec == {"version": "latest", "os": ["linux"]}, (name, spec)
    assert re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_-]+)+", name), name
' "$profile"
    assert_success
}

@test "the pre-packages hook adds Flathub and the env exports Flatpak desktop entries" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
run = cfg["bootstrap"]["hooks"]["pre-packages"]["run"]
assert "flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo" in run, run
assert "flatpak remotes --user --columns=name" in run, run
assert run.index("flatpak remotes --user --columns=name") < run.index("flatpak remote-add"), run
parts = cfg["env"]["XDG_DATA_DIRS"].split(":")
assert parts[0] == "{{ env.HOME }}/.local/share", parts
assert "{{ env.HOME }}/.local/share/flatpak/exports/share" in parts, parts
assert "/var/lib/flatpak/exports/share" in parts, parts
' "$profile"
    assert_success
}

@test "the flatpak-update timer runs the user update unattended" {
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"
    run python3 -c '
import sys, tomllib
cfg = tomllib.load(open(sys.argv[1], "rb"))
units = cfg["bootstrap"]["linux"]["systemd"]["units"]
service = units["flatpak-update"]
argv = service["exec_start"].split()
assert service["type"] == "oneshot", service
assert argv[:3] == ["/usr/bin/flatpak", "update", "--user"], argv
assert "--noninteractive" in argv and "--assumeyes" in argv, argv
assert service["start"] is False and service["wanted_by"] == [], service
timer = units["flatpak-update-timer"]
assert timer["unit"] == "flatpak-update", timer
assert timer["on_calendar"] and timer["persistent"] is True, timer
assert timer["start"] is False, timer
limits = cfg["bootstrap"]["files"]["~/.config/systemd/user/dev.mise.flatpak-update.service.d/limits.conf"]["content"]
assert "StartLimitIntervalSec=600" in limits and "StartLimitBurst=3" in limits, limits
' "$profile"
    assert_success
}
