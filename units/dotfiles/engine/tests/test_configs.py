"""Structured invariants for the dotfiles engine and profile units."""

from __future__ import annotations

import json
import re
import stat
import tomllib
from pathlib import Path

PROFILE_UNITS = ("common", "personal", "work", "desktop-linux", "desktop-macos")
INCLUDE_ALLOWED_SECTIONS = frozenset(
    {
        "min_version",
        "tools",
        "tool_alias",
        "alias",
        "shell_alias",
        "plugins",
        "wrappers",
        "hooks",
        "env",
        "env_path",
        "vars",
        "bootstrap",
    }
)
FORBIDDEN_PROFILE_SECTIONS = frozenset({"settings", "dotfiles", "dotfile_groups"})


def load_toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def profile_state(dotfiles_group: Path, name: str) -> Path:
    return dotfiles_group / name / "state"


def profile_home(dotfiles_group: Path, name: str) -> Path:
    return profile_state(dotfiles_group, name) / "home"


def profile_config(dotfiles_group: Path, name: str) -> Path:
    return profile_state(dotfiles_group, name) / f"mise.{name}.toml"


def test_every_non_template_toml_parses_and_shell_entrypoints_parse(
    dotfiles_group: Path, state_root: Path
) -> None:
    for path in sorted(dotfiles_group.rglob("*.toml")):
        text = path.read_text(encoding="utf-8")
        if "{{" in text or "{%" in text:
            continue
        tomllib.loads(text)
    for path in sorted((state_root / "scripts").glob("*.sh")):
        assert path.read_text(encoding="utf-8").startswith("#!"), path
        assert path.stat().st_mode & stat.S_IXUSR, f"shell script {path} is not executable"


def test_agent_opencode_template_is_mcp_only_and_instructs_agent_tools(
    dotfiles_group: Path,
) -> None:
    common_home = profile_home(dotfiles_group, "common")
    opencode = common_home / ".config/opencode/opencode.json"
    config = json.loads(opencode.read_text(encoding="utf-8"))
    assert "websearch" not in config
    assert "tinyfish" not in opencode.read_text(encoding="utf-8").lower()
    instructions = (common_home / ".config/opencode/AGENTS.md").read_text(encoding="utf-8")
    for needle in (
        "agent-tools",
        "http://10.89.79.2:18014/mcp",
        "https://agent-tools.stonecat-jazz.ts.net/mcp",
        "gh",
        "GitHub PAT",
        "git push",
        "search",
        "fetch_content",
        "deep-research",
    ):
        assert needle in instructions, needle


def test_profile_units_hold_payloads_and_include_only_allowed_sections(
    dotfiles_group: Path,
) -> None:
    for name in PROFILE_UNITS:
        unit = dotfiles_group / name
        manifest = load_toml(unit / "unit.toml")
        assert manifest["kind"] == "profile", name
        assert manifest["scope"] == "user", name
        home = profile_home(dotfiles_group, name)
        assert home.is_dir(), f"{name} has no state/home payload directory"
        config = profile_config(dotfiles_group, name)
        assert config.is_file(), f"{name} has no state/mise.{name}.toml config"
        data = load_toml(config)
        assert not (set(data) & FORBIDDEN_PROFILE_SECTIONS), name
        assert set(data) <= INCLUDE_ALLOWED_SECTIONS, f"{name} has non-includable sections"
        assert not list(home.rglob("mise.*.toml")), f"{name} config is inside its payload"
        assert not list(home.rglob("*.lock")), f"{name} lock is inside its payload"
        assert config.parent != home and not config.is_relative_to(home), name


def test_bootstrap_hook_canonicalizes_sibling_payload_paths(state_root: Path) -> None:
    config = load_toml(state_root / "global/conf.d/bootstrap.toml")
    hook = config["bootstrap"]["hooks"]["pre-dotfiles"]["run"]
    assert 'common_home="$checkout/../../common/state/home"' not in hook
    assert "group_root=$(CDPATH='' cd -- \"$checkout/../..\" && pwd -P)" in hook
    assert 'common_home="$group_root/common/state/home"' in hook


def test_miserc_enables_env_gated_fragments_and_base_is_common_only(
    dotfiles_group: Path, state_root: Path
) -> None:
    global_dir = state_root / "global"
    miserc = load_toml(global_dir / "miserc.toml")
    assert miserc["env_conf_d"] is True
    assert miserc["auto_env"] is True
    base_path = global_dir / "conf.d/dotfiles.toml"
    base = load_toml(base_path)
    assert set(base["dotfile_groups"]) == {"common"}
    common_include = "../../../../common/state/mise.common.toml"
    assert base["include"] == [common_include]
    assert (base_path.parent / common_include).resolve() == profile_config(
        dotfiles_group, "common"
    ).resolve()
    assert "dotfiles" in base
    for name in ("personal", "work", "desktop-linux", "desktop-macos"):
        assert not (global_dir / f"mise.{name}.toml").exists(), f"flat wrapper remains for {name}"
        fragment_path = global_dir / "conf.d" / name / f"mise.{name}.toml"
        assert fragment_path.is_file(), name
        fragment = load_toml(fragment_path)
        include = f"../../../../../{name}/state/mise.{name}.toml"
        assert fragment["include"] == [include], name
        resolved = (fragment_path.parent / include).resolve()
        assert resolved == profile_config(dotfiles_group, name).resolve(), name
        assert set(fragment["dotfile_groups"]) == {name}, name
        assert fragment["dotfile_groups"][name]["root"] == f"../../{name}/state/home", name
        if name == "work":
            assert fragment["dotfiles"]["~/.claude/settings.json"]["mode"] == "track-local"
            assert "dotfiles" not in load_toml(profile_config(dotfiles_group, name))
        else:
            assert "dotfiles" not in fragment, name
    assert not (global_dir / "mise.common.toml").exists()


def test_host_presets_cover_every_named_machine(state_root: Path) -> None:
    presets = load_toml(state_root / "global/presets.toml")["hosts"]
    assert presets == {
        "smorespro": ["desktop-linux", "personal"],
        "smoreswork": ["desktop-macos", "work"],
        "smortress": ["personal"],
        "smoresnet": ["personal"],
    }


def test_dotfiles_groups_select_expected_layout_and_fixed_copies(
    dotfiles_group: Path, state_root: Path
) -> None:
    base = load_toml(state_root / "global/conf.d/dotfiles.toml")
    groups = {}
    for name in PROFILE_UNITS:
        if name == "common":
            groups[name] = base["dotfile_groups"][name]
        else:
            fragment = load_toml(state_root / "global/conf.d" / name / f"mise.{name}.toml")
            groups[name] = fragment["dotfile_groups"][name]
    assert set(groups) == set(PROFILE_UNITS)
    for name, group in groups.items():
        assert group["root"] == f"../../{name}/state/home", name
        assert (state_root / group["root"]).resolve() == profile_home(
            dotfiles_group, name
        ).resolve()
    common = groups["common"]
    assert ".agents/**" in common["exclude"]
    assert not any("sops" in pattern for pattern in common["exclude"])
    entries = common["entries"]
    assert not any("sops" in key for key in entries)
    for key in (
        "~/.config/opencode/opencode.json",
        "~/.config/opencode/cli.json",
        "~/.config/opencode/AGENTS.md",
        "~/.config/opencode/plugins/idle-compact/index.ts",
    ):
        assert entries[key]["mode"] == "copy"
        assert entries[key]["permissions"] == "0644"
    for relative in (
        "plugin.toml",
        "init.ts",
        "index.ts",
        "rpc.ts",
        "lib/activity.ts",
        "lib/context.ts",
        "lib/relay.ts",
        "lib/runtime.ts",
        "lib/state.ts",
        "lib/tools.ts",
    ):
        entry = entries[f"~/.config/opencode/plugins/one-coordinator/{relative}"]
        assert entry["mode"] == "copy", relative
        assert entry["permissions"] == "0644", relative
    for key in (
        "~/.local/bin/opencode",
        "~/.local/bin/opencode-local",
        "~/.local/bin/opencode-assistant",
    ):
        assert groups["personal"]["entries"][key]["mode"] == "copy"
        assert groups["personal"]["entries"][key]["permissions"] == "0755"
    desktop = groups["desktop-linux"]["entries"]
    for key in (
        "~/.local/bin/opencode-desktop",
        "~/.local/bin/opencode-desktop-seed",
        "~/.local/share/applications/ai.opencode.desktop.desktop",
        "~/.local/opt/opencode-desktop/opencode-desktop-linux-x86_64.AppImage",
        "~/.local/opt/opencode-desktop/opencode-desktop-linux-arm64.AppImage",
        "~/.local/share/icons/hicolor/32x32/apps/opencode.png",
        "~/.local/share/icons/hicolor/64x64/apps/opencode.png",
        "~/.local/share/icons/hicolor/128x128/apps/opencode.png",
        "~/.local/share/icons/hicolor/256x256/apps/opencode.png",
        "~/.local/share/icons/hicolor/512x512/apps/opencode.png",
    ):
        assert desktop[key]["mode"] == "absent", key
    assert desktop["~/.config/glance/glance.yml"]["mode"] == "copy"
    assert desktop["~/.config/containers/systemd"]["mode"] == "symlink-each"
    assert base["dotfiles"]["~/.ssh"]["permissions"] == "0700"
    assert base["dotfiles"]["~/.ssh/id_smortress"]["permissions"] == "0600"


def test_mise_environment_selection_and_pins(dotfiles_group: Path, state_root: Path) -> None:
    global_dir = state_root / "global"
    config = load_toml(global_dir / "config.toml")
    assert config["min_version"] == "2026.12.13"
    assert config["settings"]["task"]["logs"] is True
    assert config["tools"]["python"].startswith("3.")
    miserc = load_toml(global_dir / "miserc.toml")
    assert miserc["auto_env"] is True and miserc["env_conf_d"] is True
    personal = load_toml(profile_config(dotfiles_group, "personal"))
    work = load_toml(profile_config(dotfiles_group, "work"))
    assert personal["vars"]["repos_root"] == "~/Repos"
    assert personal["vars"]["repos_depth"] == "3"
    assert work["vars"]["repos_root"] == "~/Blitzy"
    assert work["vars"]["repos_depth"] == "1"
    assert "mise-history" in work["bootstrap"]["services"]
    assert "mise-history" not in config.get("bootstrap", {}).get("services", {})
    assert load_toml(global_dir / "mise.agent.toml")["min_version"] == config["min_version"]
    assert not (profile_home(dotfiles_group, "common") / ".config/mise").exists()
    assert not (profile_home(dotfiles_group, "common") / ".config/fish/config.fish").exists()
    activation = config["bootstrap"]["mise_shell_activate"]
    assert activation["bash"] is True and activation["zsh"] is True and activation["fish"] == "auto"


def test_fish_plugins_and_font_source_are_commit_pinned(
    dotfiles_group: Path, state_root: Path
) -> None:
    config = load_toml(state_root / "global/conf.d/bootstrap.toml")
    repos = config["bootstrap"]["repos"]
    assert {
        "~/.local/share/fish-plugins/pure",
        "~/.local/share/fish-plugins/async-prompt",
        "~/.local/share/fish-plugins/done",
    } <= set(repos)
    for name, spec in repos.items():
        assert re.fullmatch(r"[0-9a-f]{40}", spec["ref"]), name
    for fish in (profile_home(dotfiles_group, "common") / ".config/fish").rglob("*.fish"):
        for line in fish.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert not re.search(r"\b(curl|wget)\b", stripped), f"{fish}: {line}"


def test_systemd_unit_shapes_and_dropins(dotfiles_group: Path, state_root: Path) -> None:
    global_dir = state_root / "global"
    personal = load_toml(profile_config(dotfiles_group, "personal"))
    units = personal["bootstrap"]["linux"]["systemd"]["units"]
    main = units["zellij-main"]
    web = units["zellij-web"]
    assert main["start"] is False and main["wanted_by"] == []
    assert main["type"] == "oneshot"
    assert web["type"] == "simple"
    assert web["restart"] == "always" and web["restart_sec"] == "5s"
    assert (
        main["exec_start"]
        == "-%h/.local/share/mise/shims/zellij attach smortress --create-background"
    )
    assert web["exec_start"] == "%h/.local/share/mise/shims/zellij web --ip 127.0.0.1 --port 8082"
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
    assert agent["tools"]["github:sst/opencode"]["version"] == "2.6.6"
    assert agent["tools"]["github:vercel-labs/agent-browser"]["version"] == "0.45.0"
    assert "bootstrap" not in agent
    units_files = list(dotfiles_group.rglob("*.service"))
    assert not any(path.name == "opencode.service" for path in units_files)


def test_build_lock_covers_all_desktop_platforms(state_root: Path) -> None:
    build = load_toml(state_root / "mise.build.toml")
    assert {"core:zig", "conda:ncurses", "core:go"} <= set(build["tools"])
    lock = load_toml(state_root / "mise.build.lock")
    platforms = {"platforms.linux-x64", "platforms.linux-arm64", "platforms.macos-arm64"}
    for tool in ("zig", "conda:ncurses", "go"):
        entry = lock["tools"][tool][0]
        assert platforms <= set(entry), tool


def test_ssh_configs_keep_agent_forwarding_scoped_and_private(dotfiles_group: Path) -> None:
    personal_home = profile_home(dotfiles_group, "personal")
    config = (personal_home / ".ssh/config").read_text(encoding="utf-8")
    smortress = (personal_home / ".ssh/smortress.conf").read_text(encoding="utf-8")
    assert "IdentityAgent ~/.1password/agent.sock" in config
    assert "IdentityAgent ~/.ssh/agent.sock" in smortress
    assert "ForwardAgent yes" in smortress
    assert "ControlMaster no" in smortress
    assert "Host smoresnet" in smortress
    edge = smortress.split("Host smoresnet", 1)[1]
    assert "ForwardAgent no" in edge
    assert not (profile_home(dotfiles_group, "work") / ".ssh").exists()
    assert not (personal_home / ".ssh/id_smortress").exists()


def test_retired_software_and_secret_material_are_absent(
    dotfiles_group: Path, state_root: Path
) -> None:
    forbidden = re.compile(
        r"AGE-SECRET-KEY-|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    )
    roots = [state_root, *(profile_state(dotfiles_group, name) for name in PROFILE_UNITS)]
    for root in roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            if path.suffix in {".png", ".wasm"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            match = forbidden.search(text)
            assert match is None, f"{path} contains secret material {match.group(0)[:20]!r}"
    assert not (profile_home(dotfiles_group, "common") / ".config/obsidian").exists()
    assert not (profile_home(dotfiles_group, "desktop-linux") / ".local/bin/obsidian").exists()


def test_stremio_quadlet_uses_wants_digest_and_state_volume(dotfiles_group: Path) -> None:
    systemd = profile_home(dotfiles_group, "desktop-linux") / ".config/containers/systemd"
    container = (systemd / "stremio-server.container").read_text(encoding="utf-8")
    file = (systemd / "Containerfile").read_text(encoding="utf-8")
    assert "Wants=network-online.target stremio-server-build.service" in container
    assert not re.search(r"(?m)^Requires=", container)
    assert "stremio-state.volume:/root/.stremio-server" in container
    assert "PublishPort=127.0.0.1:11470:11470" in container
    assert re.search(r"docker\.io/stremio/server@sha256:[0-9a-f]{64}", file)
    assert '"-fps_mode"' in file and '"-bsf:v"' in file


def test_desktop_linux_flatpaks_cover_gui_apps_with_native_zen(dotfiles_group: Path) -> None:
    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    packages = desktop["bootstrap"]["packages"]
    assert packages["flatpak-user:org.musescore.MuseScore"] == {
        "version": "latest",
        "os": ["linux"],
    }
    assert "flatpak-user:app.zen_browser.zen" not in packages
    assert packages["flatpak-user:ai.opencode.opencode"] == {
        "version": "latest",
        "os": ["linux"],
    }
    assert "flatpak-user:com.mitchellh.ghostty" not in packages
    assert "flatpak-user:com.fastmail.Fastmail" in packages
    assert "flatpak-user:org.gimp.GIMP" in packages
    assert "flatpak-user:md.obsidian.Obsidian" in packages


def test_umbriel_autostart_leaves_1password_to_its_xdg_entry(dotfiles_group: Path) -> None:
    text = (
        profile_home(dotfiles_group, "desktop-linux") / ".config/umbriel/config.toml.tera"
    ).read_text(encoding="utf-8")
    assert 'autostart = ["noctalia"]' in text
    assert "1password --silent" not in text


def test_caffeine_keybinds_toggle_and_control_center_moves(
    dotfiles_group: Path,
) -> None:
    linux = profile_home(dotfiles_group, "desktop-linux")
    macos_home = profile_home(dotfiles_group, "desktop-macos")
    common = profile_home(dotfiles_group, "common")
    umbriel = load_toml(linux / ".config/umbriel/config.toml.tera")
    keybinds = umbriel["keybinds"]
    assert keybinds["Mod+Alt+C"] == {"action": "spawn caffeine-toggle", "repeat": False}
    assert keybinds["Mod+Alt+A"] == "spawn noctalia msg panel-toggle control-center"
    aero = macos_home / ".config/aerospace/aerospace.toml.tera"
    bind = "cmd-alt-c = 'exec-and-forget \"$HOME/.local/bin/caffeine-toggle\"'"
    assert bind in aero.read_text(encoding="utf-8").splitlines()
    toggle = common / ".local/bin/caffeine-toggle"
    assert toggle.stat().st_mode & stat.S_IXUSR
    assert not (macos_home / ".local/bin/caffeine-toggle").exists()
    script = toggle.read_text(encoding="utf-8")
    assert '"$noctalia" msg caffeine-toggle' in script
    assert "nohup /usr/bin/caffeinate -di" in script
    assert "assertion='^/usr/bin/caffeinate -di$'" in script
    assert "zjstatus::rerun::command_caffeine" in script
    assert "com.intelliscapesolutions.caffeine" not in script
    macos = load_toml(profile_config(dotfiles_group, "desktop-macos"))
    assert "brew-cask:caffeine" not in macos["bootstrap"]["packages"]
    status = common / ".local/bin/caffeine-status"
    assert status.stat().st_mode & stat.S_IXUSR
    status_script = status.read_text(encoding="utf-8")
    assert '"idle" "noctalia" "Caffeine" "block"' in status_script
    assert "󰅶" in status_script and "󰛊" in status_script
    layout = (common / ".config/zellij/layouts/minimal.kdl").read_text(encoding="utf-8")
    assert "{command_caffeine}" in layout
    assert (
        'command_caffeine_command "sh -c \'exec \\"$HOME/.local/bin/caffeine-status\\" --zjstatus\'"'
        in layout
    )
    assert 'command_caffeine_rendermode "dynamic"' in layout
    page = " ".join((linux / "KEYBINDS.md").read_text(encoding="utf-8").split())
    assert "| caffeine | `Mod+Alt+C` | `cmd-alt-c` |" in page
    assert "`Mod+Alt+C` toggles the built-in Noctalia caffeine idle inhibitor" in page
    assert "`cmd-alt-c` toggles macOS's built-in `caffeinate -di` assertion" in page
    assert "filled gold coffee cup while the machine is kept awake" in page
    assert "both toggles ask zjstatus to rerun the indicator command immediately" in page
    assert "`A` control center, `C` caffeine" in page


def test_laptop_user_tools_syncthing_and_opencode_flatpak_are_declared(
    dotfiles_group: Path, state_root: Path
) -> None:
    global_dir = state_root / "global"
    common = load_toml(global_dir / "config.toml")
    assert common["tools"]["jq"]
    assert common["tools"]["conda:imagemagick"]
    linux = load_toml(global_dir / "mise.linux.toml")
    assert linux["tools"]["aqua:zellij-org/zellij"]["platforms"] == [
        "linux-x64",
        "linux-arm64",
    ]
    assert linux["tools"]["conda:wl-clipboard-rs"]["version"] == "0.9.5"
    assert linux["tools"]["github:sst/opencode"]["platforms"] == [
        "linux-x64",
        "linux-arm64",
    ]
    # The design's old backend name is the replacement note; the working tool
    # backend must be github:sst/opencode because mise removed ubi.
    assert "ubi:sst/opencode" in (global_dir / "mise.linux.toml").read_text(encoding="utf-8")
    linux_lock = load_toml(global_dir / "mise.linux.lock")
    for tool in ("aqua:zellij-org/zellij", "conda:wl-clipboard-rs", "github:sst/opencode"):
        entry = linux_lock["tools"][tool][0]
        assert {"platforms.linux-x64", "platforms.linux-arm64"} <= set(entry), tool
    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    assert desktop["tools"]["aqua:syncthing/syncthing"] == {
        "version": "2.2.0",
        "os": ["linux"],
        "platforms": ["linux-x64", "linux-arm64"],
    }
    desktop_lock = load_toml(global_dir / "mise.desktop-linux.lock")
    assert {"platforms.linux-x64", "platforms.linux-arm64"} <= set(
        desktop_lock["tools"]["aqua:syncthing/syncthing"][0]
    )
    service = desktop["bootstrap"]["services"]["syncthing"]
    assert service["scope"] == "user"
    assert service["enabled"] is True
    assert service["requires_tools"] is True
    assert service["restart"] == "on-failure"
    assert service["command"].startswith("~/.local/share/mise/shims/syncthing serve")
    assert service["environment"]["STNOUPGRADE"] == "1"
    assert desktop["bootstrap"]["packages"]["flatpak-user:ai.opencode.opencode"]
    assert "flatpak-user:com.mitchellh.ghostty" not in desktop["bootstrap"]["packages"]
    mimeapps = (profile_home(dotfiles_group, "desktop-linux") / ".config/mimeapps.list").read_text(
        encoding="utf-8"
    )
    assert "x-scheme-handler/opencode=ai.opencode.opencode.desktop" in mimeapps
    umbriel = (
        profile_home(dotfiles_group, "desktop-linux") / ".config/umbriel/config.toml.tera"
    ).read_text(encoding="utf-8")
    assert 'match.app_id = "^ai[.]opencode[.]opencode$"' in umbriel
    layout = (
        profile_home(dotfiles_group, "desktop-linux") / ".local/bin/umbriel-layout"
    ).read_text(encoding="utf-8")
    assert "flatpak run ai.opencode.opencode" in layout
    assert "ai[.]opencode[.]desktop" not in layout


def test_opencode_cli_wrappers_prefer_the_mise_shim_and_keep_a_fallback(
    dotfiles_group: Path,
) -> None:
    personal_home = profile_home(dotfiles_group, "personal")
    for name in ("opencode", "opencode-assistant"):
        text = (personal_home / ".local/bin" / name).read_text(encoding="utf-8")
        assert "$HOME/.local/share/mise/shims/opencode" in text, name
        assert "$HOME/.opencode/bin/opencode" in text, name
        assert "install it with mise install" in text, name
        assert "curl installer" not in text, name


def test_desktop_linux_has_no_retired_opencode_appimage_files(dotfiles_group: Path) -> None:
    desktop_home = profile_home(dotfiles_group, "desktop-linux")
    for relative in (
        ".local/bin/opencode-desktop",
        ".local/bin/opencode-desktop-seed",
        ".local/share/applications/ai.opencode.desktop.desktop",
        ".local/share/icons/hicolor/32x32/apps/opencode.png",
    ):
        assert not (desktop_home / relative).exists(), relative
