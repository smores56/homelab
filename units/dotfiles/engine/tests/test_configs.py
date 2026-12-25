"""Structured invariants for the dotfiles engine and split host profiles."""

from __future__ import annotations

import json
import re
import stat
import tomllib
from pathlib import Path

PROFILE_UNITS = ("common", "personal", "work", "desktop-linux", "desktop-macos")
HOST_PROFILES = {
    "desktop-linux": "laptop",
    "desktop-macos": "work",
    "work": "work",
}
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


def profile_root(dotfiles_group: Path, name: str) -> Path:
    host = HOST_PROFILES.get(name)
    if host is not None:
        return dotfiles_group.parent / "hosts" / host / "state" / "dotfiles" / name
    return dotfiles_group / name


def profile_state(dotfiles_group: Path, name: str) -> Path:
    root = profile_root(dotfiles_group, name)
    return root if name in HOST_PROFILES else root / "state"


def profile_home(dotfiles_group: Path, name: str) -> Path:
    return profile_state(dotfiles_group, name) / "home"


def profile_config(dotfiles_group: Path, name: str) -> Path:
    return profile_state(dotfiles_group, name) / f"mise.{name}.toml"


def test_every_non_template_toml_parses_and_shell_entrypoints_parse(
    dotfiles_group: Path, state_root: Path
) -> None:
    roots = [dotfiles_group]
    for host in sorted(set(HOST_PROFILES.values())):
        roots.append(dotfiles_group.parent / "hosts" / host / "state" / "dotfiles")
    for root in roots:
        for path in sorted(root.rglob("*.toml")):
            text = path.read_text(encoding="utf-8")
            if "{{" in text or "{%" in text:
                continue
            tomllib.loads(text)
    for path in sorted((state_root / "scripts").glob("*.sh")):
        assert path.read_text(encoding="utf-8").startswith("#!"), path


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
        "http://10.89.75.2:18011/coding/mcp",
        "gh",
        "GitHub PAT",
        "git push",
        "search",
        "fetch_content",
        "deep-research",
    ):
        assert needle in instructions, needle


def test_host_profiles_live_with_their_hosts_and_shared_profiles_stay_user_units(
    dotfiles_group: Path, repo_root: Path
) -> None:
    for name in ("desktop-linux", "desktop-macos", "work"):
        assert not (dotfiles_group / name).exists(), f"retired shared profile {name}"

    for name in ("common", "personal"):
        manifest = load_toml(dotfiles_group / name / "unit.toml")
        assert manifest == {"kind": "profile", "scope": "user"}

    work_unit = dotfiles_group.parent / "hosts" / "work"
    assert load_toml(work_unit / "unit.toml") == {
        "kind": "host",
        "scope": "machine",
        "role": "work",
    }
    assert (work_unit / "README.md").is_file()
    assert not list((work_unit / "state/dotfiles").rglob("unit.toml"))
    for absent in ("pyproject.toml", "mise.toml", "image", "tests", "state/rootfs"):
        assert not (work_unit / absent).exists(), absent
    laptop_unit = dotfiles_group.parent / "hosts" / "laptop"
    assert load_toml(laptop_unit / "unit.toml") == {
        "kind": "host",
        "scope": "machine",
        "role": "laptop",
    }

    for name in PROFILE_UNITS:
        home = profile_home(dotfiles_group, name)
        config = profile_config(dotfiles_group, name)
        assert home.is_dir(), f"{name} has no home payload directory"
        assert config.is_file(), f"{name} has no mise.{name}.toml config"
        data = load_toml(config)
        assert not (set(data) & FORBIDDEN_PROFILE_SECTIONS), name
        assert set(data) <= INCLUDE_ALLOWED_SECTIONS, f"{name} has non-includable sections"
        assert not list(home.rglob("mise.*.toml")), f"{name} config is inside its payload"
        assert not list(home.rglob("*.lock")), f"{name} lock is inside its payload"
        assert config.parent != home and not config.is_relative_to(home), name

    project = load_toml(repo_root / "pyproject.toml")
    excludes = set(project["tool"]["uv"]["workspace"]["exclude"])
    assert "units/hosts/work" in excludes
    assert "units/dotfiles/common" in excludes
    assert "units/dotfiles/personal" in excludes
    for retired in (
        "units/dotfiles/work",
        "units/dotfiles/desktop-linux",
        "units/dotfiles/desktop-macos",
    ):
        assert retired not in excludes, retired

    work_home = profile_home(dotfiles_group, "work")
    assert (work_home / ".agents/skills/claude-bg/SKILL.md").is_file()
    assert (work_home / ".claude/hooks/require-grid-bg.sh").is_file()
    assert (work_home / ".claude/hooks/slack-write-allowlist.sh").is_file()
    assert (work_home / ".local/bin/claude-memory-consolidate").is_file()
    assert (work_home / ".claude/work.md").is_file()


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
        if name in HOST_PROFILES:
            include = (
                f"../../../../../../hosts/{HOST_PROFILES[name]}/state/dotfiles/{name}"
                f"/mise.{name}.toml"
            )
            root = f"../../../hosts/{HOST_PROFILES[name]}/state/dotfiles/{name}/home"
        else:
            include = f"../../../../../{name}/state/mise.{name}.toml"
            root = f"../../{name}/state/home"
        assert fragment["include"] == [include], name
        resolved = (fragment_path.parent / include).resolve()
        assert resolved == profile_config(dotfiles_group, name).resolve(), name
        assert set(fragment["dotfile_groups"]) == {name}, name
        assert fragment["dotfile_groups"][name]["root"] == root, name
        assert (state_root / root).resolve() == profile_home(dotfiles_group, name).resolve(), name
        if name == "work":
            assert fragment["dotfiles"]["~/.claude/settings.json"]["mode"] == "track-local"
            assert "dotfiles" not in load_toml(profile_config(dotfiles_group, name))
        elif name == "personal":
            assert fragment["dotfiles"]["~/.ssh"]["depends"] == ["personal"]
            assert fragment["dotfiles"]["~/.ssh"]["permissions"] == "0700"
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
    dotfiles_group: Path, state_root: Path, repo_root: Path
) -> None:
    base = load_toml(state_root / "global/conf.d/dotfiles.toml")
    fragments = {
        name: load_toml(state_root / "global/conf.d" / name / f"mise.{name}.toml")
        for name in ("personal", "work", "desktop-linux", "desktop-macos")
    }
    groups = {"common": base["dotfile_groups"]["common"]}
    for name, fragment in fragments.items():
        groups[name] = fragment["dotfile_groups"][name]
    assert set(groups) == set(PROFILE_UNITS)
    for name, group in groups.items():
        assert (state_root / group["root"]).resolve() == profile_home(
            dotfiles_group, name
        ).resolve(), name
    common = groups["common"]
    assert "__pycache__" in common["exclude"]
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
        "~/.local/opt/opencode-desktop/opencode-desktop-linux-x86_64.AppImage",
        "~/.local/opt/opencode-desktop/opencode-desktop-linux-arm64.AppImage",
    ):
        assert desktop[key]["mode"] == "absent", key
    # The upstream OpenCode desktop installer and its updates own these XDG files.
    assert "~/.local/share/applications/ai.opencode.desktop.desktop" not in desktop
    assert not any(key.endswith("/apps/opencode.png") for key in desktop)
    assert "~/.config/glance/glance.yml" not in desktop
    assert "~/.config/containers/systemd" not in desktop
    assert "~/.local/bin/wallpapers" not in desktop
    assert "~/.local/bin/umbriel-move" in desktop
    assert "~/.local/bin/umbriel-layout" in desktop
    work = groups["work"]
    assert ".agents/**" not in work.get("exclude", [])
    required_skills = {
        path.parent.name for path in (repo_root / "units/sdlc/state/skills").glob("*/SKILL.md")
    }
    assert required_skills
    for name in ("personal", "work"):
        skills = profile_home(dotfiles_group, name) / ".agents/skills"
        assert {path.parent.name for path in skills.glob("*/SKILL.md")} >= required_skills, name
        for skill in required_skills:
            assert (skills / skill / "SKILL.md").read_bytes() == (
                repo_root / "units/sdlc/state/skills" / skill / "SKILL.md"
            ).read_bytes(), (name, skill)
    for skill in required_skills:
        assert work["entries"][f"~/.claude/skills/{skill}/SKILL.md"]["source"] == (
            f".agents/skills/{skill}/SKILL.md"
        )
    env_sh = (dotfiles_group / "common/state/home/.config/shell/env.sh").read_text(encoding="utf-8")
    assert "HOMELAB_CHECKOUT" in env_sh
    assert "TINYFISH" not in env_sh
    assert ".config/opencode/.env" not in env_sh
    assert "Blitzy/ai-sdlc" not in (
        profile_home(dotfiles_group, "work") / ".config/shell/env.d/30-work.sh"
    ).read_text(encoding="utf-8")
    assert fragments["work"]["dotfiles"]["~/.claude/settings.json"]["mode"] == "track-local"
    assert base["dotfiles"]["~/.ssh/id_smortress"]["permissions"] == "0600"


def test_mise_environment_selection_tools_and_locks(dotfiles_group: Path, state_root: Path) -> None:
    global_dir = state_root / "global"
    config = load_toml(global_dir / "config.toml")
    assert config["min_version"] == "2026.12.13"
    assert config["settings"]["locked"] is True
    assert config["settings"]["task"]["logs"] is True
    assert config["tools"]["python"].startswith("3.")
    miserc = load_toml(global_dir / "miserc.toml")
    assert miserc["auto_env"] is True and miserc["env_conf_d"] is True
    personal = load_toml(profile_config(dotfiles_group, "personal"))
    work = load_toml(profile_config(dotfiles_group, "work"))
    macos = load_toml(profile_config(dotfiles_group, "desktop-macos"))
    assert personal["vars"]["repos_root"] == "~/Repos"
    assert personal["vars"]["repos_depth"] == "3"
    assert work["vars"]["repos_root"] == "~/Blitzy"
    assert work["vars"]["repos_depth"] == "1"
    assert "bootstrap" not in personal
    assert "services" not in work.get("bootstrap", {})
    assert "github:github/gh-stack" not in work["tools"]
    assert "npm:@cometix/ccline" in work["tools"]
    assert "mise-history" not in (work.get("bootstrap") or {}).get("services", {})
    agent = load_toml(global_dir / "mise.agent.toml")
    assert agent["min_version"] == config["min_version"]
    assert agent["tools"]["github:sst/opencode"]["version"] == "2.6.6"
    assert agent["tools"]["github:vercel-labs/agent-browser"]["version"] == "0.45.0"
    assert "bootstrap" not in agent
    assert not (profile_home(dotfiles_group, "common") / ".config/mise").exists()
    assert not (profile_home(dotfiles_group, "common") / ".config/fish/config.fish").exists()
    activation = config["bootstrap"]["mise_shell_activate"]
    assert activation["bash"] is True and activation["zsh"] is True and activation["fish"] == "auto"

    tools = config["tools"]
    assert tools["aqua:astral-sh/ty"] == "1.5.0"
    assert tools["aqua:astral-sh/ruff"] == "0.17.7"
    assert tools["aqua:Wilfred/difftastic"] == "0.72.0"
    assert tools["github:github/gh-stack"] == "0.3.0"
    for conda in (
        "conda:file",
        "conda:7zip",
        "conda:chafa",
        "conda:poppler",
        "conda:ffmpeg",
        "conda:imagemagick",
        "conda:resvg",
    ):
        assert conda in tools, conda
    for dropped in (
        "opentofu",
        "aqua:coreos/butane",
        "aqua:dandavison/delta",
        "github:Automattic/harper",
        "github:umputun/revdiff",
        "github:agynio/gh-pr-review",
        "pipx:basedpyright",
    ):
        assert dropped not in tools, dropped

    lock = load_toml(global_dir / "mise.lock")
    assert "aqua:astral-sh/ty" in lock["tools"]
    assert "aqua:Wilfred/difftastic" in lock["tools"]
    assert "github:github/gh-stack" in lock["tools"]
    for dropped in (
        "opentofu",
        "aqua:coreos/butane",
        "aqua:dandavison/delta",
        "github:Automattic/harper",
        "github:umputun/revdiff",
        "github:agynio/gh-pr-review",
        "pipx:basedpyright",
    ):
        assert dropped not in lock["tools"], dropped
    languages = load_toml(profile_home(dotfiles_group, "common") / ".config/mitos/languages.toml")
    servers = {entry["name"]: entry.get("language-servers") for entry in languages["language"]}
    assert servers["python"] == ["ruff", "ty"]

    desktop_linux = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    desktop_lock = load_toml(global_dir / "mise.desktop-linux.lock")
    for tool in ("aqua:rclone/rclone", "aqua:umlx5h/gtrash"):
        assert tool in desktop_linux["tools"], tool
        assert {"platforms.linux-x64", "platforms.linux-arm64"} <= set(
            desktop_lock["tools"][tool][0]
        ), tool
    assert macos["tools"]["aqua:rclone/rclone"] == {
        "version": "1.76.0",
        "os": ["macos"],
    }
    macos_lock = load_toml(global_dir / "mise.desktop-macos.lock")
    assert "platforms.macos-arm64" in macos_lock["tools"]["aqua:rclone/rclone"][0]
    work_lock = load_toml(global_dir / "mise.work.lock")
    assert set(work_lock["tools"]) == {"npm:@cometix/ccline"}
    assert "github:github/gh-stack" in lock["tools"]
    macos_platform_lock = load_toml(global_dir / "mise.macos.lock")
    assert set(macos_platform_lock["tools"]) == {"aqua:zellij-org/zellij"}
    linux_platform_lock = load_toml(global_dir / "mise.linux.lock")
    assert {
        "aqua:zellij-org/zellij",
        "conda:wl-clipboard-rs",
        "github:sst/opencode",
    } <= set(linux_platform_lock["tools"])

    build = load_toml(state_root / "mise.build.toml")
    assert set(build["tools"]) == {"core:zig", "conda:ncurses", "core:go"}
    assert set(build["tasks"]) == {"cbonsai-build", "yubikey-touch-detector-build"}
    build_lock = load_toml(state_root / "mise.build.lock")
    assert set(build_lock["tools"]) == {"zig", "conda:ncurses", "go"}
    assert "bun" not in build_lock["tools"]
    platforms = {"platforms.linux-x64", "platforms.linux-arm64", "platforms.macos-arm64"}
    for tool in ("zig", "conda:ncurses", "go"):
        assert platforms <= set(build_lock["tools"][tool][0]), tool

    assert not (state_root / "scripts/install-homebrew.sh").exists()
    for path in (
        profile_config(dotfiles_group, "desktop-macos"),
        profile_config(dotfiles_group, "work"),
        profile_config(dotfiles_group, "desktop-linux"),
        state_root / "global/config.toml",
    ):
        text = path.read_text(encoding="utf-8")
        assert "brew-cask" not in text, path
    for root in (
        dotfiles_group / "common",
        dotfiles_group / "personal",
        profile_state(dotfiles_group, "desktop-macos"),
        profile_state(dotfiles_group, "work"),
    ):
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix not in {".png", ".lock"}:
                text = path.read_text(encoding="utf-8", errors="ignore")
                assert "brew-cask" not in text, path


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


def test_auto_update_and_wallpaper_timers_and_dropins(
    dotfiles_group: Path, state_root: Path
) -> None:
    global_dir = state_root / "global"
    config = load_toml(global_dir / "config.toml")
    unit = config["bootstrap"]["linux"]["systemd"]["units"]
    fetch = unit["git-fetch"]
    timer = unit["git-fetch-timer"]
    assert fetch["exec_start"] == "~/.local/bin/git-fetch-all"
    assert fetch["type"] == "oneshot"
    assert fetch["timeout_start_sec"] == "15min"
    assert fetch["restart"] == "on-failure"
    assert timer["on_calendar"] == "*-*-* *:00/15:00"
    assert timer["persistent"] is True
    assert timer["unit"] == "git-fetch"
    limits = config["bootstrap"]["files"][
        "~/.config/systemd/user/dev.mise.git-fetch.service.d/limits.conf"
    ]["content"]
    assert "StartLimitIntervalSec=900" in limits and "StartLimitBurst=3" in limits
    launchd_fetch = config["bootstrap"]["macos"]["launchd"]["agents"]["git-fetch"]
    assert launchd_fetch["start_interval"] == 900
    assert 'exec "$HOME/.local/bin/git-fetch-all"' in launchd_fetch["args"][1]

    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    units = desktop["bootstrap"]["linux"]["systemd"]["units"]
    wallpapers = units["wallpapers"]
    wallpapers_timer = units["wallpapers-timer"]
    assert wallpapers["type"] == "oneshot"
    assert wallpapers["exec_start"] == "%h/.local/bin/wallpapers sync"
    assert wallpapers["start"] is False
    assert wallpapers_timer["on_calendar"] == "*-*-* 04:20:00"
    assert wallpapers_timer["persistent"] is True
    assert wallpapers_timer["unit"] == "wallpapers"
    assert "flatpak-update" in units and "flatpak-update-timer" in units
    assert units["flatpak-update-timer"]["persistent"] is True
    assert "ssh-agent" in units
    assert "yubikey-touch-detector" in units and units["yubikey-touch-detector"]["start"] is False
    assert "yubikey-fingerprint" not in units
    personal = load_toml(profile_config(dotfiles_group, "personal"))
    assert "bootstrap" not in personal

    macos = load_toml(profile_config(dotfiles_group, "desktop-macos"))
    wallpapers_agent = macos["bootstrap"]["macos"]["launchd"]["agents"]["wallpapers"]
    assert wallpapers_agent["start_calendar_interval"] == [{"hour": 4, "minute": 20}]
    assert 'exec "$HOME/.local/bin/wallpapers" sync' in wallpapers_agent["args"][1]
    work = load_toml(profile_config(dotfiles_group, "work"))
    assert "claude-memory-consolidate" in work["bootstrap"]["macos"]["launchd"]["agents"]
    assert not list((dotfiles_group / "common/state/home").rglob("*.service"))
    assert not list(profile_state(dotfiles_group, "desktop-macos").rglob("*.service"))


def test_work_mac_path_fallbacks_gh_stack_and_baseten(
    dotfiles_group: Path,
) -> None:
    work_home = profile_home(dotfiles_group, "work")
    macos_home = profile_home(dotfiles_group, "desktop-macos")
    grid = (work_home / ".local/bin/claude-grid").read_text(encoding="utf-8")
    assert "/opt/homebrew/bin/baseten" in grid
    assert 'PATH="$PATH:/opt/homebrew/bin"' in grid
    settings = json.loads(
        (work_home / ".config/claude-grid/settings.json").read_text(encoding="utf-8")
    )
    helper = settings["apiKeyHelper"]
    assert "baseten grid token --harness claude-code" in helper
    assert "/opt/homebrew/bin/baseten" in helper
    assert "command -v baseten" in helper
    macos_env = (macos_home / ".config/shell/env.d/25-macos.sh").read_text(encoding="utf-8")
    assert "/opt/homebrew/bin" in macos_env
    assert "HOMEBREW_CASK_OPTS" not in macos_env
    work_fish = (work_home / ".config/fish/conf.d/90-work.fish").read_text(encoding="utf-8")
    assert "/opt/homebrew/share/google-cloud-sdk/bin" in work_fish
    gh_stack = work_home / ".local/share/gh/extensions/gh-stack/gh-stack"
    assert gh_stack.is_file()
    global_config = load_toml(dotfiles_group / "engine/state/global/config.toml")
    assert "github:github/gh-stack" in global_config["tools"]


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
    laptop_home = profile_home(dotfiles_group, "desktop-linux")
    assert not (profile_home(dotfiles_group, "work") / ".config/obsidian").exists()
    assert not (laptop_home / ".config/glance").exists()
    assert not (laptop_home / ".config/containers/systemd/Containerfile").exists()
    assert not (laptop_home / ".config/containers/systemd/stremio-server.build").exists()
    assert not (laptop_home / ".config/containers/systemd/glance.container").exists()


def test_stremio_and_glance_are_dropped(dotfiles_group: Path) -> None:
    systemd = profile_home(dotfiles_group, "desktop-linux") / ".config/containers/systemd"
    assert not (systemd / "Containerfile").exists()
    assert not (systemd / "stremio-server.build").exists()
    assert not (systemd / "stremio-server.container").exists()
    assert not (systemd / "stremio-state.volume").exists()
    assert not (
        profile_home(dotfiles_group, "desktop-linux") / ".config/glance/glance.yml"
    ).exists()


def test_desktop_linux_flatpaks_cover_gui_apps_with_native_zen(
    dotfiles_group: Path,
) -> None:
    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    packages = desktop["bootstrap"]["packages"]
    assert packages["flatpak-user:org.musescore.MuseScore"] == {
        "version": "latest",
        "os": ["linux"],
    }
    assert "flatpak-user:app.zen_browser.zen" not in packages
    assert "flatpak-user:ai.opencode.opencode" not in packages
    assert "flatpak-user:com.mitchellh.ghostty" not in packages
    assert "flatpak-user:com.fastmail.Fastmail" in packages
    assert "flatpak-user:org.gimp.GIMP" in packages
    assert "flatpak-user:md.obsidian.Obsidian" in packages
    for native in (
        profile_home(dotfiles_group, "desktop-linux") / ".config/gtk-3.0/gtk.css.tera",
        profile_home(dotfiles_group, "desktop-linux") / ".config/gtk-4.0/gtk.css.tera",
        profile_home(dotfiles_group, "desktop-linux") / ".config/xdg-desktop-portal/portals.conf",
    ):
        assert native.is_file(), native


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
    assert "brew-cask:caffeine" not in macos.get("bootstrap", {}).get("packages", {})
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


def test_desktop_linux_seeds_the_official_opencode_desktop_install(
    dotfiles_group: Path,
) -> None:
    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    hook = desktop["bootstrap"]["hooks"]["post-packages"]
    assert "scripts/install-opencode-desktop.sh" in hook["run"]
    assert "scripts/install-desktop-theme.sh" in hook["run"]
    assert "flatpak-user:ai.opencode.opencode" not in desktop["bootstrap"]["packages"]
    assert "flatpak-user:com.mitchellh.ghostty" not in desktop["bootstrap"]["packages"]
    mimeapps = (profile_home(dotfiles_group, "desktop-linux") / ".config/mimeapps.list").read_text(
        encoding="utf-8"
    )
    assert "x-scheme-handler/opencode=ai.opencode.desktop.desktop" in mimeapps
    assert "ai.opencode.opencode" not in mimeapps
    umbriel = (
        profile_home(dotfiles_group, "desktop-linux") / ".config/umbriel/config.toml.tera"
    ).read_text(encoding="utf-8")
    assert 'match.app_id = "^ai[.]opencode[.]desktop$"' in umbriel
    assert "ai[.]opencode[.]opencode" not in umbriel
    layout = (
        profile_home(dotfiles_group, "desktop-linux") / ".local/bin/umbriel-layout"
    ).read_text(encoding="utf-8")
    assert "gtk-launch ai.opencode.desktop.desktop" in layout
    assert layout.count("ai[.]opencode[.]desktop") == 2
    assert "ai[.]opencode[.]opencode" not in layout
    assert "flatpak run" not in layout


def test_laptop_user_tools_and_syncthing_are_declared(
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
    assert "ubi:sst/opencode" in (global_dir / "mise.linux.toml").read_text(encoding="utf-8")
    linux_lock = load_toml(global_dir / "mise.linux.lock")
    for tool in ("aqua:zellij-org/zellij", "conda:wl-clipboard-rs", "github:sst/opencode"):
        entry = linux_lock["tools"][tool][0]
        assert {"platforms.linux-x64", "platforms.linux-arm64"} <= set(entry), tool
    desktop = load_toml(profile_config(dotfiles_group, "desktop-linux"))
    assert "aqua:syncthing/syncthing" not in desktop["tools"]
    desktop_lock = load_toml(global_dir / "mise.desktop-linux.lock")
    assert "aqua:syncthing/syncthing" not in desktop_lock["tools"]
    assert "syncthing" not in desktop["bootstrap"].get("services", {})
    systemd = profile_home(dotfiles_group, "desktop-linux") / ".config/containers/systemd"
    assert not systemd.exists()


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
        ".local/opt/opencode-desktop/opencode-desktop-linux-x86_64.AppImage",
        ".local/opt/opencode-desktop/opencode-desktop-linux-arm64.AppImage",
    ):
        assert not (desktop_home / relative).exists(), relative
    # The upstream OpenCode installer owns these XDG files; dotfiles must
    # neither ship nor retire them.
    assert not (desktop_home / ".local/share/applications/ai.opencode.desktop.desktop").exists()
    assert not list((desktop_home / ".local/share/icons").glob("hicolor/*/apps/opencode.png"))
