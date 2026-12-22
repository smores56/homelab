"""Behavior of the user-domain helper modules and their file contracts."""

from __future__ import annotations

import hashlib
import os
import socket
import sqlite3
import stat
import tarfile
from pathlib import Path

import pytest
from conftest import write_executable

# --- prune-dotfile-state ----------------------------------------------------


def record(path: Path, source: str, target: str, links: list[tuple[str, str]]) -> None:
    lines = ["version = 1", f'source = "{source}"', f'target = "{target}"']
    for link_source, link_target in links:
        lines.extend(["", "[[links]]", f'source = "{link_source}"', f'target = "{link_target}"'])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def group_record(path: Path, group: str, home: Path, paths: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["version = 1", f'group = "{group}"']
    for link, target in paths:
        lines.extend(
            ["", "[[paths]]", f'target = "{target}"', f'root = "{home}"', f'link = "{link}"']
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def dotfiles_state_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    home = tmp_path / "home"
    state_home = tmp_path / "xdg-state"
    checkout = tmp_path / "checkout"
    group = checkout / "units/dotfiles"
    engine_state = group / "engine/state"
    for profile in ("common", "personal", "work", "desktop-linux", "desktop-macos"):
        (group / profile / "state/home").mkdir(parents=True)
    engine_state.mkdir(parents=True, exist_ok=True)
    records = state_home / "mise/dotfiles"
    records.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(state_home))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(engine_state))
    return {
        "home": home,
        "records": records,
        "checkout": checkout,
        "group": group,
        "engine": engine_state,
        "common": group / "common/state/home",
        "personal": group / "personal/state/home",
        "work": group / "work/state/home",
    }


def test_dotfiles_state_prunes_foreign_records_but_preserves_live_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    engine, common, personal = layout["engine"], layout["common"], layout["personal"]
    (common / ".config/gh").mkdir(parents=True)
    (personal / ".config/git").mkdir(parents=True)
    (engine / "global/conf.d").mkdir(parents=True)
    (engine / "global/conf.d/dotfiles.toml").write_text("# engine\n", encoding="utf-8")
    (home / ".config/gh").mkdir(parents=True)
    (home / ".config/gh/retired.yml").write_text("x\n", encoding="utf-8")

    # Live engine and both clean/literal-`..` profile sources are preserved.
    record(
        state / "engine.toml",
        str(engine / "global/conf.d/dotfiles.toml"),
        str(home / ".config/engine"),
        [],
    )
    record(
        state / "live.toml",
        str(common / ".config/gh"),
        str(home / ".config/gh"),
        [(str(common / ".config/gh/config.yml"), str(home / ".config/gh/config.yml"))],
    )
    record(
        state / "personal.toml",
        str(personal / ".config/git"),
        str(home / ".config/git"),
        [(str(personal / ".config/git/config"), str(home / ".config/git/config"))],
    )
    group_record(
        state / "groups/common.toml",
        "common",
        home,
        [
            (
                f"{engine}/../../common/state/home/.config/gh/config.yml",
                str(home / ".config/gh/config.yml"),
            )
        ],
    )
    # A legacy checkout and other stale roots are foreign.
    record(
        state / "ghq.toml",
        str(home / "ghq/github.com/smores56/dotfiles/common/.config/gh"),
        str(home / ".config/gh"),
        [
            (
                str(home / "ghq/github.com/smores56/dotfiles/common/.config/gh/config.yml"),
                str(home / ".config/gh/config.yml"),
            )
        ],
    )
    record(
        state / "dotfiles.toml",
        str(home / ".dotfiles/home/.config/gh"),
        str(home / ".config/gh"),
        [
            (
                str(home / ".dotfiles/home/.config/gh/config.yml"),
                str(home / ".config/gh/config.yml"),
            ),
            (
                str(home / ".dotfiles/home/.config/gh/retired.yml"),
                str(home / ".config/gh/retired.yml"),
            ),
        ],
    )
    record(
        state / "orphaned.toml",
        str(home / "dotfiles/common/.config/removed"),
        str(home / ".config/removed"),
        [(str(home / "dotfiles/common/.config/removed/x"), str(home / ".config/removed/x"))],
    )
    (state / "nosource.toml").write_text(
        f'version = 1\ntarget = "{home}/.config/git/machine.inc"\n', encoding="utf-8"
    )
    group_record(
        state / "groups/home.toml",
        "home",
        home,
        [
            (str(home / "old/home/.config/gh/config.yml"), str(home / ".config/gh/config.yml")),
            (str(home / "old/home/.config/gh/retired.yml"), str(home / ".config/gh/retired.yml")),
        ],
    )
    assert dotfiles_state.main([]) == 0
    assert "updated 4 state file(s)" in capsys.readouterr().err
    assert (state / "live.toml").is_file()
    assert (state / "personal.toml").is_file()
    assert (state / "engine.toml").is_file()
    assert (state / "groups/common.toml").is_file()
    assert (state / "nosource.toml").is_file()
    assert not (state / "ghq.toml").exists()
    assert not (state / "orphaned.toml").exists()
    assert "[[" in (state / "dotfiles.toml").read_text(encoding="utf-8")
    assert "retired.yml" in (state / "dotfiles.toml").read_text(encoding="utf-8")
    assert "config/gh/config.yml" not in (state / "dotfiles.toml").read_text(encoding="utf-8")
    assert (state / "groups/home.toml").is_file()
    assert "retired.yml" in (state / "groups/home.toml").read_text(encoding="utf-8")
    assert "config/gh/config.yml" not in (state / "groups/home.toml").read_text(encoding="utf-8")


def test_dotfiles_state_treats_old_root_and_parent_sources_as_foreign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    engine, common = layout["engine"], layout["common"]
    (common / ".config/gh").mkdir(parents=True)
    (home / ".config/gh").mkdir(parents=True)
    record(
        state / "live.toml",
        str(common / ".config/gh"),
        str(home / ".config/gh"),
        [(str(common / ".config/gh/config.yml"), str(home / ".config/gh/config.yml"))],
    )
    old_root = layout["checkout"] / "old/state/common/.config/gh"
    (layout["checkout"] / "old").mkdir(parents=True)
    # This source starts with the engine path string but resolves outside it.
    record(
        state / "literal.toml",
        f"{engine}/../../old/state/common/.config/gh",
        str(home / ".config/gh"),
        [(str(old_root / "config.yml"), str(home / ".config/gh/config.yml"))],
    )
    record(
        state / "old-root.toml",
        str(old_root),
        str(home / ".config/gh"),
        [(str(old_root / "config.yml"), str(home / ".config/gh/config.yml"))],
    )
    assert dotfiles_state.main([]) == 0
    assert not (state / "literal.toml").exists()
    assert not (state / "old-root.toml").exists()
    assert (state / "live.toml").is_file()


def test_dotfiles_state_preserves_records_through_symlinked_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    checkout = layout["checkout"]
    alt = tmp_path / "alt"
    alt.symlink_to(checkout)
    alt_engine = alt / "units/dotfiles/engine/state"
    alt_personal = alt / "units/dotfiles/personal/state/home"
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(alt_engine))
    (layout["personal"] / ".config/foo").mkdir(parents=True)
    (layout["personal"] / ".config/foo/config").write_text("x\n", encoding="utf-8")
    (home / ".config/foo").mkdir(parents=True)
    record(
        state / "alt.toml",
        str(alt_personal / ".config/foo"),
        str(home / ".config/foo"),
        [
            (
                str(alt_personal / ".config/foo/config"),
                str(home / ".config/foo/config"),
            )
        ],
    )
    record(
        state / "compact.toml",
        f"{layout['engine']}/../../personal/state/home/.config/foo",
        str(home / ".config/foo"),
        [],
    )
    assert dotfiles_state.main([]) == 0
    assert (state / "alt.toml").is_file()
    assert (state / "compact.toml").is_file()


def test_dotfiles_state_removes_unclaimed_dangling_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    personal = layout["personal"]
    (personal / ".config/gh").mkdir(parents=True)
    record(
        state / "live.toml",
        str(personal / ".config/gh"),
        str(home / ".config/gh"),
        [(str(personal / ".config/gh/config.yml"), str(home / ".config/gh/config.yml"))],
    )
    (home / ".config/systemd/user").mkdir(parents=True)
    dangling = home / ".config/systemd/user/zellij-web.service"
    dangling.symlink_to(home / "old/home/.config/systemd/user/zellij-web.service")
    owned_dangling = home / ".config/systemd/user/owned.service"
    owned_dangling.symlink_to(home / "missing-owned.service")
    record(
        state / "live-owned.toml",
        str(personal / ".config/systemd/user"),
        str(home / ".config/systemd/user"),
        [],
    )
    group_record(
        state / "groups/moved.toml",
        "moved",
        home,
        [
            (str(home / "old/home/.config/systemd/user/zellij-web.service"), str(dangling)),
            (str(home / "old/home/.config/systemd/user/owned.service"), str(owned_dangling)),
        ],
    )
    # Claimed dangling target must stay even though a foreign record also names it.
    with (state / "live-owned.toml").open("a", encoding="utf-8") as handle:
        handle.write(
            f'\n[[links]]\nsource = "{personal}/.config/systemd/user/owned.service"\n'
            f'target = "{owned_dangling}"\n'
        )
    assert dotfiles_state.main([]) == 0
    assert not dangling.is_symlink()
    assert not (state / "groups/moved.toml").exists()
    assert owned_dangling.is_symlink()
    assert (state / "live.toml").is_file()
    assert (state / "live-owned.toml").is_file()


def test_dotfiles_state_is_silent_without_foreign_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    common = layout["common"]
    (common / ".config").mkdir(parents=True)
    record(
        state / "live.toml",
        str(common),
        str(home),
        [(str(common / ".config/x"), str(home / "x"))],
    )
    assert dotfiles_state.main([]) == 0
    assert capsys.readouterr().err == ""


def test_dotfiles_state_fails_closed_on_unreadable_record_without_mutating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    common = layout["common"]
    (common / ".config/gh").mkdir(parents=True)
    (home / ".config/gh").mkdir(parents=True)
    record(
        state / "live.toml",
        str(common / ".config/gh"),
        str(home / ".config/gh"),
        [(str(common / ".config/gh/config.yml"), str(home / ".config/gh/config.yml"))],
    )
    (home / ".config/systemd/user").mkdir(parents=True)
    dangling = home / ".config/systemd/user/owned.service"
    dangling.symlink_to(home / "old/home/.config/systemd/user/owned.service")
    foreign = state / "foreign.toml"
    record(
        foreign,
        str(home / "old/home/.config/gh"),
        str(home / ".config/gh"),
        [
            (str(home / "old/home/.config/gh/config.yml"), str(home / ".config/gh/config.yml")),
            (str(home / "old/home/.config/systemd/user/owned.service"), str(dangling)),
        ],
    )
    original_read = Path.read_text

    def denied(
        self: Path,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> str:
        if self == foreign:
            raise PermissionError("permission denied")
        return original_read(self, encoding=encoding, errors=errors, newline=newline)

    monkeypatch.setattr(Path, "read_text", denied)
    assert dotfiles_state.main([]) == 1
    err = capsys.readouterr().err
    assert "cannot read" in err and "foreign.toml" in err
    assert foreign.is_file()
    assert dangling.is_symlink()
    assert (state / "live.toml").is_file()
    assert not (home / ".config/gh/config.yml").exists()


def test_dotfiles_state_fails_closed_on_unreadable_target_without_mutating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import dotfiles_state

    layout = dotfiles_state_layout(tmp_path, monkeypatch)
    home, state = layout["home"], layout["records"]
    common = layout["common"]
    (common / ".config/gh").mkdir(parents=True)
    (home / ".config/gh").mkdir(parents=True)
    record(
        state / "live.toml",
        str(common / ".config/gh"),
        str(home / ".config/gh"),
        [(str(common / ".config/gh/config.yml"), str(home / ".config/gh/config.yml"))],
    )
    foreign_target = home / ".config/old/target"
    foreign_target.parent.mkdir(parents=True)
    foreign = state / "foreign.toml"
    record(
        foreign,
        str(home / "old/home/.config/old"),
        str(home / ".config/old"),
        [(str(home / "old/home/.config/old/target"), str(foreign_target))],
    )
    original_lstat = os.lstat

    def denied(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        *,
        dir_fd: int | None = None,
    ) -> os.stat_result:
        if Path(os.fsdecode(path)) == foreign_target:
            raise PermissionError("permission denied")
        return original_lstat(path, dir_fd=dir_fd)

    monkeypatch.setattr(dotfiles_state.os, "lstat", denied)
    assert dotfiles_state.main([]) == 1
    err = capsys.readouterr().err
    assert "cannot inspect target" in err
    assert foreign.is_file()
    assert (state / "live.toml").is_file()
    assert not foreign_target.is_symlink()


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


# --- link-sdlc-skills -------------------------------------------------------


def test_link_sdlc_skills_merges_checkout_and_selected_groups(
    tmp_path: Path, state_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import skills

    home = tmp_path / "home"
    checkout = tmp_path / "ai-sdlc"
    (checkout / "skills/foo").mkdir(parents=True)
    (checkout / "skills/foo/SKILL.md").write_text("---\nname: foo\n---\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("SDLC_CHECKOUT", str(checkout))
    monkeypatch.setenv("MISE_ENV", "work")
    assert skills.main([]) == 0
    assert (home / ".agents/skills/foo").resolve() == (checkout / "skills/foo").resolve()
    assert (home / ".agents/skills/claude-bg").resolve() == (
        state_root.parent.parent / "work/state/home/.agents/skills/claude-bg"
    ).resolve()
    assert (home / ".claude/skills/foo").is_symlink()
    # A removed source is dropped on the next rebuild; a real directory stays.
    (home / ".agents/skills/real").mkdir()
    (checkout / "skills/foo/SKILL.md").unlink()
    (checkout / "skills/foo").rmdir()
    assert skills.main([]) == 0
    assert not (home / ".agents/skills/foo").exists()
    assert (home / ".agents/skills/real").is_dir()
    assert (home / ".agents/skills/claude-bg").is_symlink()


def test_link_sdlc_skills_replaces_profile_links_with_parent_segments(
    tmp_path: Path, state_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import skills

    home = tmp_path / "home"
    link = home / ".agents/skills/claude-bg"
    link.parent.mkdir(parents=True)
    group = state_root.parent.parent
    canonical = (group / "work/state/home/.agents/skills/claude-bg").resolve()
    assert canonical.is_dir()
    link.symlink_to(group / "engine/state/../../work/state/home/.agents/skills/claude-bg")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("SDLC_CHECKOUT", str(tmp_path / "missing"))
    monkeypatch.setenv("MISE_ENV", "work")
    assert skills.main([]) == 0
    assert link.is_symlink()
    assert os.readlink(link) == str(canonical)


def test_link_sdlc_skills_refuses_a_foreign_destination_link(
    tmp_path: Path,
    state_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from homelab.dotfiles import skills

    home = tmp_path / "home"
    home.mkdir()
    (home / ".agents").mkdir()
    (home / ".agents/skills").symlink_to(tmp_path / "elsewhere")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("SDLC_CHECKOUT", str(tmp_path / "missing"))
    monkeypatch.setenv("MISE_ENV", "personal")
    assert skills.main([]) == 1
    assert "remove it and re-run" in capsys.readouterr().err


# --- retire-old-units -------------------------------------------------------


def test_retire_old_units_records_and_removes_only_our_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import retire

    home = tmp_path / "home"
    state_home = tmp_path / "state"
    checkout = tmp_path / "checkout"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(state_home))
    units = home / ".config/systemd/user"
    units.mkdir(parents=True)
    (units / "git-fetch.timer").symlink_to(checkout / "common/.config/systemd/user/git-fetch.timer")
    (units / "wallpapers.timer").symlink_to(tmp_path / "other/wallpapers.timer")
    agents = home / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "dev.sammohr.git-fetch.plist").symlink_to(
        checkout / "common/Library/LaunchAgents/dev.sammohr.git-fetch.plist"
    )
    assert retire.main(["record", str(checkout)]) == 0
    assert "git-fetch.timer" in (state_home / "dotfiles/retire-units").read_text(encoding="utf-8")
    assert "wallpapers.timer" not in (state_home / "dotfiles/retire-units").read_text(
        encoding="utf-8"
    )
    fake = tmp_path / "bin"
    log = tmp_path / "commands.log"
    write_executable(fake / "systemctl", f'#!/bin/sh\necho "systemctl $*" >> "{log}"\n')
    write_executable(fake / "launchctl", f'#!/bin/sh\necho "launchctl $*" >> "{log}"\n')
    monkeypatch.setenv("PATH", f"{fake}:/usr/bin:/bin")
    assert retire.main(["apply", str(checkout)]) == 0
    assert not (units / "git-fetch.timer").is_symlink()
    assert (units / "wallpapers.timer").is_symlink()
    assert not (agents / "dev.sammohr.git-fetch.plist").is_symlink()
    commands = log.read_text(encoding="utf-8")
    assert "systemctl --user stop git-fetch.timer" in commands
    assert "launchctl bootout gui/" in commands
    assert not (state_home / "dotfiles/retire-units").exists()
    assert retire.main(["bad", "x"]) == 2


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


# --- check-yubikey-interfaces -----------------------------------------------


def test_check_yubikey_interfaces_detects_only_the_otp_keyboard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import yubikey

    root = tmp_path / "usb"
    device = root / "1-1"
    interface = device / "1-1:1.0"
    interface.mkdir(parents=True)
    (device / "idVendor").write_text("1050\n", encoding="utf-8")
    (interface / "bInterfaceClass").write_text("03\n", encoding="utf-8")
    (interface / "bInterfaceSubClass").write_text("00\n", encoding="utf-8")
    (interface / "bInterfaceProtocol").write_text("00\n", encoding="utf-8")
    monkeypatch.setenv("YUBIKEY_USB_ROOT", str(root))
    assert yubikey.main([]) == 0
    assert "no OTP interface" in capsys.readouterr().err
    (interface / "bInterfaceSubClass").write_text("01\n", encoding="utf-8")
    (interface / "bInterfaceProtocol").write_text("01\n", encoding="utf-8")
    assert yubikey.main([]) == 1
    assert "OTP keyboard interface" in capsys.readouterr().err
    monkeypatch.setenv("YUBIKEY_USB_ROOT", str(tmp_path / "missing"))
    assert yubikey.main([]) == 2


# --- opencode-projects ------------------------------------------------------


def make_opencode_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE project (id TEXT PRIMARY KEY, worktree TEXT, name TEXT, time_updated INTEGER);
        CREATE TABLE session_v2 (id TEXT PRIMARY KEY, project_id TEXT REFERENCES project(id) ON DELETE CASCADE);
        """
    )
    con.executemany(
        "INSERT INTO project (id, worktree, name, time_updated) VALUES (?, ?, ?, ?)",
        [
            ("home", "/home/agent", "old", 0),
            ("extra", "/tmp/other", "other", 0),
        ],
    )
    con.executemany(
        "INSERT INTO session_v2 (id, project_id) VALUES (?, ?)",
        [("s1", "home"), ("s2", "extra")],
    )
    con.commit()
    con.close()


def test_opencode_projects_renames_home_and_deletes_extras(
    tmp_path: Path,
) -> None:
    from homelab.dotfiles import opencode_projects

    db = tmp_path / "opencode.db"
    make_opencode_db(db)
    args = ["--db", str(db), "--home", "/home/agent", "--name", "agent"]
    assert opencode_projects.main([*args, "--dry-run"]) == 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT name FROM project WHERE id = 'home'").fetchone()[0] == "old"
    con.close()
    assert opencode_projects.main([*args, "--delete-extras"]) == 0
    con = sqlite3.connect(db)
    rows = con.execute("SELECT id, name FROM project").fetchall()
    sessions = con.execute("SELECT id FROM session_v2").fetchall()
    con.close()
    assert rows == [("home", "agent")]
    assert sessions == [("s1",)]


def test_opencode_projects_prefers_the_mise_shim_over_legacy_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import opencode_projects

    monkeypatch.setenv("HOME", str(tmp_path))
    legacy = tmp_path / ".opencode/bin/opencode"
    legacy.parent.mkdir(parents=True)
    write_executable(legacy, "#!/bin/sh\n")
    assert opencode_projects._opencode_bin() == legacy
    shim = tmp_path / ".local/share/mise/shims/opencode"
    shim.parent.mkdir(parents=True)
    write_executable(shim, "#!/bin/sh\n")
    assert opencode_projects._opencode_bin() == shim


def test_opencode_projects_refuses_missing_home(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import opencode_projects

    db = tmp_path / "opencode.db"
    make_opencode_db(db)
    assert opencode_projects.main(["--db", str(db), "--home", "/missing", "--name", "x"]) == 1
    assert "has no project" in capsys.readouterr().err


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


def test_link_sdlc_skills_uses_local_env_selection(
    tmp_path: Path, state_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import skills

    home = tmp_path / "home"
    mise = home / ".config" / "mise"
    mise.mkdir(parents=True)
    (mise / "miserc.local.toml").write_text('env = ["work"]\n', encoding="utf-8")
    checkout = tmp_path / "ai-sdlc"
    (checkout / "skills/foo").mkdir(parents=True)
    (checkout / "skills/foo/SKILL.md").write_text("---\nname: foo\n---\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state_root))
    monkeypatch.setenv("SDLC_CHECKOUT", str(checkout))
    monkeypatch.delenv("MISE_ENV", raising=False)
    monkeypatch.delenv("DOTFILES_ENVS", raising=False)
    assert skills.main([]) == 0
    assert (home / ".agents/skills/claude-bg").is_symlink()
    assert (home / ".claude/skills/foo").is_symlink()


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


# --- profile layout helpers -------------------------------------------------


def test_profile_helpers_resolve_canonical_group_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import common

    state = tmp_path / "units" / "dotfiles" / "engine" / "state"
    state.mkdir(parents=True)
    monkeypatch.setenv("HOMELAB_DOTFILES_STATE", str(state / ".." / ".." / "engine" / "state"))
    group = (tmp_path / "units" / "dotfiles").resolve()
    assert common.group_root() == group
    assert common.profile_root("work") == group / "work"
    assert common.profile_state("desktop-linux") == group / "desktop-linux" / "state"
    assert common.profile_home("personal") == group / "personal" / "state" / "home"
    assert common.profile_config("common") == group / "common" / "state" / "mise.common.toml"
    assert common.live_source_roots() == tuple(
        sorted({common.state_root(), *(common.profile_state(name) for name in common.PROFILES)})
    )
    for path in (
        common.profile_root("personal"),
        common.profile_state("personal"),
        common.profile_home("personal"),
        common.profile_config("personal"),
    ):
        assert ".." not in path.parts
    with pytest.raises(ValueError, match="unknown dotfiles profile"):
        common.profile_home("other")
