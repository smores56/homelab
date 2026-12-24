"""Owner file and runtime backup-secret renderer contracts."""

from __future__ import annotations

import re
from pathlib import Path

from homelab.materia.source import EXPECTED_HOSTS, OWNER_MIGRATION_SECRETS, parse_unit_file


def _text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_owner_secrets_component_is_only_on_the_owner_hosts(repo_root: Path) -> None:
    hosts = {
        host: components
        for host, components in EXPECTED_HOSTS.items()
        if "owner-secrets" in components
    }
    assert set(hosts) == {"smortress", "smorespro"}
    assert "owner-secrets" not in EXPECTED_HOSTS["smoresnet"]

    manifest = _text(repo_root, "units/materia/state/components/owner-secrets/MANIFEST.toml")
    # The vault cannot be re-encrypted without the admin age identity, so the
    # component must not declare any leaf that is absent from the tracked vault.
    assert "Secrets = []" in manifest
    assert "components.owner-secrets" in manifest
    assert "owner-migration" in manifest.lower()
    assert 'State = "inert"' in manifest
    assert "Disabled = true" in manifest
    assert "Oneshot = true" in manifest
    assert all(f'"{name}"' not in manifest for name in OWNER_MIGRATION_SECRETS["owner-secrets"])
    assert "tinyfish" not in manifest.lower()
    assert "zellij" not in manifest.lower()


def test_owner_secrets_renderer_installs_exactly_five_0600_owner_files(repo_root: Path) -> None:
    script = _text(
        repo_root, "units/materia/state/components/owner-secrets/owner-secrets-render.sh"
    )
    assert tuple(re.findall(r"install_secret (materia-[a-z0-9-]+)", script)) == tuple(
        f"materia-{name}" for name in OWNER_MIGRATION_SECRETS["owner-secrets"]
    )
    expected = [
        ("materia-github-token", ".config/gh/token", "0600"),
        ("materia-smortress-private-key", ".ssh/id_smortress", "0600"),
        ("materia-opencode-server-password", ".config/opencode/server-password", "0600"),
        (
            "materia-fastmail-caldav-password",
            ".config/noctalia/fastmail-caldav-password",
            "0600",
        ),
        ("materia-sops-age-key", ".config/sops/keys.age", "0600"),
    ]
    calls = [
        (secret, destination.removeprefix("$owner_home/"), mode)
        for secret, destination, mode in re.findall(
            r'^install_secret (materia-[a-z0-9-]+) "\$owner_home/([^"]+)" ([0-7]{4})$',
            script,
            re.MULTILINE,
        )
    ]
    assert calls == expected
    assert script.count("install_secret materia-") == 5
    assert "\"$podman_bin\" secret inspect --showsecret --format '{{.SecretData}}'" in script
    assert 'chmod "$mode" -- "$tmp"' in script
    assert 'chown "$owner_uid:$owner_gid" -- "$tmp"' in script
    assert "owner_id=$(stat -c '%u:%g' -- \"$owner_home\")" in script
    assert "owner_uid=${owner_id%%:*}" in script
    assert "owner_gid=${owner_id#*:}" in script
    assert "OWNER_UID" not in script and "OWNER_GID" not in script
    assert "1000" not in script
    assert 'mv -f -- "$tmp" "$destination"' in script
    assert "set -x" not in script
    install_helper = script.split("install_secret() {", 1)[1].split("\n}", 1)[0]
    assert "set -x" not in install_helper
    assert 'cat -- "$secret"' not in script
    assert "printf" in script  # only status/empty checks append a newline; no values
    for stale in (
        ".config/opencode/.env",
        ".config/opencode/remote-password",
        ".config/opencode/assistant-password",
        ".config/zellij/web-token",
    ):
        assert stale in script
    for forbidden in ("tinyfish", "token=$(", "escaped="):
        assert forbidden not in script.lower()

    service = parse_unit_file(
        repo_root / "units/materia/state/components/owner-secrets/owner-secrets-render.service"
    )
    assert service.value("Service", "Type") == "oneshot"
    assert service.value("Service", "RemainAfterExit") == "yes"
    assert service.value("Service", "PrivateTmp") == "yes"
    assert service.value("Service", "ExecStart") == (
        "/var/lib/materia/scripts/owner-secrets-render.sh"
    )
    assert "User=" not in service.path.read_text(encoding="utf-8")


def test_backup_secrets_renderer_extracts_existing_hosts_leaves(repo_root: Path) -> None:
    script = _text(repo_root, "units/materia/state/components/backups/backup-secrets-render.sh")
    manifest = _text(repo_root, "units/materia/state/components/backups/MANIFEST.toml")
    assert "Secrets = []" in manifest
    assert "materia-" not in manifest + script
    assert '--extract \'["hosts"]["server"]["restic"]["password"]\'' in script
    assert '--extract \'["hosts"]["server"]["r2"]\' --output-type json' in script
    assert 'SOPS_AGE_KEY_FILE="$age_key"' in script
    assert "restic-password.yaml" in script
    assert "r2-credentials.yaml" in script
    assert "AWS_ACCESS_KEY_ID=" in script
    assert "AWS_SECRET_ACCESS_KEY=" in script
    assert "AWS_DEFAULT_REGION=auto" in script
    assert 'chmod 0600 -- "$restic_tmp" "$r2_tmp"' in script
    assert 'chown 0:0 -- "$restic_tmp" "$r2_tmp"' in script
    assert 'mv -f -- "$restic_tmp" "$runtime_dir/restic-password.yaml"' in script
    assert 'mv -f -- "$r2_tmp" "$runtime_dir/r2-credentials.yaml"' in script
    assert "set -x" not in script
    assert "echo " not in script
    service = parse_unit_file(
        repo_root / "units/materia/state/components/backups/backup-secrets-render.service"
    )
    assert service.value("Service", "Type") == "oneshot"
    assert service.value("Service", "RemainAfterExit") == "yes"
    assert service.value("Service", "PrivateTmp") == "yes"
    assert (
        service.value("Service", "ExecStart") == "/var/lib/materia/scripts/backup-secrets-render.sh"
    )
    assert service.value("Unit", "Requires") == "local-fs.target"
    assert "podman.socket" not in service.path.read_text(encoding="utf-8")
