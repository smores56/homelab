"""Behavior of the caffeine toggle/status shell helpers and zjstatus cup."""

from __future__ import annotations

import time
from pathlib import Path

from conftest import run_env, write_executable


def setup_env(tmp_path: Path, clean_env, system: str) -> tuple[Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    home.mkdir()
    fake = tmp_path / "bin"
    log = tmp_path / "calls.log"
    write_executable(fake / "uname", f"#!/bin/sh\necho {system}\n")
    env = clean_env(home, path=f"{fake}:/usr/bin:/bin")
    return fake, log, env


def test_caffeine_status_reads_noctalia_logind_inhibitor(
    tmp_path: Path, dotfiles_group: Path, clean_env
) -> None:
    fake, log, env = setup_env(tmp_path, clean_env, "Linux")
    status = dotfiles_group / "profiles/common/home/.local/bin/caffeine-status"
    write_executable(
        fake / "busctl",
        f'''#!/bin/sh
printf 'busctl %s\\n' "$*" >> "{log}"
if [ "${{FAKE_ACTIVE:-0}}" = 1 ]; then
    printf '%s\\n' 'a(ssssuu) 2 "sleep" "noctalia" "Lock before sleep" "delay" 1000 42 "idle" "noctalia" "Caffeine" "block" 1000 42'
else
    printf '%s\\n' 'a(ssssuu) 1 "sleep" "noctalia" "Lock before sleep" "delay" 1000 42'
fi
''',
    )
    inactive = run_env(["/bin/sh", str(status)], env=env)
    assert inactive.returncode == 0 and inactive.stdout == "off\n"
    inactive_cup = run_env(["/bin/sh", str(status), "--zjstatus"], env=env)
    assert inactive_cup.returncode == 0
    assert inactive_cup.stdout == "#[fg=#908caa,bg=#2a273f] 󰛊 "
    active_env = dict(env, FAKE_ACTIVE="1")
    active = run_env(["/bin/sh", str(status)], env=active_env)
    assert active.returncode == 0 and active.stdout == "on\n"
    active_cup = run_env(["/bin/sh", str(status), "--zjstatus"], env=active_env)
    assert active_cup.returncode == 0
    assert active_cup.stdout == "#[fg=#f6c177,bg=#2a273f,bold] 󰅶 "
    calls = log.read_text(encoding="utf-8")
    assert (
        calls.count(
            "busctl call org.freedesktop.login1 /org/freedesktop/login1 "
            "org.freedesktop.login1.Manager ListInhibitors"
        )
        == 4
    )


def test_caffeine_status_checks_caffeinate_process_on_macos(
    tmp_path: Path, dotfiles_group: Path, clean_env
) -> None:
    fake, log, env = setup_env(tmp_path, clean_env, "Darwin")
    status = dotfiles_group / "profiles/common/home/.local/bin/caffeine-status"
    write_executable(
        fake / "pgrep",
        f'''#!/bin/sh
printf 'pgrep %s\\n' "$*" >> "{log}"
[ "${{FAKE_ACTIVE:-0}}" = 1 ]
''',
    )
    inactive = run_env(["/bin/sh", str(status)], env=env)
    assert inactive.returncode == 0 and inactive.stdout == "off\n"
    inactive_cup = run_env(["/bin/sh", str(status), "--zjstatus"], env=env)
    assert inactive_cup.returncode == 0
    assert inactive_cup.stdout == "#[fg=#908caa,bg=#2a273f] 󰛊 "
    active_env = dict(env, FAKE_ACTIVE="1")
    active = run_env(["/bin/sh", str(status)], env=active_env)
    assert active.returncode == 0 and active.stdout == "on\n"
    active_cup = run_env(["/bin/sh", str(status), "--zjstatus"], env=active_env)
    assert active_cup.returncode == 0
    assert active_cup.stdout == "#[fg=#f6c177,bg=#2a273f,bold] 󰅶 "
    assert (
        log.read_text(encoding="utf-8").splitlines() == ["pgrep -f ^/usr/bin/caffeinate -di$"] * 4
    )


def test_caffeine_toggle_starts_and_stops_macos_caffeinate(
    tmp_path: Path, dotfiles_group: Path, clean_env
) -> None:
    fake, log, env = setup_env(tmp_path, clean_env, "Darwin")
    toggle = dotfiles_group / "profiles/common/home/.local/bin/caffeine-toggle"
    write_executable(
        fake / "pgrep",
        f'''#!/bin/sh
printf 'pgrep %s\\n' "$*" >> "{log}"
[ "${{FAKE_ACTIVE:-0}}" = 1 ]
''',
    )
    write_executable(fake / "pkill", f'#!/bin/sh\nprintf \'pkill %s\\n\' "$*" >> "{log}"\n')
    write_executable(fake / "nohup", f'#!/bin/sh\nprintf \'nohup %s\\n\' "$*" >> "{log}"\n')
    write_executable(fake / "zellij", f'#!/bin/sh\nprintf \'zellij %s\\n\' "$*" >> "{log}"\n')

    stopped = run_env(["/bin/sh", str(toggle)], env=dict(env, FAKE_ACTIVE="1"))
    assert stopped.returncode == 0
    assert log.read_text(encoding="utf-8") == (
        "pgrep -f ^/usr/bin/caffeinate -di$\n"
        "pkill -f ^/usr/bin/caffeinate -di$\n"
        "zellij --session main pipe -- zjstatus::rerun::command_caffeine\n"
    )

    log.write_text("", encoding="utf-8")
    started = run_env(["/bin/sh", str(toggle)], env=env)
    assert started.returncode == 0
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and "zellij" not in log.read_text(encoding="utf-8"):
        time.sleep(0.02)
    assert log.read_text(encoding="utf-8") == (
        "pgrep -f ^/usr/bin/caffeinate -di$\n"
        "nohup /usr/bin/caffeinate -di\n"
        "zellij --session main pipe -- zjstatus::rerun::command_caffeine\n"
    )


def test_caffeine_toggle_uses_noctalia_on_linux(
    tmp_path: Path, dotfiles_group: Path, clean_env
) -> None:
    fake, log, env = setup_env(tmp_path, clean_env, "Linux")
    toggle = dotfiles_group / "profiles/common/home/.local/bin/caffeine-toggle"
    write_executable(
        fake / "noctalia",
        f'#!/bin/sh\nprintf \'noctalia %s\\n\' "$*" >> "{log}"\n',
    )
    write_executable(
        fake / "zellij",
        f'#!/bin/sh\nprintf \'zellij %s\\n\' "$*" >> "{log}"\n',
    )

    result = run_env(["/bin/sh", str(toggle)], env=env)
    assert result.returncode == 0
    assert log.read_text(encoding="utf-8").splitlines() == [
        "noctalia msg caffeine-toggle",
        "zellij --session main pipe -- zjstatus::rerun::command_caffeine",
    ]


def test_caffeine_status_rejects_an_unknown_argument(
    tmp_path: Path, dotfiles_group: Path, clean_env
) -> None:
    _, _, env = setup_env(tmp_path, clean_env, "Linux")
    status = dotfiles_group / "profiles/common/home/.local/bin/caffeine-status"
    result = run_env(["/bin/sh", str(status), "bogus"], env=env)
    assert result.returncode == 2
    assert "usage: caffeine-status [--zjstatus]" in result.stderr
