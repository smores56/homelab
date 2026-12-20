"""Behavior of the moved dotfiles secret extractor against the central vault."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from conftest import write_executable

DEFAULT_DOCUMENT: dict[str, Any] = {
    "components": {"agent": {"agent-assistant-password": "assistant-pass"}},
    "dotfiles": {
        "engine": {
            "fastmail": {"calendar_app_password": "caldav-pass"},
            "github": {"personal_pat": "github-token"},
            "opencode": {"remote_password": "service-pass"},
            "ssh": {"smortress_private_key": "-----BEGIN KEY-----\nline2\n-----END KEY-----"},
            "tinyfish": {"api_key": "search-key"},
            "zellij": {"web_token": "zellij-token"},
        }
    },
}


def _default_document() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_DOCUMENT)


def _vault_path(tmp_path: Path) -> Path:
    return tmp_path / "repo" / "units/materia/state/secrets/vault.yml"


def _write_document(tmp_path: Path, document: dict[str, Any]) -> None:
    vault = _vault_path(tmp_path)
    vault.parent.mkdir(parents=True, exist_ok=True)
    vault.write_text(json.dumps(document), encoding="utf-8")


def _sops_calls(log: Path) -> list[str]:
    if not log.is_file():
        return []
    return log.read_text(encoding="utf-8").splitlines()


def setup_secret_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    env_set: str = "personal",
    document: dict[str, Any] | None = None,
) -> tuple[Path, Path, Path]:
    from homelab.dotfiles import secrets

    repo = tmp_path / "repo"
    monkeypatch.setattr(secrets, "UNIT_ROOT", repo / "units" / "dotfiles" / "engine")
    _write_document(tmp_path, _default_document() if document is None else document)
    home = tmp_path / "home"
    config = home / ".config"
    state = home / ".local/state"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_sops = bin_dir / "sops"
    log = tmp_path / "sops.log"
    write_executable(
        fake_sops,
        f'''#!/bin/sh
printf 'sops %s\\n' "$*" >> "{log}"
last=
for arg in "$@"; do last=$arg; done
cat "$last"
''',
    )
    for key in ("DOTFILES_ENVS", "MISE_CONFIG_DIR"):
        monkeypatch.delenv(key, raising=False)
    for key, value in {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(config),
        "XDG_STATE_HOME": str(state),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "MISE_ENV": env_set,
        "PATH": f"{bin_dir}:/usr/bin:/bin",
    }.items():
        monkeypatch.setenv(key, value)
    (config / "sops").mkdir(parents=True)
    (config / "sops/keys.age").write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
    return home, config, log


def test_vault_path_is_the_locked_central_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    monkeypatch.setattr(secrets, "UNIT_ROOT", tmp_path / "repo" / "units" / "dotfiles" / "engine")
    assert secrets._vault_path() == tmp_path / "repo/units/materia/state/secrets/vault.yml"


def test_decrypt_writes_private_files_from_the_central_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="desktop-linux,personal")
    assert secrets.main([]) == 0
    output = capsys.readouterr()
    for value in (
        "assistant-pass",
        "caldav-pass",
        "github-token",
        "service-pass",
        "search-key",
        "zellij-token",
        "BEGIN KEY",
    ):
        assert value not in output.out + output.err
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
    calls = _sops_calls(log)
    assert calls == [f"sops --decrypt --output-type json {_vault_path(tmp_path)}"]
    state = (home / ".local/state/dotfiles/secrets.sha256").read_text(encoding="utf-8")
    assert state.split() == ["yes", "yes", "yes", "tinyfish", "yes", "yes", "yes"]


def test_presence_skip_never_checks_identity_or_runs_sops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, _, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    calls = _sops_calls(log)
    assert len(calls) == 1
    marker = tmp_path / "identity-called"
    write_executable(
        home / ".local/bin/sops-age-key",
        f"#!/bin/sh\ntouch '{marker}'\necho 'no token' >&2\nexit 1\n",
    )
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == len(calls)
    assert not marker.exists()


def test_old_marker_file_is_honored_without_a_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    calls = _sops_calls(log)
    assert len(calls) == 1
    (config / "sops/keys.age").unlink()
    marker = tmp_path / "identity-called"
    write_executable(
        home / ".local/bin/sops-age-key",
        f"#!/bin/sh\ntouch '{marker}'\necho 'no token' >&2\nexit 1\n",
    )
    state = home / ".local/state/dotfiles/secrets.sha256"
    state.write_text(f"{'0' * 64} legacy-pat yes yes tinyfish yes yes none\n", encoding="utf-8")
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == len(calls)
    assert not marker.exists()


def test_unchanged_outputs_skip_sops_and_missing_file_repairs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    _, config, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    first_calls = _sops_calls(log)
    assert len(first_calls) == 1
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == len(first_calls)
    (config / "opencode/.env").unlink()
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == len(first_calls) + 1
    assert (config / "opencode/.env").is_file()


def test_invalid_marker_state_forces_a_decrypt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, _, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 1
    state = home / ".local/state/dotfiles/secrets.sha256"
    state.write_text("garbage yes yes tinyfish yes yes yes\n", encoding="utf-8")
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 2
    assert state.read_text(encoding="utf-8").split() == [
        "yes",
        "yes",
        "yes",
        "tinyfish",
        "yes",
        "yes",
        "skipped",
    ]


def test_missing_optional_keys_leave_existing_files_and_prune_removes_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(
        tmp_path,
        monkeypatch,
        document={
            "dotfiles": {
                "engine": {
                    "tinyfish": {"api_key": "search-key"},
                    "ssh": {"smortress_private_key": "ssh-key"},
                }
            }
        },
    )
    preserved = {
        config / "gh/token": "hand-token\n",
        config / "zellij/web-token": "old-zellij\n",
        config / "opencode/remote-password": "old-remote\n",
    }
    for path, content in preserved.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 1
    for path, content in preserved.items():
        assert path.read_text(encoding="utf-8") == content
    assert not (config / "opencode/assistant-password").exists()
    assert not (config / "noctalia/fastmail-caldav-password").exists()
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 1
    assert secrets.main(["--prune"]) == 0
    assert len(_sops_calls(log)) == 2
    for path in preserved:
        assert not path.exists()
    assert (home / ".ssh/id_smortress").read_text(encoding="utf-8") == "ssh-key\n"


def test_adding_desktop_linux_installs_the_optional_caldav_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="personal")
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 1
    assert not (config / "noctalia/fastmail-caldav-password").exists()
    state = home / ".local/state/dotfiles/secrets.sha256"
    assert state.read_text(encoding="utf-8").split()[-1] == "skipped"
    monkeypatch.setenv("MISE_ENV", "desktop-linux,personal")
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 2
    assert (config / "noctalia/fastmail-caldav-password").read_text(encoding="utf-8") == (
        "caldav-pass\n"
    )
    assert state.read_text(encoding="utf-8").split()[-1] == "yes"


def test_refresh_forces_a_decrypt_and_applies_changed_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    _, config, log = setup_secret_env(tmp_path, monkeypatch)
    assert secrets.main([]) == 0
    updated = _default_document()
    updated["components"]["agent"]["agent-assistant-password"] = "assistant-pass-2"
    updated["dotfiles"]["engine"]["tinyfish"]["api_key"] = "search-key-2"
    updated["dotfiles"]["engine"]["github"]["personal_pat"] = "github-token-2"
    _write_document(tmp_path, updated)
    assert secrets.main([]) == 0
    assert len(_sops_calls(log)) == 1
    assert (config / "opencode/.env").read_text(encoding="utf-8") == "TINYFISH_API_KEY=search-key\n"
    assert secrets.main(["--refresh"]) == 0
    assert len(_sops_calls(log)) == 2
    assert (config / "opencode/.env").read_text(
        encoding="utf-8"
    ) == "TINYFISH_API_KEY=search-key-2\n"
    assert (config / "opencode/assistant-password").read_text(
        encoding="utf-8"
    ) == "assistant-pass-2\n"
    assert (config / "gh/token").read_text(encoding="utf-8") == "github-token-2\n"
    for path in (
        config / "opencode/.env",
        config / "opencode/assistant-password",
        config / "gh/token",
    ):
        assert path.stat().st_mode & 0o777 == 0o600


def test_missing_required_key_fails_without_overwriting_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import secrets

    _, config, _ = setup_secret_env(
        tmp_path,
        monkeypatch,
        document={"dotfiles": {"engine": {"tinyfish": {"api_key": "only-this"}}}},
    )
    (config / "opencode").mkdir(parents=True)
    (config / "opencode/.env").write_text("keep\n", encoding="utf-8")
    assert secrets.main([]) == 1
    assert (config / "opencode/.env").read_text(encoding="utf-8") == "keep\n"
    assert (
        "dotfiles.engine.tinyfish.api_key and dotfiles.engine.ssh.smortress_private_key"
        in capsys.readouterr().err
    )


def test_sops_decrypt_failure_leaves_existing_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import secrets

    _, config, _ = setup_secret_env(tmp_path, monkeypatch)
    (config / "opencode").mkdir(parents=True)
    (config / "opencode/.env").write_text("keep\n", encoding="utf-8")
    fake_sops = tmp_path / "bin/sops"
    fake_sops.write_text("#!/bin/sh\necho 'no key' >&2\nexit 1\n", encoding="utf-8")
    fake_sops.chmod(0o755)
    assert secrets.main([]) == 1
    assert (config / "opencode/.env").read_text(encoding="utf-8") == "keep\n"
    assert "sops could not decrypt" in capsys.readouterr().err


def test_work_machine_installs_none_and_removes_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="desktop-macos,work")
    _vault_path(tmp_path).unlink()
    marker = tmp_path / "identity-called"
    write_executable(home / ".local/bin/sops-age-key", f"#!/bin/sh\ntouch '{marker}'\n")
    for relative in (
        ".config/opencode/.env",
        ".config/opencode/remote-password",
        ".config/opencode/assistant-password",
        ".config/gh/token",
        ".ssh/id_smortress",
        ".config/zellij/web-token",
        ".config/noctalia/fastmail-caldav-password",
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
        ".config/opencode/assistant-password",
        ".config/gh/token",
        ".ssh/id_smortress",
        ".config/zellij/web-token",
        ".config/noctalia/fastmail-caldav-password",
        ".config/sops/fido2-identity.txt",
        ".config/sops/keys.age",
        ".config/sops/age/keys.txt",
        ".ssh/id_smortress_sudo_1",
    ):
        assert not (home / relative).exists(), relative
    assert not log.exists()
    assert not marker.exists()


def test_darwin_fails_closed_even_without_work_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    home, config, log = setup_secret_env(tmp_path, monkeypatch, env_set="personal")
    monkeypatch.setattr(secrets, "uname_s", lambda: "Darwin")
    marker = tmp_path / "identity-called"
    write_executable(home / ".local/bin/sops-age-key", f"#!/bin/sh\ntouch '{marker}'\n")
    for path in (
        config / "opencode/.env",
        config / "opencode/assistant-password",
        config / "gh/token",
        config / "noctalia/fastmail-caldav-password",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("personal-value\n", encoding="utf-8")
    assert secrets.main([]) == 0
    for path in (
        config / "opencode/.env",
        config / "opencode/assistant-password",
        config / "gh/token",
        config / "noctalia/fastmail-caldav-password",
    ):
        assert not path.exists()
    assert not log.exists()
    assert not marker.exists()


def test_no_identity_leaves_secrets_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import secrets

    _, config, log = setup_secret_env(tmp_path, monkeypatch)
    (config / "sops/keys.age").unlink()
    assert secrets.main([]) == 0
    assert not log.exists()
    err = capsys.readouterr().err
    assert "no " in err and "leaving the secrets alone" in err
    assert not (config / "opencode/.env").exists()


def test_unusable_identity_helper_leaves_secrets_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.dotfiles import secrets

    home, _, log = setup_secret_env(tmp_path, monkeypatch)
    helper = home / ".local/bin/sops-age-key"
    write_executable(helper, "#!/bin/sh\necho 'no token' >&2\nexit 1\n")
    assert secrets.main([]) == 0
    assert not log.exists()
    assert "no usable SOPS identity: no token" in capsys.readouterr().err


def test_dotfiles_envs_overrides_mise_env_for_work_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    _, config, _ = setup_secret_env(tmp_path, monkeypatch, env_set="personal")
    assert secrets.main([]) == 0
    assert (config / "gh/token").is_file()
    monkeypatch.setenv("DOTFILES_ENVS", "work")
    assert secrets.main([]) == 0
    assert not (config / "gh/token").exists()


def test_unset_mise_env_reads_local_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from homelab.dotfiles import secrets

    _, config, _ = setup_secret_env(tmp_path, monkeypatch, env_set="personal")
    local = config / "mise/miserc.local.toml"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text('env = ["desktop-linux", "personal"]\n', encoding="utf-8")
    monkeypatch.delenv("MISE_ENV", raising=False)
    assert secrets.main([]) == 0
    assert (config / "gh/token").is_file()
    assert (config / "noctalia/fastmail-caldav-password").read_text(encoding="utf-8") == (
        "caldav-pass\n"
    )
