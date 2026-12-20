"""Behavior of the shell `theme` picker/state helper."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TypedDict

from conftest import write_executable


class ThemeFixture(TypedDict):
    home: Path
    state_root: Path
    script: Path
    state: Path
    log: Path
    env: dict[str, str]
    fake: Path


def make_theme_fixture(tmp_path: Path, dotfiles_group: Path) -> ThemeFixture:
    home = tmp_path / "home"
    schemes = home / ".local/share/tinted-theming/schemes/base16"
    schemes.mkdir(parents=True)
    ms = tmp_path / "mitos/ms"
    themes = ms.parent / "runtime/themes"
    themes.mkdir(parents=True)
    (themes / "tokyonight.toml").write_text("name = 'tokyo'\n", encoding="utf-8")
    (themes / "rose_pine_moon.toml").write_text("name = 'rose'\n", encoding="utf-8")
    (themes / "ghost.toml").write_text("name = 'ghost'\n", encoding="utf-8")
    (schemes / "tokyo-night-dark.yaml").write_text(
        'system: "base16"\nname: "Tokyo Night Dark"\nslug: tokyo-night-dark\n'
        "palette:\n"
        '  base00: "#1a1b26"\n  base08: "#f7768e"\n  base0B: "#9ece6a"\n'
        '  base0F: "#c0caf5"\n',
        encoding="utf-8",
    )
    (schemes / "rose-pine-moon.yaml").write_text(
        'system: "base16"\npalette:\n'
        '  base00: "#232136"\n  base08: "#eb6f92"\n  base0B: "#3e8fb0"\n'
        '  base0F: "#e0def4"\n',
        encoding="utf-8",
    )
    (schemes / "missing.yaml").write_text(
        'palette:\n  base00: "#000000"\n  base08: "#111111"\n  base0B: "#222222"\n  base0F: "#333333"\n',
        encoding="utf-8",
    )
    log = tmp_path / "mise.log"
    fake = tmp_path / "bin"
    write_executable(
        fake / "mise",
        f'''#!/bin/sh
if [ "$1" = which ]; then
  printf '%s\\n' "{ms}"
  exit 0
fi
printf 'mise %s\\n' "$*" >> "{log}"
exit "${{FAKE_MISE_EXIT:-0}}"
''',
    )
    write_executable(fake / "pkill", "#!/bin/sh\nexit 1\n")
    env = {
        "HOME": str(home),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "PATH": f"{fake}:/usr/bin:/bin",
    }
    return {
        "home": home,
        "state_root": dotfiles_group / "engine/state",
        "script": dotfiles_group / "common/state/home/.local/bin/theme",
        "state": home / ".local/state/theme/scheme.yaml",
        "log": log,
        "env": env,
        "fake": fake,
    }


def run_theme(
    fixture: ThemeFixture, *args: str, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = dict(fixture["env"])
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["/bin/sh", str(fixture["script"]), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_theme_lists_only_schemes_with_editor_themes_and_current_default(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    fixture = make_theme_fixture(tmp_path, dotfiles_group)
    listed = run_theme(fixture, "list")
    assert listed.returncode == 0, listed.stderr
    assert listed.stdout.splitlines() == ["rose-pine-moon", "tokyo-night-dark"]
    current = run_theme(fixture, "current")
    assert current.returncode == 0 and current.stdout.strip() == "rose-pine-moon"


def test_theme_set_flattens_palette_derives_tints_and_renders_files(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    fixture = make_theme_fixture(tmp_path, dotfiles_group)
    result = run_theme(fixture, "set", "tokyo-night-dark")
    assert result.returncode == 0, result.stderr
    state_text = Path(fixture["state"]).read_text(encoding="utf-8")
    assert 'editor: tokyonight\nslug: "tokyo-night-dark"' in state_text
    assert 'base00: "#1a1b26"' in state_text
    assert "diff_add:" in state_text and "diff_del_emph:" in state_text
    calls = Path(fixture["log"]).read_text(encoding="utf-8")
    assert "mise dot apply -y" in calls
    for target in (
        ".config/ghostty/theme",
        ".config/git/delta.inc",
        ".config/zellij/config.kdl",
        ".config/mitos/themes/active.toml",
        ".claude/themes/active.json",
    ):
        assert target in calls
    assert "ccline" not in calls
    assert "DOTFILES_THEME_SWAP=1" not in calls  # env assignment is exported inline, not argv
    assert run_theme(fixture, "current").stdout.strip() == "tokyo-night-dark"


def test_theme_set_includes_ccline_only_when_deployed(tmp_path: Path, dotfiles_group: Path) -> None:
    fixture = make_theme_fixture(tmp_path, dotfiles_group)
    ccline = Path(fixture["home"]) / ".claude/ccline/config.toml"
    ccline.parent.mkdir(parents=True)
    ccline.write_text("[colors]\n", encoding="utf-8")
    assert run_theme(fixture, "set", "rose-pine-moon").returncode == 0
    assert ".claude/ccline/palettes/active.toml" in Path(fixture["log"]).read_text(encoding="utf-8")


def test_theme_refuses_unknown_or_unavailable_schemes_and_rolls_back_failed_render(
    tmp_path: Path, dotfiles_group: Path
) -> None:
    fixture = make_theme_fixture(tmp_path, dotfiles_group)
    assert run_theme(fixture, "set", "rose-pine-moon").returncode == 0
    unknown = run_theme(fixture, "set", "ghost")
    assert unknown.returncode != 0 and "unknown scheme" in unknown.stderr
    unavailable = run_theme(fixture, "set", "missing")
    assert unavailable.returncode != 0 and "Mitos has no theme" in unavailable.stderr
    before = Path(fixture["state"]).read_text(encoding="utf-8")
    failed = run_theme(fixture, "set", "tokyo-night-dark", extra_env={"FAKE_MISE_EXIT": "1"})
    assert failed.returncode != 0
    assert "kept the previous scheme" in failed.stderr
    assert Path(fixture["state"]).read_text(encoding="utf-8") == before


def test_theme_ensure_sets_default_only_once(tmp_path: Path, dotfiles_group: Path) -> None:
    fixture = make_theme_fixture(tmp_path, dotfiles_group)
    assert run_theme(fixture, "ensure").returncode == 0
    assert Path(fixture["state"]).is_file()
    calls = Path(fixture["log"]).read_text(encoding="utf-8")
    assert run_theme(fixture, "ensure").returncode == 0
    assert Path(fixture["log"]).read_text(encoding="utf-8") == calls
