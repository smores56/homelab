"""SOPS policy and ciphertext corpus behavior tests."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from homelab.secrets import bundle_path, load_index
from homelab.tooling import secrets as tooling_secrets

CENTRAL_VAULT = Path("units/materia/state/secrets/vault.yml")
RECIPIENT = re.compile(r"^age1[0-9a-z]+$")
ARMOR = re.compile(
    r"^-----BEGIN AGE ENCRYPTED FILE-----\n([A-Za-z0-9+/=\n]+)-----END AGE ENCRYPTED FILE-----\n?$"
)
ARMOR_BODY = re.compile(r"\n[A-Za-z0-9+/=]{40,}\n")
FIXTURE_RECIPIENT = "age1" + "a" * 20
COMPLETE_ARMOR = (
    "-----BEGIN AGE ENCRYPTED FILE-----\n" + "A" * 48 + "\n-----END AGE ENCRYPTED FILE-----\n"
)


def run(
    args: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def commit(repo: Path) -> None:
    added = run(["git", "-C", str(repo), "add", "-A"])
    assert added.returncode == 0, added.stderr
    committed = run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ]
    )
    assert committed.returncode == 0, committed.stderr


def write_json_cipher(path: Path, recipients: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "secret": {"enc": "fake"},
        "sops": {"age": [{"recipient": r, "enc": "fake"} for r in recipients]},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_yaml_cipher(path: Path, recipients: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "hosts:",
        "    server:",
        "        restic:",
        "            password: ENC[AES256_GCM,data:x]",
        "sops:",
        "    age:",
    ]
    for recipient in recipients:
        lines += [f"        - recipient: {recipient}", "          enc: |", "            fake"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_complete_yaml_cipher(path: Path, *, with_mac: bool = True) -> None:
    payload = COMPLETE_ARMOR.rstrip("\n").splitlines()
    lines = ["secret: ENC[AES256_GCM,data:x]", "sops:", "    age:"]
    lines += [
        f"        - recipient: {FIXTURE_RECIPIENT}",
        "          enc: |",
        *(f"            {line}" for line in payload),
    ]
    if with_mac:
        lines.append("    mac: ENC[AES256_GCM,data:mac]")
    lines += ["    version: 3.9.4", "    lastmodified: 2026-12-20T00:00:00Z"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def check_repo(tooling_cli: list[str], repo: Path) -> subprocess.CompletedProcess[str]:
    return run([*tooling_cli, "sops-policy", "check", "--repo", str(repo)])


# --- policy shapes -----------------------------------------------------------
ScratchRepo = Callable[[Path], tuple[Path, list[str]]]


def test_a_canonical_central_vault_passes(
    tmp_path: Path,
    scratch_repo: ScratchRepo,
    tooling_cli: list[str],
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    write_yaml_cipher(repo / CENTRAL_VAULT, recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode == 0, result.stderr
    assert "ok   platform:" in result.stdout


def test_a_missing_central_vault_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path)
    (repo / "placeholder.txt").write_text("only the policy is tracked\n", encoding="utf-8")
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0
    assert "central vault must be encrypted" in result.stderr


def test_a_missing_recipient_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    write_yaml_cipher(repo / CENTRAL_VAULT, recipients[:4])
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_reordered_recipient_list_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    reordered = [recipients[1], recipients[0], *recipients[2:]]
    write_yaml_cipher(repo / CENTRAL_VAULT, reordered)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_plaintext_central_vault_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path)
    vault = repo / CENTRAL_VAULT
    vault.parent.mkdir(parents=True, exist_ok=True)
    vault.write_text("hosts: {}\n", encoding="utf-8")
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


@pytest.mark.parametrize(
    "old_path",
    [
        "units/secrets/state/boot.json",
        "units/secrets/state/cloudflare.json",
        "units/dotfiles/engine/state/secrets/dotfiles.json",
    ],
)
def test_old_ciphertext_paths_are_rejected(
    tmp_path: Path,
    scratch_repo: ScratchRepo,
    tooling_cli: list[str],
    old_path: str,
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    write_json_cipher(repo / old_path, recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0
    assert "matched by no creation rule" in result.stderr


def test_an_unmatched_ciphertext_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    write_yaml_cipher(repo / CENTRAL_VAULT, recipients)
    write_yaml_cipher(repo / "elsewhere.yml", recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_second_ciphertext_matching_the_vault_suffix_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path)
    write_yaml_cipher(repo / CENTRAL_VAULT, recipients)
    write_yaml_cipher(repo / "units/dotfiles/engine/state/example" / CENTRAL_VAULT, recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0
    assert "only units/materia/state/secrets/vault.yml is allowed" in result.stderr


def test_an_unencrypted_central_vault_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path)
    vault = repo / CENTRAL_VAULT
    vault.parent.mkdir(parents=True, exist_ok=True)
    vault.write_text("components: {}\n", encoding="utf-8")
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


@pytest.mark.parametrize("profile", ["apps", "dotfiles"])
def test_stale_policy_profiles_are_rejected(
    tmp_path: Path, tooling_cli: list[str], profile: str
) -> None:
    result = run([*tooling_cli, "sops-policy", "render", "--profile", profile], cwd=tmp_path)
    assert result.returncode != 0
    assert "invalid choice" in result.stderr


def test_a_config_claiming_another_profile_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path)
    config = repo / ".sops.yaml"
    config.write_text(
        config.read_text(encoding="utf-8").replace(
            "render --profile platform", "render --profile apps"
        ),
        encoding="utf-8",
    )
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0
    assert "matches no known policy profile" in result.stderr


def test_a_config_with_an_extra_creation_rule_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path)
    config = repo / ".sops.yaml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "  - path_regex: units/secrets/state/.*\\.json$\n"
        + "    key_groups:\n"
        + "      - age:\n"
        + "          - *admin\n"
        + "          - *machine\n"
        + "          - *yk1\n"
        + "          - *yk2\n"
        + "          - *yk3\n",
        encoding="utf-8",
    )
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0
    assert "creation rules are" in result.stderr


# --- the tracked corpus ------------------------------------------------------
def ciphertexts(repo_root: Path) -> list[Path]:
    listed = run(["git", "-C", str(repo_root), "ls-files"])
    assert listed.returncode == 0, listed.stderr
    found: list[Path] = []
    for rel in listed.stdout.splitlines():
        path = repo_root / rel
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix not in {".yaml", ".yml", ".json"}:
            continue
        if tooling_secrets.age_recipients(path):
            found.append(path)
    return found


def sops_block_problem(path: Path) -> str:
    if path.suffix not in {".yaml", ".yml"}:
        return "not a YAML ciphertext"
    in_block = False
    found = False
    entries = 0
    inside = False
    payload = 0
    empty = 0
    recipients = 0
    macs = 0
    versions = 0
    lastmods = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^sops:[ \t]*$", line):
            in_block = True
            found = True
            continue
        if in_block and line and not line[0].isspace():
            in_block = False
        if not in_block:
            continue
        if re.match(r"^[ \t]+(-[ \t]+)?enc:[ \t]*\|", line):
            entries += 1
            inside = True
            payload = 0
            continue
        if inside and "BEGIN AGE ENCRYPTED FILE" in line:
            continue
        if inside and "END AGE ENCRYPTED FILE" in line:
            inside = False
            if payload == 0:
                empty += 1
            continue
        if inside and re.match(r"^[ \t]+[A-Za-z0-9+/=]+$", line) and len(line) > 40:
            payload += 1
            continue
        if re.match(r"^[ \t]+-?[ \t]*recipient:[ \t]*age1[0-9a-z]+[ \t]*$", line):
            recipients += 1
        if re.match(r"^[ \t]+mac:[ \t]*ENC\[", line):
            macs += 1
        if re.match(r'^[ \t]+version:[ \t]*"?[0-9][0-9.]*"?[ \t]*$', line):
            versions += 1
        if re.match(r'^[ \t]+lastmodified:[ \t]*"?[0-9]{4}-[0-9]{2}-[0-9]{2}T', line):
            lastmods += 1
    if not found:
        return "no sops block"
    if recipients == 0:
        return "no age recipient"
    if entries != recipients:
        return "an age recipient has no enc entry"
    if inside or empty:
        return "an age entry has no armored payload"
    if macs != 1:
        return "no mac"
    if versions != 1:
        return "no version"
    if lastmods != 1:
        return "no lastmodified"
    return ""


def plaintext_problem(path: Path) -> str:
    if path.suffix not in {".yaml", ".yml"}:
        return "not a YAML ciphertext"
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(r"^sops:[ \t]*$", line):
            break
        if not line.strip() or line.startswith("#"):
            continue
        if re.match(r"^[^:]+:[ \t]*ENC\[", line):
            continue
        if re.match(r"^[ \t]*[A-Za-z0-9_.-]+:[ \t]*$", line):
            continue
        return f"line {index} is not ciphertext"
    return ""


def test_complete_ciphertext_metadata_fixtures_pass(tmp_path: Path) -> None:
    yaml_bundle = tmp_path / "secret.yaml"
    write_complete_yaml_cipher(yaml_bundle)
    assert sops_block_problem(yaml_bundle) == ""
    assert plaintext_problem(yaml_bundle) == ""


def test_missing_mac_in_ciphertext_metadata_is_reported(tmp_path: Path) -> None:
    yaml_bundle = tmp_path / "secret.yaml"
    write_complete_yaml_cipher(yaml_bundle, with_mac=False)
    assert sops_block_problem(yaml_bundle) == "no mac"


def test_unarmored_age_entry_is_reported(tmp_path: Path) -> None:
    bundle = tmp_path / "secret.yaml"
    write_yaml_cipher(bundle, [FIXTURE_RECIPIENT])
    assert sops_block_problem(bundle) == "an age entry has no armored payload"


def test_plaintext_leaf_outside_sops_is_reported(tmp_path: Path) -> None:
    bundle = tmp_path / "secret.yaml"
    bundle.write_text(
        "secret: not-a-secret-fixture\nsops:\n    version: 3.9.4\n",
        encoding="utf-8",
    )
    assert plaintext_problem(bundle) == "line 1 is not ciphertext"


def test_only_the_central_vault_is_tracked_ciphertext(repo_root: Path) -> None:
    found = ciphertexts(repo_root)
    assert [path.relative_to(repo_root).as_posix() for path in found] == [CENTRAL_VAULT.as_posix()]
    rendered = tooling_secrets.render("platform")
    assert (repo_root / ".sops.yaml").read_text(encoding="utf-8") == rendered
    assert rendered.count("path_regex:") == 1
    keys, rules = tooling_secrets.config_parts(repo_root / ".sops.yaml")
    assert keys == tooling_secrets.RECIPIENTS
    assert rules == [tooling_secrets.PROFILES["platform"]["rule"]]
    assert sorted(tooling_secrets.PROFILES) == ["platform"]
    for old_path in (
        "units/secrets/state/boot.json",
        "units/secrets/state/cloudflare.json",
        "units/dotfiles/engine/state/secrets/dotfiles.json",
        "units/dotfiles/common/state/home/.config/sops/sops.yaml",
    ):
        assert not (repo_root / old_path).exists(), old_path


@pytest.mark.skipif(shutil.which("sops") is None, reason="sops is not installed")
def test_every_tracked_ciphertext_reports_encrypted(repo_root: Path) -> None:
    bad: list[str] = []
    for path in ciphertexts(repo_root):
        result = run(["sops", "filestatus", str(path)])
        try:
            encrypted = json.loads(result.stdout).get("encrypted")
        except json.JSONDecodeError:
            encrypted = None
        if result.returncode != 0 or encrypted is not True:
            bad.append(path.relative_to(repo_root).as_posix())
    assert bad == []


def test_the_policy_checker_passes_the_tracked_corpus(repo_root: Path) -> None:
    result = run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "sops-policy",
            "check",
            "--repo",
            str(repo_root),
        ]
    )
    assert result.returncode == 0, result.stderr


def test_every_tracked_ciphertext_carries_a_complete_sops_block(repo_root: Path) -> None:
    bad: list[str] = []
    for path in ciphertexts(repo_root):
        problem = sops_block_problem(path)
        if problem:
            bad.append(f"{path.relative_to(repo_root).as_posix()}({problem})")
    assert bad == []


def test_no_plaintext_leaf_survives_outside_the_sops_block(repo_root: Path) -> None:
    bad: list[str] = []
    for path in ciphertexts(repo_root):
        problem = plaintext_problem(path)
        if problem:
            bad.append(f"{path.relative_to(repo_root).as_posix()}({problem})")
    assert bad == []


def test_every_indexed_output_resolves_in_the_central_vault(repo_root: Path) -> None:
    index = load_index(repo_root)
    assert "operator" not in index
    outputs = index.get("outputs", [])
    assert outputs
    assert index.get("bundles") == {output["name"]: "boot-secrets" for output in outputs}
    bundle_file = bundle_path(repo_root, "boot-secrets")
    assert bundle_file == repo_root / CENTRAL_VAULT
    assert bundle_file.is_file() and bundle_file.stat().st_size > 0
    paths = tooling_secrets.yaml_key_paths(bundle_file.read_text(encoding="utf-8"))
    bad: list[str] = []
    for output in outputs:
        assert output["bundle"] == "boot-secrets"
        if tuple(output["key"].split(".")) not in paths:
            bad.append(f"{output['name']}({output['bundle']}:{output['key']})")
    assert bad == []


def test_boot_decrypt_extracts_every_manifest_output(tmp_path: Path, repo_root: Path) -> None:
    key_file = os.environ.get("SOPS_AGE_KEY_FILE", "")
    if not key_file or not os.access(key_file, os.R_OK):
        pytest.skip("no age identity: SOPS_AGE_KEY_FILE is unset or unreadable")
    for binary in ("sops", "age", "age-keygen"):
        if shutil.which(binary) is None:
            pytest.skip(f"{binary} is not installed")
    derived = run(["age-keygen", "-y", key_file])
    assert derived.returncode == 0, derived.stderr
    recipient = derived.stdout.strip()
    assert RECIPIENT.fullmatch(recipient), recipient
    bundle = tmp_path / "boot-secrets"
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env.update(
        {
            "SOPS_AGE_KEY_FILE": key_file,
            "PYTHONPATH": os.pathsep.join(
                part
                for part in (
                    str(repo_root / "units/tooling/src"),
                    str(repo_root / "units/boot-helper/src"),
                    existing_pythonpath,
                )
                if part
            ),
        }
    )
    rendered = run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "boot-secrets",
            "render",
            "--repo",
            str(repo_root),
            "--vault",
            str(repo_root / CENTRAL_VAULT),
            "--recipient",
            recipient,
            "--out",
            str(bundle),
        ],
        cwd=repo_root,
        env=env,
    )
    assert rendered.returncode == 0, rendered.stderr
    assert bundle.read_bytes().startswith(b"age-encryption.org/")

    manifest = (
        repo_root
        / "units"
        / "hosts"
        / "server"
        / "state"
        / "rootfs"
        / "usr"
        / "share"
        / "homelab"
        / "secrets.manifest"
    )
    run_dir = tmp_path / "run"
    copied = tmp_path / "secrets.manifest"
    user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    group = subprocess.run(["id", "-gn"], capture_output=True, text=True, check=True).stdout.strip()
    rows: list[str] = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        assert parts[1] == "boot-secrets", line
        parts[3] = user
        parts[4] = group
        rows.append(" ".join(parts))
    copied.write_text("\n".join(rows) + "\n", encoding="utf-8")
    env.update(
        {
            "SMORTRESS_BOOT_SECRETS": str(bundle),
            "SMORTRESS_BOOT_SECRETS_DST": str(run_dir),
            "HOMELAB_SECRETS_MANIFEST": str(copied),
            "SMORTRESS_AGE_KEY": key_file,
        }
    )
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "sops-decrypt"],
        cwd=repo_root,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    for name in ("restic-password.yaml", "r2-credentials.yaml", "notifications.yaml"):
        assert (run_dir / name).stat().st_size > 0
    env_text = (run_dir / "r2-credentials.yaml").read_text(encoding="utf-8")
    assert re.search(r"^AWS_ACCESS_KEY_ID=.+$", env_text, re.MULTILINE)
    assert re.search(r"^AWS_SECRET_ACCESS_KEY=.+$", env_text, re.MULTILINE)
    assert re.search(r"^AWS_DEFAULT_REGION=(auto|[a-z0-9-]+)$", env_text, re.MULTILINE)
    assert not re.search(r"^r2_", env_text, re.MULTILINE)
