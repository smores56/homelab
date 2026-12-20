"""Shell bootstrap, install-mise, environment detection and bootstrap task."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import write_executable


def git(
    repo: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    base = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    base.update(
        {
            "HOME": str(repo),
            "GIT_AUTHOR_NAME": "fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        }
    )
    if env:
        base.update(env)
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=base,
        capture_output=True,
        text=True,
        check=False,
    )


def make_bootstrap_fixture(tmp_path: Path, state_root: Path) -> dict[str, Path]:
    home = tmp_path / "home"
    repos = tmp_path / "root"
    src = tmp_path / "src"
    remote = tmp_path / "remote.git"
    marker = tmp_path / "marker"
    mise_log = tmp_path / "mise.log"
    home.mkdir()
    repos.mkdir()
    installer = src / "units/user/state/scripts/install-mise.sh"
    installer.parent.mkdir(parents=True)
    installer.write_text('#!/bin/sh\ntouch "$BOOTSTRAP_MARKER"\n', encoding="utf-8")
    installer.chmod(0o755)
    git(src, "init", "-q", "-b", "main")
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "fixture")
    subprocess.run(
        ["git", "clone", "-q", "--bare", str(src), str(remote)],
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
        capture_output=True,
    )
    write_executable(
        home / ".local/bin/mise",
        f'#!/bin/sh\nprintf "%s\\n" "$*" >>"{mise_log}"\nexit 9\n',
    )
    script = state_root / "scripts/bootstrap.sh"
    assert script.is_file()
    return {
        "home": home,
        "repos": repos,
        "src": src,
        "remote": remote,
        "marker": marker,
        "mise_log": mise_log,
        "script": script,
        "repo": repos / "github.com/smores56/homelab",
    }


def bootstrap_env(home: Path, repos: Path, remote: Path, marker: Path) -> dict[str, str]:
    return {
        "HOME": str(home),
        "PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "BOOTSTRAP_ROOT": str(repos),
        "BOOTSTRAP_REMOTE": "https://github.com/smores56/homelab.git",
        "BOOTSTRAP_MARKER": str(marker),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.file://{remote}.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/smores56/homelab.git",
    }


def run_bootstrap(
    fixture: dict[str, Path], *, root: Path | None = None
) -> subprocess.CompletedProcess[str]:
    root = fixture["repos"] if root is None else root
    env = bootstrap_env(fixture["home"], root, fixture["remote"], fixture["marker"])
    return subprocess.run(
        ["/bin/sh", str(fixture["script"])],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_bootstrap_clones_plainly_and_runs_installer_without_mise(
    tmp_path: Path, state_root: Path
) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    result = run_bootstrap(fixture)
    assert result.returncode == 0, result.stderr
    repo = fixture["repo"]
    assert fixture["marker"].exists()
    assert not fixture["mise_log"].exists()
    assert git(repo, "rev-parse", "--is-bare-repository").stdout.strip() == "false"
    assert git(repo, "rev-parse", "--verify", "refs/remotes/origin/main").returncode == 0
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main"
    assert (
        git(repo, "config", "--get", "remote.origin.fetch").stdout.strip()
        == "+refs/heads/*:refs/remotes/origin/*"
    )
    assert (repo / "units/user/state/scripts/install-mise.sh").is_file()
    assert not (fixture["home"] / ".dotfiles").exists()


def test_bootstrap_redirects_old_dotfiles_path_to_state_tree(
    tmp_path: Path, state_root: Path
) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    result = run_bootstrap(fixture)
    assert result.returncode == 0, result.stderr
    old = fixture["repos"] / "github.com/smores56/dotfiles"
    assert old.is_symlink()
    assert old.resolve() == (fixture["repo"] / "units/user/state").resolve()
    assert old.joinpath("scripts/install-mise.sh").is_file()


def test_bootstrap_leaves_an_existing_old_checkout_alone(tmp_path: Path, state_root: Path) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    old = fixture["repos"] / "github.com/smores56/dotfiles"
    old.mkdir(parents=True)
    (old / "untracked").write_text("operator work\n", encoding="utf-8")
    result = run_bootstrap(fixture)
    assert result.returncode == 0, result.stderr
    assert "an old dotfiles checkout still exists" in result.stdout + result.stderr
    assert not old.is_symlink()
    assert (old / "untracked").read_text(encoding="utf-8") == "operator work\n"


def test_bootstrap_follows_a_rewritten_origin_and_keeps_local_edits_refused(
    tmp_path: Path, state_root: Path
) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    assert run_bootstrap(fixture).returncode == 0
    repo = fixture["repo"]
    installer = repo / "units/user/state/scripts/install-mise.sh"
    installer.write_text(installer.read_text(encoding="utf-8") + "# local edit\n", encoding="utf-8")
    before = installer.read_text(encoding="utf-8")
    result = run_bootstrap(fixture)
    assert result.returncode != 0
    assert "uncommitted changes" in result.stdout + result.stderr
    assert installer.read_text(encoding="utf-8") == before

    git(repo, "checkout", "--", ".")
    (fixture["src"] / "rewritten").write_text("rewritten\n", encoding="utf-8")
    git(fixture["src"], "add", "-A")
    git(fixture["src"], "commit", "-q", "--amend", "--no-edit")
    git(fixture["src"], "push", "-q", "-f", str(fixture["remote"]), "HEAD:refs/heads/main")
    fixture["marker"].unlink(missing_ok=True)
    result = run_bootstrap(fixture)
    assert result.returncode == 0, result.stderr
    assert fixture["marker"].exists()
    assert (
        git(repo, "rev-parse", "HEAD").stdout
        == git(repo, "rev-parse", "refs/remotes/origin/main").stdout
    )


def test_bootstrap_refuses_symlinked_and_unwritable_roots(tmp_path: Path, state_root: Path) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    pool = tmp_path / "pool"
    (pool / "git").mkdir(parents=True)
    fixture["repos"].rmdir()
    fixture["repos"].symlink_to(pool)
    result = run_bootstrap(fixture)
    assert result.returncode != 0
    assert "is a symlink" in result.stdout + result.stderr

    fixture["repos"].unlink()
    fixture["repos"].mkdir()
    fixture["repos"].chmod(0o555)
    try:
        result = run_bootstrap(fixture)
        assert result.returncode != 0
        assert "not writable" in result.stdout + result.stderr
    finally:
        fixture["repos"].chmod(0o755)


def test_bootstrap_macos_error_names_new_installer_path(tmp_path: Path, state_root: Path) -> None:
    fixture = make_bootstrap_fixture(tmp_path, state_root)
    fake = tmp_path / "fake"
    write_executable(fake / "uname", "#!/bin/sh\necho Darwin\n")
    env = bootstrap_env(fixture["home"], fixture["repos"], fixture["remote"], fixture["marker"])
    env["PATH"] = f"{fake}:{env['PATH']}"
    script = state_root / "scripts/bootstrap.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert "units/user/state/scripts/install-mise.sh" in result.stdout + result.stderr


# --- install-mise.sh --------------------------------------------------------


def copy_checkout(tmp_path: Path, user_unit: Path) -> Path:
    checkout = tmp_path / "checkout"
    shutil.copytree(user_unit, checkout / "units/user")
    for name in ("config.local.toml", "miserc.local.toml"):
        (checkout / "units/user/state/global" / name).unlink(missing_ok=True)
    return checkout


def make_install_mise_env(
    tmp_path: Path, checkout: Path, *, linked: bool = False, record_selection: bool = False
) -> tuple[Path, Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    fake = tmp_path / "fake-bin"
    log = tmp_path / "install-mise.log"
    (home / ".local/bin").mkdir(parents=True)
    fake.mkdir(parents=True)
    global_dir = checkout / "units/user/state/global"
    mise_script = f'''#!/bin/sh
printf 'PATH=%s\\n' "$PATH" >> "{log}"
printf 'ARGS=%s\\n' "$*" >> "{log}"
[ "${{1-}}" = --version ] && printf 'mise stub\\n'
case "$*" in
  *--config-dir*)
'''
    if record_selection:
        mise_script += f'''    if [ -e "{global_dir}/config.local.toml" ]; then
      printf 'SELECTION=yes\\n' >> "{log}"
    else
      printf 'SELECTION=no\\n' >> "{log}"
    fi
'''
    mise_script += "    ;;\nesac\nexit 0\n"
    write_executable(home / ".local/bin/mise", mise_script)
    write_executable(fake / "curl", "#!/bin/sh\nexit 0\n")
    if linked:
        (home / ".config").mkdir(parents=True)
        (home / ".config/mise").symlink_to(global_dir)
    env = {
        "HOME": str(home),
        "PATH": f"{fake}:/usr/bin:/bin",
        "DOTFILES_ENVS": "personal",
    }
    return home, fake, log, env


def test_install_mise_exports_bin_and_bootstraps_named_checkout(
    tmp_path: Path, user_unit: Path
) -> None:
    checkout = copy_checkout(tmp_path, user_unit)
    home, fake, log, env = make_install_mise_env(tmp_path, checkout)
    script = checkout / "units/user/state/scripts/install-mise.sh"
    env["DOTFILES_CHECKOUT"] = str(checkout / "units/user/state")
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    text = log.read_text(encoding="utf-8")
    assert f"PATH={home}/.local/bin:{fake}:/usr/bin:/bin" in text
    assert "ARGS=bootstrap --from https://github.com/smores56/homelab.git" in text
    assert (checkout / "units/user/state/global/config.local.toml").is_file()
    assert (checkout / "units/user/state/global/miserc.local.toml").is_file()
    # The real tree was only read as the source of the copy.
    real_global = user_unit / "state/global"
    assert not (real_global / "config.local.toml").exists()


def test_install_mise_names_default_checkout_and_config_dir(
    tmp_path: Path, user_unit: Path
) -> None:
    checkout = copy_checkout(tmp_path, user_unit)
    home, _, log, env = make_install_mise_env(tmp_path, checkout)
    script = checkout / "units/user/state/scripts/install-mise.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    want = home / "Repos/github.com/smores56/homelab"
    text = log.read_text(encoding="utf-8")
    assert f"--from-dir {want} --config-dir units/user/state/global" in text


def test_install_mise_resolves_a_linked_checkout_root(tmp_path: Path, user_unit: Path) -> None:
    checkout = copy_checkout(tmp_path, user_unit)
    home, _, log, env = make_install_mise_env(tmp_path, checkout)
    pool = tmp_path / "pool"
    target = pool / "github.com/smores56/homelab"
    target.mkdir(parents=True)
    (home / "Repos").symlink_to(pool)
    script = checkout / "units/user/state/scripts/install-mise.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    want = pool.resolve() / "github.com/smores56/homelab"
    assert f"--from-dir {want} --config-dir units/user/state/global" in log.read_text(
        encoding="utf-8"
    )


def test_install_mise_saves_groups_before_linking_and_repairs_unselected(
    tmp_path: Path, user_unit: Path
) -> None:
    checkout = copy_checkout(tmp_path, user_unit)
    home, _, log, env = make_install_mise_env(
        tmp_path, checkout, linked=True, record_selection=True
    )
    env["DOTFILES_CHECKOUT"] = str(checkout / "units/user/state")
    script = checkout / "units/user/state/scripts/install-mise.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    text = log.read_text(encoding="utf-8")
    assert "SELECTION=yes" in text
    assert text.count("--config-dir") == 1


def test_install_mise_rejects_a_foreign_dotfiles_checkout(tmp_path: Path, user_unit: Path) -> None:
    checkout = copy_checkout(tmp_path, user_unit)
    _, _, _, env = make_install_mise_env(tmp_path, checkout)
    env["DOTFILES_CHECKOUT"] = str(tmp_path / "elsewhere")
    script = checkout / "units/user/state/scripts/install-mise.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode != 0
    assert "DOTFILES_CHECKOUT must name the user tree" in result.stderr


# --- detect-envs.sh ---------------------------------------------------------


def run_detect(
    state_root: Path, args: list[str], *, config_dir: Path, envs: str = "personal"
) -> subprocess.CompletedProcess[str]:
    env = {
        "HOME": str(config_dir.parent),
        "PATH": "/usr/bin:/bin",
        "MISE_CONFIG_DIR": str(config_dir),
        "DOTFILES_ENVS": envs,
    }
    return subprocess.run(
        ["/bin/sh", str(state_root / "scripts/detect-envs.sh"), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_detect_envs_saves_selection_groups_and_checks_it(state_root: Path, tmp_path: Path) -> None:
    config = tmp_path / "config"
    first = run_detect(state_root, ["--save"], config_dir=config, envs="desktop-linux,personal")
    assert first.returncode == 3, first.stderr
    assert 'env = ["desktop-linux", "personal"]' in (config / "miserc.local.toml").read_text(
        encoding="utf-8"
    )
    groups = (config / "config.local.toml").read_text(encoding="utf-8")
    assert 'dotfile_groups = ["common", "desktop-linux", "personal"]' in groups
    second = run_detect(state_root, ["--save"], config_dir=config, envs="desktop-linux,personal")
    assert second.returncode == 0
    assert (
        run_detect(
            state_root, ["--check", "desktop-linux,personal"], config_dir=config, envs="personal"
        ).returncode
        == 0
    )
    stale = run_detect(state_root, ["--check", "personal"], config_dir=config, envs="personal")
    assert stale.returncode != 0
    assert "selects [" in stale.stderr


def test_detect_envs_rejects_unknown_renamed_and_platform_names(
    state_root: Path, tmp_path: Path
) -> None:
    config = tmp_path / "config"
    for envs, fragment in (
        ("desktop", "unknown environment desktop"),
        ("linux", "reserved platform environment name"),
    ):
        result = run_detect(state_root, ["--save"], config_dir=config, envs=envs)
        assert result.returncode != 0
        assert fragment in result.stderr


def test_detect_envs_check_reports_missing_groups_and_conflicting_env_table(
    state_root: Path, tmp_path: Path
) -> None:
    config = tmp_path / "config"
    config.mkdir()
    missing = run_detect(state_root, ["--check", "personal"], config_dir=config)
    assert missing.returncode != 0
    assert "has no dotfile_groups" in missing.stderr
    (config / "miserc.local.toml").write_text('[env]\nFOO = "bar"\n', encoding="utf-8")
    conflict = run_detect(state_root, ["--save"], config_dir=config, envs="personal")
    assert conflict.returncode != 0
    assert "[env] table" in conflict.stderr


# --- bootstrap-task Python module -------------------------------------------


def test_bootstrap_task_module_installs_fonts_from_local_release(
    tmp_path: Path,
    state_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import tarfile

    from homelab.user import bootstrap

    home = tmp_path / "home"
    home.mkdir()
    for key, value in {
        "HOME": str(home),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
    }.items():
        monkeypatch.setenv(key, value)

    # The installed-face fixture has exactly the six expected faces.
    archive = tmp_path / "font.tar.xz"
    source = tmp_path / "font-src"
    source.mkdir()
    for face in bootstrap.FONT_FACES:
        (source / face).write_bytes(b"face:" + face.encode())
    with tarfile.open(archive, "w:xz") as tar:
        for face in bootstrap.FONT_FACES:
            tar.add(source / face, arcname=face)
    digest = bootstrap.digest_file(archive)
    monkeypatch.setattr(bootstrap, "FONT_DIGEST", digest)
    monkeypatch.setattr(bootstrap, "FONT_URL", archive.as_uri())
    monkeypatch.setattr(
        bootstrap.shutil, "which", lambda name: "/usr/bin/curl" if name == "curl" else None
    )

    # curl is a fixture script that copies the release archive to -o.
    curl = tmp_path / "bin/curl"
    write_executable(
        curl,
        f'''#!/bin/sh
out=
while [ $# -gt 0 ]; do
  case "$1" in -o) out=$2; shift 2 ;; *) shift ;; esac
done
cp "{archive}" "$out"
''',
    )
    monkeypatch.setenv("PATH", f"{curl.parent}:{Path(sys.executable).parent}:/usr/bin:/bin")
    assert bootstrap.install_cascadia_nerd_font() == 0
    for face in bootstrap.FONT_FACES:
        assert (home / ".local/share/fonts" / face).read_bytes() == b"face:" + face.encode()
    assert (home / ".local/state/dotfiles/CaskaydiaCoveNerdFont.version").read_text(
        encoding="utf-8"
    ) == bootstrap.FONT_VERSION + "\n"
    # A second run refuses to fetch again.
    assert bootstrap.install_cascadia_nerd_font() == 0


def test_bootstrap_task_path_and_private_ssh_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import bootstrap

    home = tmp_path / "home"
    state = tmp_path / "state"
    (state / "personal/.ssh").mkdir(parents=True)
    for name in ("config", "smortress.conf"):
        path = state / "personal/.ssh" / name
        path.write_text("Host *\n", encoding="utf-8")
        path.chmod(0o644)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HOMELAB_USER_STATE", str(state))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    bootstrap._prepare_path()
    assert os.environ["PATH"].startswith(f"{home}/.local/bin:{home}/.local/share/mise/shims:")
    bootstrap.tighten_checkout_ssh()
    for name in ("config", "smortress.conf"):
        assert stat.S_IMODE((state / "personal/.ssh" / name).stat().st_mode) == 0o600
