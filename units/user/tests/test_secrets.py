"""Behavior of the user secret decryptor."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import write_executable


def setup_secret_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, env_set: str = "personal"
) -> tuple[Path, Path, Path]:
    home = tmp_path / "home"
    config = home / ".config"
    state = home / ".local/state"
    cipher = tmp_path / "cipher/dotfiles.json"
    cipher.parent.mkdir(parents=True)
    cipher.write_text("{}\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_sops = bin_dir / "sops"
    log = tmp_path / "sops.log"
    write_executable(
        fake_sops,
        f'''#!/bin/sh
printf 'sops %s\\n' "$*" >> "{log}"
cat <<'EOF'
TINYFISH_API_KEY=search-key
GITHUB_PERSONAL_PAT=github-token
SMORTRESS_SSH_KEY="-----BEGIN KEY-----\\nline2\\n-----END KEY-----"
ZELLIJ_WEB_TOKEN=zellij-token
OPENCODE_SERVICE_PASSWORD=service-pass
OPENCODE_ASSISTANT_PASSWORD=assistant-pass
FASTMAIL_CALENDAR_APP_PASSWORD=caldav-pass
EOF
''',
    )
    for key, value in {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(config),
        "XDG_STATE_HOME": str(state),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "DOTFILES_SECRETS": str(cipher),
        "MISE_ENV": env_set,
        "PATH": f"{bin_dir}:/usr/bin:/bin",
    }.items():
        monkeypatch.setenv(key, value)
    (config / "sops").mkdir(parents=True)
    (config / "sops/keys.age").write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
    return home, config, log


def test_decrypt_writes_private_files_from_the_cipher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="desktop-linux,personal")
    assert secrets.main([]) == 0
    expected = {
        config / "opencode/.env": "TINYFISH_API_KEY=search-key\n",
        config / "opencode/remote-password": "service-pass\n",
        config / "opencode/assistant-password": "assistant-pass\n",
        config / "gh/token": "github-token\n",
        home / ".ssh/id_smortress": "-----BEGIN KEY-----\nline2\n-----END KEY-----\n",
        config / "zellij/web-token": "zellij-token\n",
        config / "noctalia/fastmail-caldav-password": "caldav-pass\n",
    }
    for path, content in expected.items():
        assert path.read_text(encoding="utf-8") == content
        assert path.stat().st_mode & 0o777 == 0o600
    assert log.read_text(encoding="utf-8").count("sops ") == 1
    state = (home / ".local/state/dotfiles/secrets.sha256").read_text(encoding="utf-8")
    assert len(state.split()) == 8


def test_unchanged_cipher_skips_sops_and_repairs_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    first_calls = log.read_text(encoding="utf-8").count("sops ")
    assert secrets.main([]) == 0
    assert log.read_text(encoding="utf-8").count("sops ") == first_calls
    (config / "opencode/.env").unlink()
    assert secrets.main([]) == 0
    assert log.read_text(encoding="utf-8").count("sops ") == first_calls + 1
    assert (config / "opencode/.env").is_file()


def test_missing_optional_keys_leave_existing_files_and_prune_removes_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    home, config, _ = setup_secret_env(tmp_path, monkeypatch)
    # Replace sops with a minimal fixture lacking every optional key.
    fake_sops = tmp_path / "bin/sops"
    fake_sops.write_text(
        """#!/bin/sh
cat <<'EOF'
TINYFISH_API_KEY=search-key
SMORTRESS_SSH_KEY=ssh-key
EOF
""",
        encoding="utf-8",
    )
    fake_sops.chmod(0o755)
    (config / "gh").mkdir(parents=True)
    (config / "gh/token").write_text("hand-token\n", encoding="utf-8")
    assert secrets.main([]) == 0
    assert (config / "gh/token").read_text(encoding="utf-8") == "hand-token\n"
    assert not (config / "opencode/remote-password").exists()
    assert not (config / "noctalia/fastmail-caldav-password").exists()
    assert secrets.main(["--prune"]) == 0
    assert not (config / "gh/token").exists()
    assert (home / ".ssh/id_smortress").read_text(encoding="utf-8") == "ssh-key\n"


def test_missing_required_key_fails_without_overwriting_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.user import secrets

    home, config, _ = setup_secret_env(tmp_path, monkeypatch)
    (config / "opencode").mkdir(parents=True)
    (config / "opencode/.env").write_text("keep\n", encoding="utf-8")
    (tmp_path / "bin/sops").write_text(
        "#!/bin/sh\nprintf 'TINYFISH_API_KEY=only-this\\n'\n", encoding="utf-8"
    )
    (tmp_path / "bin/sops").chmod(0o755)
    assert secrets.main([]) == 1
    assert (config / "opencode/.env").read_text(encoding="utf-8") == "keep\n"
    assert "needs TINYFISH_API_KEY and SMORTRESS_SSH_KEY" in capsys.readouterr().err


def test_work_machine_installs_none_and_removes_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="desktop-macos,work")
    for relative in (
        ".config/opencode/.env",
        ".config/opencode/remote-password",
        ".config/gh/token",
        ".ssh/id_smortress",
        ".config/zellij/web-token",
        ".config/sops/fido2-identity.txt",
        ".config/sops/keys.age",
        ".config/sops/age/keys.txt",
        ".ssh/id_smortress_sudo_1",
    ):
        path = home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("secret\n", encoding="utf-8")
    assert secrets.main([]) == 0
    for relative in (
        ".config/opencode/.env",
        ".config/opencode/remote-password",
        ".config/gh/token",
        ".ssh/id_smortress",
        ".config/zellij/web-token",
        ".config/sops/fido2-identity.txt",
        ".config/sops/keys.age",
        ".config/sops/age/keys.txt",
        ".ssh/id_smortress_sudo_1",
    ):
        assert not (home / relative).exists(), relative
    assert not log.exists()


def test_darwin_fails_closed_even_without_work_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="personal")
    monkeypatch.setattr(secrets, "uname_s", lambda: "Darwin")
    (config / "gh").mkdir(parents=True)
    (config / "gh/token").write_text("personal-token\n", encoding="utf-8")
    assert secrets.main([]) == 0
    assert not (config / "gh/token").exists()
    assert not log.exists()


def test_no_identity_leaves_secrets_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.user import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch)
    (config / "sops/keys.age").unlink()
    assert secrets.main([]) == 0
    assert not log.exists()
    err = capsys.readouterr().err
    assert "no " in err and "leaving the secrets alone" in err
    assert not (config / "opencode/.env").exists()


def test_unusable_identity_helper_leaves_secrets_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.user import secrets

    _, _, log = setup_secret_env(tmp_path, monkeypatch)
    helper = tmp_path / "home/.local/bin/sops-age-key"
    write_executable(helper, "#!/bin/sh\necho 'no token' >&2\nexit 1\n")
    assert secrets.main([]) == 0
    assert not log.exists()
    assert "no usable SOPS identity: no token" in capsys.readouterr().err


def test_unset_mise_env_asks_mise_for_the_environment_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.user import secrets

    _, config, _ = setup_secret_env(tmp_path, monkeypatch)
    monkeypatch.delenv("MISE_ENV", raising=False)
    write_executable(tmp_path / "bin/mise", "#!/bin/sh\nprintf personal\n")
    assert secrets.main([]) == 0
    assert (config / "gh/token").is_file()
