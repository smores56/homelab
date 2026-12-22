"""Secrets, access guards and the tailscale CLI wrapper."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest


def _text(repo_root: Path, relative: str) -> str:
    if relative == "units/hosts/server/image/Containerfile":
        from homelab.tooling.modules import render_host_text

        return render_host_text(repo_root, "server")
    return (repo_root / relative).read_text(encoding="utf-8")


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_secrets_manifest_and_password_unit(repo_root: Path) -> None:
    manifest = _text(
        repo_root, "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    )
    expected_rows = {
        "restic-password.yaml": ("hosts.server.restic.password", "value"),
        "r2-credentials.yaml": ("hosts.server.r2", "env"),
        "tailscale.yaml": ("hosts.server.tailscale", "document"),
        "smores-password-hash.yaml": ("hosts.server.smores.password_hash", "value"),
        "notifications.yaml": ("hosts.server.notifications", "document"),
    }
    for name, (key, output) in expected_rows.items():
        rows = [
            line.split()
            for line in manifest.splitlines()
            if line.split() and line.split()[0] == name
        ]
        assert len(rows) == 1, name
        assert rows[0][1:3] == ["boot-secrets", key], name
        assert rows[0][3:] == ["root", "root", "0400", output], name
    assert "agent-github-token.yaml" not in manifest
    assert not (repo_root / "units/hosts/server/state/rootfs/etc/homelab/secrets.manifest").exists()

    unit = _text(repo_root, "units/hosts/server/state/systemd/user-password.service")
    directives = "\n".join(line for line in unit.splitlines() if not line.lstrip().startswith("#"))
    assert "Requires=sops-decrypt.service" in directives or "sops-decrypt.service" in directives
    assert "After=" in directives and "sops-decrypt.service" in directives
    assert "ConditionPathExists=/run/homelab/secrets/smores-password-hash.yaml" in directives
    assert "ExecStart=/usr/libexec/user-password" in directives
    assert "usermod" not in directives
    assert "chpasswd" not in directives
    assert "usermod -p" not in unit

    sops_unit = _text(repo_root, "units/hosts/server/state/systemd/sops-decrypt.service")
    assert "ExecStartPre=" not in sops_unit
    assert "secrets-seed" not in sops_unit
    assert "ExecStart=/usr/libexec/sops-decrypt" in sops_unit
    assert "After=local-fs.target" in sops_unit
    services = _text(repo_root, "units/boot-helper/src/homelab/boot_helper/server_services.py")
    assert '["chpasswd", "-e"]' in services
    assert "usermod -p" not in services
    assert 'account = "smores"' in services


def test_check_access_secrets_verifies_the_central_vault_metadata(
    repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from homelab.server.check import Context, Report
    from homelab.server.check_access import _secrets

    report = Report()
    _secrets(Context(repo_root), report)
    assert report.failures == 0
    output = capsys.readouterr().out
    assert "ok   the central vault is SOPS-encrypted" in output
    assert "ok   the central vault is ciphertext" in output
    assert "ok   restic-password.yaml names the boot bundle" in output


def test_containerfile_verifies_pinned_binaries_and_shims(repo_root: Path) -> None:
    text = _text(repo_root, "units/hosts/server/image/Containerfile")
    for expected in (
        'echo "${SOPS_SHA256}  /tmp/sops" | sha256sum -c -',
        'echo "${AGE_SHA256}  /tmp/age.tar.gz" | sha256sum -c -',
        'echo "${RESTIC_SHA256}  /tmp/restic.bz2" | sha256sum -c -',
        "chmod 0600 /etc/ssh/sudo_authorized_keys",
        "chmod 0644 /etc/pki/containers/homelab.pub /usr/share/homelab/secrets.manifest",
        "test -e /etc/ssh/sudo_authorized_keys",
        "! grep -q 'sk-ssh-ed25519' /etc/ssh/authorized_keys.d/smores",
    ):
        assert expected in text, expected
    for forbidden in (
        "units/materia/state/secrets/vault.yml",
        "/etc/homelab/secrets/vault.yml",
        "secrets.index.json",
        "/usr/libexec/secrets-index",
        "/usr/libexec/secrets-seed",
    ):
        assert forbidden not in text, forbidden
    for command in (
        "access-lockdown",
        "sops-decrypt",
        "selinux-policy-converge",
        "user-password",
        "data-health",
    ):
        assert command in text, command
    assert "secrets-seed" not in text


def test_access_bootstrap_marks_wired_interfaces_and_fails_before_claim(
    repo_root: Path,
    tooling_cli,
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    log = tmp_path / "log"
    _write_exe(
        bin_dir / "nmcli",
        "#!/usr/bin/env bash\n"
        f'printf "nmcli %s\\n" "$*" >>"{log}"\n'
        "case ${1-} in\n"
        "  -t)\n"
        '    case " $* " in\n'
        "      *' connection show '*) printf 'uuid-eth:802-3-ethernet\\nuuid-wifi:802-11-wireless\\n' ;;\n"
        "      *' device status '*) printf 'eth0:ethernet:connected\\nwlan0:wifi:connected\\n' ;;\n"
        "    esac ;;\n"
        "  connection)\n"
        "    [[ ${FAKE_NMCLI_FAIL:-} == modify ]] && exit 4\n"
        "    ;;\n"
        "  device)\n"
        "    [[ ${FAKE_NMCLI_FAIL:-} == reapply ]] && exit 3\n"
        "    ;;\n"
        "esac\n"
        "exit 0\n",
    )
    _write_exe(
        bin_dir / "firewall-cmd",
        "#!/usr/bin/env bash\n"
        f'printf "firewall-cmd %s\\n" "$*" >>"{log}"\n'
        "[[ ${FAKE_FIREWALL_FAIL:-} == 1 ]] && exit 1\n"
        "exit 0\n",
    )
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "STUB_LOG": str(log),
    }
    success = tooling_cli("access-bootstrap", env=env)
    assert success.returncode == 0
    assert (
        "access-bootstrap: wired interfaces in the bootstrap zone until enrollment"
        in success.stdout
    )
    lines = log.read_text(encoding="utf-8").splitlines()
    assert "nmcli connection modify uuid-eth connection.zone bootstrap" in lines
    assert "nmcli connection modify uuid-wifi connection.zone bootstrap" not in lines
    assert "nmcli device reapply eth0" in lines
    assert "nmcli device reapply wlan0" not in lines
    assert "firewall-cmd --reload" in lines

    log.write_text("", encoding="utf-8")
    refused = tooling_cli(
        "access-bootstrap",
        env={**env, "FAKE_NMCLI_FAIL": "modify"},
    )
    assert refused.returncode != 0
    assert "access-bootstrap:" not in refused.stdout
    assert "firewall-cmd --reload" not in log.read_text(encoding="utf-8")

    refused_reload = tooling_cli(
        "access-bootstrap",
        env={**env, "FAKE_FIREWALL_FAIL": "1"},
    )
    assert refused_reload.returncode != 0
    assert "access-bootstrap:" not in refused_reload.stdout


def test_tofu_cloudflare_refuses_a_legacy_state_directory(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    completed = tooling_cli(
        "tofu-cloudflare",
        "plan",
        env={
            "CLOUDFLARE_API_TOKEN": "token",
            "CLOUDFLARE_LEGACY_TOFU_DIR": str(legacy),
            "CLOUDFLARE_SECRETS_FILE": str(_central_vault(tmp_path, write=False)),
        },
    )
    assert completed.returncode != 0
    combined = completed.stdout + completed.stderr
    assert "this repository state is authoritative" in combined


def test_tailscale_cli_wrapper_is_transparent(repo_root: Path, tmp_path: Path) -> None:
    script = _text(repo_root, "units/materia/state/components/host-jobs/tailscale-cli.sh")
    log = tmp_path / "argv.log"
    fake_cli = _write_exe(
        tmp_path / "tailscale-real",
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$@" >"{log}"\n'
        'printf "out:%s\\n" "$1"\n'
        'printf "err:%s\\n" "$1" >&2\n'
        "exit 7\n",
    )
    wrapper = tmp_path / "tailscale"
    wrapper.write_text(script.replace("/usr/bin/tailscale", str(fake_cli)), encoding="utf-8")
    wrapper.chmod(0o755)
    completed = subprocess.run(
        [str(wrapper), "status", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 7
    assert completed.stdout == "out:status\n"
    assert completed.stderr == "err:status\n"
    assert log.read_text(encoding="utf-8").splitlines() == ["status", "--json"]

    empty = subprocess.run([str(wrapper)], capture_output=True, text=True, check=False)
    assert empty.returncode == 7
    assert log.read_text(encoding="utf-8").strip() == ""
    assert 'exec /usr/bin/tailscale "$@"' in script
    assert "podman" not in script


def _central_vault(tmp_path: Path, *, write: bool = True) -> Path:
    vault = tmp_path / "units" / "materia" / "state" / "secrets" / "vault.yml"
    if write:
        vault.parent.mkdir(parents=True, exist_ok=True)
        vault.write_text(
            """\
tofu:
  cloudflare:
    api_tokens:
      platform_zone_rw: synthetic-platform-zone-rw
      platform_zone_ro: synthetic-platform-zone-ro
    r2_access_keys:
      tofu_state_rw:
        access_key_id: synthetic-state-id
        secret_access_key: synthetic-state-secret
      tofu_state_ro:
        access_key_id: synthetic-state-id-ro
        secret_access_key: synthetic-state-secret-ro
""",
            encoding="utf-8",
        )
    return vault


def _tofu_stubs(tmp_path: Path) -> dict[str, Path]:
    bin_dir = tmp_path / "bin"
    log = tmp_path / "stub.log"
    log.write_text("", encoding="utf-8")
    sops_script = """\
#!/usr/bin/env bash
printf 'sops %s\\n' "$*" >>"__LOG__"
[[ ${FAKE_SOPS_EMPTY:-} == 1 ]] && exit 0
extract=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --extract) extract=$2; shift 2 ;;
    *) shift ;;
  esac
done
case "$extract" in
  '["tofu"]["cloudflare"]["api_tokens"]["platform_zone_rw"]') printf 'token-from-vault' ;;
  '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["access_key_id"]') printf 'state-access-id' ;;
  '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["secret_access_key"]') printf 'state-secret' ;;
  *) printf 'unexpected extract: %s\\n' "$extract" >&2; exit 1 ;;
esac
""".replace("__LOG__", str(log))
    _write_exe(bin_dir / "sops", sops_script)
    _write_exe(
        bin_dir / "tofu",
        "#!/usr/bin/env bash\n"
        f'printf "tofu %s AWS=%s/%s TOKEN=%s\\n" "$*" "${{AWS_ACCESS_KEY_ID:-}}" "${{AWS_SECRET_ACCESS_KEY:-}}" "${{CLOUDFLARE_API_TOKEN:-}}" >>"{log}"\n'
        "exit 0\n",
    )
    return {"bin": bin_dir, "log": log}


def test_tofu_unreadable_store_is_refused_before_tofu(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    stubs = _tofu_stubs(tmp_path)
    completed = tooling_cli(
        "tofu-cloudflare",
        "plan",
        env={
            "PATH": f"{stubs['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
            "CLOUDFLARE_API_TOKEN": "",
            "CLOUDFLARE_LEGACY_TOFU_DIR": str(tmp_path / "no-legacy"),
            "CLOUDFLARE_SECRETS_FILE": str(_central_vault(tmp_path, write=False)),
        },
    )
    assert completed.returncode != 0
    assert "cannot read" in completed.stdout + completed.stderr
    assert stubs["log"].read_text(encoding="utf-8") == ""


def test_tofu_store_without_state_pair_is_refused_not_borrowed_from_backup(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    stubs = _tofu_stubs(tmp_path)
    vault = _central_vault(tmp_path)
    completed = tooling_cli(
        "tofu-cloudflare",
        "plan",
        env={
            "PATH": f"{stubs['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
            "CLOUDFLARE_API_TOKEN": "token",
            "AWS_ACCESS_KEY_ID": "",
            "AWS_SECRET_ACCESS_KEY": "",
            "FAKE_SOPS_EMPTY": "1",
            "CLOUDFLARE_LEGACY_TOFU_DIR": str(tmp_path / "no-legacy"),
            "CLOUDFLARE_SECRETS_FILE": str(vault),
            "R2_ACCESS_KEY_ID": "backup-id",
            "R2_SECRET_ACCESS_KEY": "backup-secret",
        },
    )
    combined = completed.stdout + completed.stderr
    assert completed.returncode != 0
    assert "tofu.cloudflare.r2_access_keys.tofu_state_rw.access_key_id" in combined
    assert "tofu.cloudflare.r2_access_keys.tofu_state_rw.secret_access_key" in combined
    assert "tofu " not in stubs["log"].read_text(encoding="utf-8")


def test_tofu_provided_pair_reaches_tofu_unchanged(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    stubs = _tofu_stubs(tmp_path)
    vault = _central_vault(tmp_path)
    completed = tooling_cli(
        "tofu-cloudflare",
        "plan",
        "-no-color",
        env={
            "PATH": f"{stubs['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
            "CLOUDFLARE_API_TOKEN": "token",
            "AWS_ACCESS_KEY_ID": "id",
            "AWS_SECRET_ACCESS_KEY": "secret",
            "AWS_DEFAULT_REGION": "",
            "CLOUDFLARE_LEGACY_TOFU_DIR": str(tmp_path / "no-legacy"),
            "CLOUDFLARE_SECRETS_FILE": str(vault),
        },
    )
    assert completed.returncode == 0, completed.stderr
    lines = stubs["log"].read_text(encoding="utf-8").splitlines()
    assert not any("sops" in line for line in lines)
    tofu_line = next(line for line in lines if line.startswith("tofu "))
    assert "tofu -chdir=" in tofu_line
    assert " plan -no-color" in tofu_line
    assert "AWS=id/secret TOKEN=token" in tofu_line


def test_tofu_state_pair_comes_from_state_keys(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    stubs = _tofu_stubs(tmp_path)
    vault = _central_vault(tmp_path)
    completed = tooling_cli(
        "tofu-cloudflare",
        "plan",
        env={
            "PATH": f"{stubs['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
            "CLOUDFLARE_API_TOKEN": "token",
            "AWS_ACCESS_KEY_ID": "",
            "AWS_SECRET_ACCESS_KEY": "",
            "CLOUDFLARE_LEGACY_TOFU_DIR": str(tmp_path / "no-legacy"),
            "CLOUDFLARE_SECRETS_FILE": str(vault),
        },
    )
    assert completed.returncode == 0, completed.stderr
    lines = stubs["log"].read_text(encoding="utf-8").splitlines()
    assert any("AWS=state-access-id/state-secret" in line for line in lines)
    for extract in (
        '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["access_key_id"]',
        '["tofu"]["cloudflare"]["r2_access_keys"]["tofu_state_rw"]["secret_access_key"]',
    ):
        assert any(extract in line and str(vault) in line for line in lines), extract
    combined = completed.stdout + completed.stderr
    assert "state-access-id" not in combined
    assert "state-secret" not in combined


def test_access_bootstrap_failed_reapply_still_opens_the_window(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    log = tmp_path / "log"
    log.write_text("", encoding="utf-8")
    _write_exe(
        bin_dir / "nmcli",
        "#!/usr/bin/env bash\n"
        f'printf "nmcli %s\\n" "$*" >>"{log}"\n'
        "case ${1-} in\n"
        "  -t)\n"
        '    case " $* " in\n'
        "      *' connection show '*) printf 'uuid-eth:802-3-ethernet\\n' ;;\n"
        "      *' device status '*) printf 'eth0:ethernet:connected\\n' ;;\n"
        "    esac ;;\n"
        "  device) exit 3 ;;\n"
        "esac\n"
        "exit 0\n",
    )
    _write_exe(
        bin_dir / "firewall-cmd",
        f'#!/usr/bin/env bash\nprintf "firewall-cmd %s\\n" "$*" >>"{log}"\nexit 0\n',
    )
    completed = tooling_cli(
        "access-bootstrap",
        env={
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "STUB_LOG": str(log),
        },
    )
    assert completed.returncode == 0
    assert (
        "access-bootstrap: wired interfaces in the bootstrap zone until enrollment"
        in completed.stdout
    )
    lines = log.read_text(encoding="utf-8").splitlines()
    assert "nmcli connection modify uuid-eth connection.zone bootstrap" in lines
    assert "firewall-cmd --reload" in lines


def test_write_path_findings_and_declared_roots(
    repo_root: Path, tooling_cli, tmp_path: Path
) -> None:
    bad = tmp_path / "bad-units"
    bad.mkdir()
    (bad / "bad.service").write_text("[Service]\nReadWritePaths=/srv/unlisted\n", encoding="utf-8")
    completed = tooling_cli("storage-layout", "unit_write_findings", str(bad))
    assert completed.returncode == 0
    assert "/srv/unlisted" in completed.stdout
    assert "not a declared write root" in completed.stdout

    bad_podman = tmp_path / "bad-podman"
    bad_podman.mkdir()
    (bad_podman / "bad.service").write_text(
        "[Service]\nExecStart=/usr/bin/podman run --rm --volume /var/lib/unlisted:/data:rw image\n",
        encoding="utf-8",
    )
    completed = tooling_cli("storage-layout", "unit_write_findings", str(bad_podman))
    assert completed.returncode == 0
    assert "/var/lib/unlisted" in completed.stdout
    assert "not a declared write root" in completed.stdout

    assert (
        tooling_cli(
            "storage-layout", "host_write_root_for", "/var/lib/homelab/update", check=True
        ).stdout.strip()
        == "control"
    )
    assert (
        tooling_cli(
            "storage-layout", "host_write_root_for", "/var/lib/restic/ssd", check=True
        ).stdout.strip()
        == "repository"
    )
    assert (
        tooling_cli(
            "storage-layout", "host_write_root_for", "/var/cache/restic", check=True
        ).stdout.strip()
        == "cache"
    )

    good = tmp_path / "good-units"
    good.mkdir()
    (good / "good.service").write_text(
        "[Service]\n"
        "ReadWritePaths=/var/lib/homelab/update /var/lib/restic/ssd /var/cache/restic\n"
        "ReadWritePaths=/srv/music /var/lib/state/agent/local /var/lib/cache/agent/model /var/home/smores/notes\n"
        "StateDirectory=homelab/update\n"
        "CacheDirectory=restic\n"
        "WorkingDirectory=/var/lib/state/agent/local\n"
        "ExecStart=/usr/bin/podman run --rm --volume /var/lib/state/agent/feeds:/feeds:z image\n",
        encoding="utf-8",
    )
    completed = tooling_cli("storage-layout", "unit_write_findings", str(good))
    assert completed.returncode == 0
    assert completed.stdout.strip() == ""

    readonly = tmp_path / "readonly"
    readonly.mkdir()
    (readonly / "good.service").write_text(
        "[Service]\nExecStart=/usr/bin/podman run --rm --volume /srv/music:/music:ro --volume /usr/share/homelab/agent:/agent:ro image\n",
        encoding="utf-8",
    )
    (readonly / "good.container").write_text(
        "[Container]\nVolume=/srv/books:/books:ro,z\nVolume=/usr/share/homelab/agent:/agent:ro\n",
        encoding="utf-8",
    )
    completed = tooling_cli("storage-layout", "unit_write_findings", str(readonly))
    assert completed.returncode == 0
    assert completed.stdout.strip() == ""

    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "bad.sh").write_text(
        "podman run --rm --volume /srv/music:/music:rw image\n", encoding="utf-8"
    )
    completed = tooling_cli("storage-layout", "script_write_findings", str(scripts))
    assert completed.returncode == 0
    assert "/srv/music" in completed.stdout
    assert "raw/music is immutable" in completed.stdout

    good_scripts = tmp_path / "good-scripts"
    good_scripts.mkdir()
    (good_scripts / "good.sh").write_text(
        "podman run --rm --volume /srv/github:/archive:rw image\n", encoding="utf-8"
    )
    completed = tooling_cli("storage-layout", "script_write_findings", str(good_scripts))
    assert completed.returncode == 0
    assert completed.stdout.strip() == ""


def test_notifications_secret_has_manifest_and_runbook_step(repo_root: Path) -> None:
    manifest = _text(
        repo_root, "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
    )
    assert re.search(r"^notifications\.yaml\s", manifest, re.MULTILINE)
    runbook = _text(repo_root, "units/hosts/server/runbook.md")
    assert "notifications.yaml" in runbook
