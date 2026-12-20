"""Structured invariants for the user domain's state files."""

from __future__ import annotations

import re
import stat
import tomllib
from pathlib import Path


def load_toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_every_non_template_toml_parses_and_shell_entrypoints_parse(state_root: Path) -> None:
    for path in sorted(state_root.rglob("*.toml")):
        text = path.read_text(encoding="utf-8")
        if "{{" in text or "{%" in text:
            continue
        tomllib.loads(text)
    for path in sorted((state_root / "scripts").glob("*.sh")):
        assert path.read_text(encoding="utf-8").startswith("#!"), path
        assert path.stat().st_mode & stat.S_IXUSR, f"shell script {path} is not executable"


def test_dotfiles_groups_select_expected_layout_and_fixed_copies(state_root: Path) -> None:
    config = load_toml(state_root / "global/conf.d/dotfiles.toml")
    groups = config["dotfile_groups"]
    assert set(groups) == {"common", "personal", "work", "desktop-macos", "desktop-linux"}
    for name, group in groups.items():
        assert (state_root / group["root"]).is_dir(), name
    common = groups["common"]
    assert ".config/sops/**" in common["exclude"]
    assert ".agents/**" in common["exclude"]
    entries = common["entries"]
    assert entries["~/.config/sops/sops.yaml"]["variants"] == [{"os": "linux"}]
    for key in (
        "~/.config/opencode/opencode.json",
        "~/.config/opencode/cli.json",
        "~/.config/opencode/AGENTS.md",
        "~/.config/opencode/plugins/idle-compact/index.ts",
    ):
        assert entries[key]["mode"] == "copy"
        assert entries[key]["permissions"] == "0644"
    assert entries["~/.config/eza/theme.yml"]["mode"] == "absent"
    for key in (
        "~/.local/bin/opencode",
        "~/.local/bin/opencode-local",
        "~/.local/bin/opencode-assistant",
    ):
        assert groups["personal"]["entries"][key]["mode"] == "copy"
        assert groups["personal"]["entries"][key]["permissions"] == "0755"
    work_entries = groups["work"]["entries"]
    for key in (
        "~/Library/LaunchAgents/dev.sammohr.tailscaled.plist",
        "~/.local/bin/tailscale",
        "~/.local/bin/ssh-agent-smortress",
    ):
        assert work_entries[key]["mode"] == "absent"
    desktop = groups["desktop-linux"]["entries"]
    for key in (
        "~/.config/matcha/config.json",
        "~/.config/thunderbird/userChrome.css",
        "~/.local/bin/obsidian",
        "~/.local/bin/gimp",
        "~/.local/bin/opencode-rune",
        "~/.local/bin/opencode-dev",
        "~/.local/share/applications/ai.opencode.desktop.dev.desktop",
        "~/.local/share/applications/waterfox.desktop",
        "~/Applications/OpenCode-Rune.AppImage",
        "~/Applications/OpenCode-Dev.AppImage",
        "~/Applications/opencode-desktop-linux-x86_64.AppImage",
        "~/Applications/opencode-desktop-linux-arm64.AppImage",
    ):
        assert desktop[key]["mode"] == "absent"
    for key in (
        "~/.local/bin/opencode-desktop",
        "~/.local/bin/opencode-desktop-seed",
    ):
        assert desktop[key]["mode"] == "copy"
        assert desktop[key]["permissions"] == "0755"
    assert desktop["~/.local/share/applications/ai.opencode.desktop.desktop"]["mode"] == "copy"
    assert (
        desktop["~/.local/share/applications/ai.opencode.desktop.desktop"]["permissions"] == "0644"
    )
    assert desktop["~/.config/glance/glance.yml"]["mode"] == "copy"
    assert desktop["~/.config/containers/systemd"]["mode"] == "symlink-each"
    assert config["dotfiles"]["~/.ssh"]["permissions"] == "0700"
    assert config["dotfiles"]["~/.ssh/id_smortress"]["permissions"] == "0600"


def test_mise_environment_selection_and_pins(state_root: Path) -> None:
    global_dir = state_root / "global"
    config = load_toml(global_dir / "config.toml")
    assert config["min_version"] == "2026.12.13"
    assert config["settings"]["task"]["logs"] is True
    assert config["tools"]["python"].startswith("3.")
    assert load_toml(global_dir / "miserc.toml")["auto_env"] is True
    personal = load_toml(global_dir / "mise.personal.toml")
    work = load_toml(global_dir / "mise.work.toml")
    assert personal["vars"]["repos_root"] == "~/Repos"
    assert personal["vars"]["repos_depth"] == "3"
    assert work["vars"]["repos_root"] == "~/Blitzy"
    assert work["vars"]["repos_depth"] == "1"
    assert "mise-history" in work["bootstrap"]["services"]
    assert "mise-history" not in config.get("bootstrap", {}).get("services", {})
    assert load_toml(global_dir / "mise.agent.toml")["min_version"] == config["min_version"]
    assert not (state_root / "common/.config/mise").exists()
    assert not (state_root / "common/.config/fish/config.fish").exists()
    activation = config["bootstrap"]["mise_shell_activate"]
    assert activation["bash"] is True and activation["zsh"] is True and activation["fish"] == "auto"


def test_fish_plugins_and_font_source_are_commit_pinned(state_root: Path) -> None:
    config = load_toml(state_root / "global/conf.d/bootstrap.toml")
    repos = config["bootstrap"]["repos"]
    assert {
        "~/.local/share/fish-plugins/pure",
        "~/.local/share/fish-plugins/async-prompt",
        "~/.local/share/fish-plugins/done",
    } <= set(repos)
    for name, spec in repos.items():
        assert re.fullmatch(r"[0-9a-f]{40}", spec["ref"]), name
    for fish in (state_root / "common/.config/fish").rglob("*.fish"):
        for line in fish.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert not re.search(r"\b(curl|wget)\b", stripped), f"{fish}: {line}"


def test_systemd_unit_shapes_and_dropins(state_root: Path) -> None:
    global_dir = state_root / "global"
    personal = load_toml(global_dir / "mise.personal.toml")
    units = personal["bootstrap"]["linux"]["systemd"]["units"]
    main = units["zellij-main"]
    web = units["zellij-web"]
    assert main["start"] is False and main["wanted_by"] == []
    assert main["type"] == "oneshot"
    assert web["type"] == "simple"
    assert web["restart"] == "always" and web["restart_sec"] == "5s"
    for key in ("PATH", "TERM", "XDG_CACHE_HOME", "XDG_DATA_HOME", "SSH_AUTH_SOCK"):
        assert main["environment"][key] == web["environment"][key]
    main_policy = personal["bootstrap"]["files"][
        "~/.config/systemd/user/dev.mise.zellij-main.service.d/policy.conf"
    ]["content"]
    web_policy = personal["bootstrap"]["files"][
        "~/.config/systemd/user/dev.mise.zellij-web.service.d/policy.conf"
    ]["content"]
    assert "ConditionUser=smores" in main_policy and "KillMode=process" in main_policy
    assert "StartLimitBurst=10" in web_policy and "KillMode=process" in web_policy
    agent = load_toml(global_dir / "mise.agent.toml")
    agent_units = agent["bootstrap"]["linux"]["systemd"]["units"]
    assert agent_units["opencode-update"]["start"] is False
    assert agent_units["opencode-update"]["wanted_by"] == []
    assert (
        "ConditionUser=agent"
        in agent["bootstrap"]["files"][
            "~/.config/systemd/user/dev.mise.opencode-update.service.d/policy.conf"
        ]["content"]
    )
    assert (
        "ConditionUser=agent"
        in agent["bootstrap"]["files"][
            "~/.config/systemd/user/dev.mise.opencode-update-timer.timer.d/policy.conf"
        ]["content"]
    )
    units_files = list(state_root.rglob("*.service"))
    assert not any(path.name == "opencode.service" for path in units_files)


def test_build_lock_covers_all_desktop_platforms(state_root: Path) -> None:
    build = load_toml(state_root / "mise.build.toml")
    assert {"core:zig", "conda:ncurses", "core:go"} <= set(build["tools"])
    lock = load_toml(state_root / "mise.build.lock")
    platforms = {"platforms.linux-x64", "platforms.linux-arm64", "platforms.macos-arm64"}
    for tool in ("zig", "conda:ncurses", "go"):
        entry = lock["tools"][tool][0]
        assert platforms <= set(entry), tool


def test_ssh_configs_keep_agent_forwarding_scoped_and_private(state_root: Path) -> None:
    config = (state_root / "personal/.ssh/config").read_text(encoding="utf-8")
    smortress = (state_root / "personal/.ssh/smortress.conf").read_text(encoding="utf-8")
    assert "IdentityAgent ~/.1password/agent.sock" in config
    assert "IdentityAgent ~/.ssh/agent.sock" in smortress
    assert "ForwardAgent yes" in smortress
    assert "ControlMaster no" in smortress
    assert "Host smoresnet" in smortress
    edge = smortress.split("Host smoresnet", 1)[1]
    assert "ForwardAgent no" in edge
    assert not (state_root / "work/.ssh").exists()
    assert not (state_root / "personal/.ssh/id_smortress").exists()


def test_retired_software_and_secret_material_are_absent(state_root: Path) -> None:
    forbidden = re.compile(
        r"AGE-SECRET-KEY-|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    )
    for path in sorted(state_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix in {".png", ".wasm"} or path.name == "dotfiles.json":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        match = forbidden.search(text)
        assert match is None, f"{path} contains secret material {match.group(0)[:20]!r}"
    assert not (state_root / "common/.config/obsidian").exists()
    assert not (state_root / "desktop-linux/.local/bin/obsidian").exists()


def test_stremio_quadlet_uses_wants_digest_and_state_volume(state_root: Path) -> None:
    systemd = state_root / "desktop-linux/.config/containers/systemd"
    container = (systemd / "stremio-server.container").read_text(encoding="utf-8")
    file = (systemd / "Containerfile").read_text(encoding="utf-8")
    assert "Wants=network-online.target stremio-server-build.service" in container
    assert not re.search(r"(?m)^Requires=", container)
    assert "stremio-state.volume:/root/.stremio-server" in container
    assert "PublishPort=127.0.0.1:11470:11470" in container
    assert re.search(r"docker\.io/stremio/server@sha256:[0-9a-f]{64}", file)
    assert '"-fps_mode"' in file and '"-bsf:v"' in file


def test_desktop_linux_flatpaks_cover_gui_apps_with_native_zen(state_root: Path) -> None:
    desktop = load_toml(state_root / "global/mise.desktop-linux.toml")
    packages = desktop["bootstrap"]["packages"]
    assert packages["flatpak-user:org.musescore.MuseScore"] == {
        "version": "latest",
        "os": ["linux"],
    }
    assert "flatpak-user:app.zen_browser.zen" not in packages
    assert "flatpak-user:net.waterfox.waterfox" not in packages
    assert "flatpak-user:com.fastmail.Fastmail" in packages
    assert "flatpak-user:org.gimp.GIMP" in packages
    assert "flatpak-user:md.obsidian.Obsidian" in packages


def test_umbriel_autostart_leaves_1password_to_its_xdg_entry(state_root: Path) -> None:
    text = (state_root / "desktop-linux/.config/umbriel/config.toml.tera").read_text(
        encoding="utf-8"
    )
    assert 'autostart = ["noctalia"]' in text
    assert "1password --silent" not in text
