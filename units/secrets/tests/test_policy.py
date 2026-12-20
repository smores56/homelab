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
from homelab.secrets import load_index, state_dir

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
    payload = {"apps": {}, "sops": {"age": [{"recipient": r, "enc": "fake"} for r in recipients]}}
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_yaml_cipher(path: Path, recipients: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["secret: ENC[AES256_GCM,data:x]", "sops:", "    age:"]
    for recipient in recipients:
        lines += [f"        - recipient: {recipient}", "          enc: |", "            fake"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_complete_json_cipher(
    path: Path, *, with_mac: bool = True, enc: str = COMPLETE_ARMOR
) -> None:
    sops: dict[str, object] = {
        "age": [{"recipient": FIXTURE_RECIPIENT, "enc": enc}],
        "version": "3.9.4",
        "lastmodified": "2026-12-20T00:00:00Z",
    }
    if with_mac:
        sops["mac"] = "ENC[AES256_GCM,data:mac]"
    path.write_text(
        json.dumps({"secret": "ENC[AES256_GCM,data:x]", "sops": sops}), encoding="utf-8"
    )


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


# --- drift shapes ------------------------------------------------------------
ScratchRepo = Callable[[Path, str], tuple[Path, list[str]]]


def test_a_canonical_ciphertext_passes(
    tmp_path: Path,
    scratch_repo: ScratchRepo,
    tooling_cli: list[str],
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    write_json_cipher(repo / "units" / "secrets" / "state" / "a.json", recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode == 0, result.stderr


def test_a_missing_recipient_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    write_json_cipher(repo / "units" / "secrets" / "state" / "a.json", recipients[:4])
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_reordered_recipient_list_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    reordered = [recipients[1], recipients[0], *recipients[2:]]
    write_json_cipher(repo / "units" / "secrets" / "state" / "a.json", reordered)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_plaintext_ciphertext_path_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    state = repo / "units" / "secrets" / "state"
    write_json_cipher(state / "a.json", recipients)
    (state / "plain.json").write_text('{"token":"not-a-secret-fixture"}\n', encoding="utf-8")
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_an_unmatched_ciphertext_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    write_json_cipher(repo / "units" / "secrets" / "state" / "a.json", recipients)
    write_json_cipher(repo / "elsewhere.json", recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_a_materia_vault_yaml_passes(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "platform")
    write_yaml_cipher(repo / "units" / "materia" / "state" / "secrets" / "vault.yml", recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode == 0, result.stderr


def test_an_unencrypted_materia_vault_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path, "platform")
    vault = repo / "units" / "materia" / "state" / "secrets" / "vault.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text("components: {}\n", encoding="utf-8")
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


def test_the_tenant_json_profile_passes(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "apps")
    write_json_cipher(repo / "secrets" / "apps.json", recipients)
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode == 0, result.stderr


def test_the_tenant_json_profile_missing_a_recipient_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, recipients = scratch_repo(tmp_path, "apps")
    write_json_cipher(repo / "secrets" / "apps.json", recipients[:4])
    commit(repo)
    result = check_repo(tooling_cli, repo)
    assert result.returncode != 0


@pytest.mark.parametrize("profile", ["platform", "apps", "dotfiles"])
def test_rendered_config_reports_its_profile(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str], profile: str
) -> None:
    repo, _ = scratch_repo(tmp_path, profile)
    result = check_repo(tooling_cli, repo)
    assert result.returncode == 0, result.stderr
    assert f"ok   {profile}:" in result.stdout


def test_a_config_claiming_another_profile_fails(
    tmp_path: Path, scratch_repo: ScratchRepo, tooling_cli: list[str]
) -> None:
    repo, _ = scratch_repo(tmp_path, "platform")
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


# --- the tracked corpus ------------------------------------------------------
def ciphertexts(repo_root: Path) -> list[Path]:
    found: list[Path] = []
    state = state_dir(repo_root)
    for pattern in ("*.yaml", "*.yml", "*.json"):
        for path in sorted(state.glob(pattern)):
            if path.name in {"index.json", "index.bundles.json"}:
                continue
            found.append(path)
    vault_dir = repo_root / "units" / "materia" / "state" / "secrets"
    if vault_dir.exists():
        found.extend(sorted(vault_dir.glob("*.yml")))
    return found


def sops_block_problem(path: Path) -> str:
    if path.suffix == ".json":
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return "not readable as a JSON bundle"
        if not isinstance(doc, dict):
            return "not readable as a JSON bundle"
        sops = doc.get("sops")
        if not isinstance(sops, dict):
            return "no sops block"
        age = sops.get("age")
        if not isinstance(age, list) or not age:
            return "no age recipient"
        for entry in age:
            if not isinstance(entry, dict):
                return "an age entry has no recipient or armored enc"
            recipient = entry.get("recipient", "")
            enc = entry.get("enc", "")
            if (
                not isinstance(recipient, str)
                or RECIPIENT.fullmatch(recipient) is None
                or not isinstance(enc, str)
                or ARMOR.match(enc) is None
                or ARMOR_BODY.search(enc) is None
            ):
                return "an age entry has no recipient or armored enc"
        mac = sops.get("mac")
        if not isinstance(mac, str) or not mac.startswith("ENC["):
            return "no mac"
        version = sops.get("version")
        if not isinstance(version, str) or not version:
            return "no version"
        lastmodified = sops.get("lastmodified")
        if (
            not isinstance(lastmodified, str)
            or re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T", lastmodified) is None
        ):
            return "no lastmodified"
        return ""

    if path.suffix in {".yaml", ".yml"}:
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

    return "not a JSON or YAML ciphertext"


def plaintext_problem(path: Path) -> str:
    if path.suffix == ".json":
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return "not readable as a JSON bundle"
        if not isinstance(doc, dict):
            return "not readable as a JSON bundle"
        leaves: list[object] = []

        def walk(value: object) -> None:
            if isinstance(value, dict):
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
            else:
                leaves.append(value)

        for key, value in doc.items():
            if key != "sops":
                walk(value)
        if not all(isinstance(value, str) and value.startswith("ENC[") for value in leaves):
            return "a leaf outside sops is not ciphertext"
        return ""

    if path.suffix in {".yaml", ".yml"}:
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

    return "not a JSON or YAML ciphertext"


def test_complete_ciphertext_metadata_fixtures_pass(tmp_path: Path) -> None:
    json_bundle = tmp_path / "bundle.json"
    yaml_bundle = tmp_path / "secret.yaml"
    write_complete_json_cipher(json_bundle)
    write_complete_yaml_cipher(yaml_bundle)
    for path in (json_bundle, yaml_bundle):
        assert sops_block_problem(path) == ""
        assert plaintext_problem(path) == ""


def test_missing_mac_in_ciphertext_metadata_is_reported(tmp_path: Path) -> None:
    json_bundle = tmp_path / "bundle.json"
    yaml_bundle = tmp_path / "secret.yaml"
    write_complete_json_cipher(json_bundle, with_mac=False)
    write_complete_yaml_cipher(yaml_bundle, with_mac=False)
    assert sops_block_problem(json_bundle) == "no mac"
    assert sops_block_problem(yaml_bundle) == "no mac"


def test_unarmored_age_entry_is_reported(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.json"
    write_complete_json_cipher(bundle, enc="fake")
    assert sops_block_problem(bundle) == "an age entry has no recipient or armored enc"


def test_plaintext_leaf_outside_sops_is_reported(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle.json"
    bundle.write_text(
        json.dumps({"token": "not-a-secret-fixture", "sops": {}}),
        encoding="utf-8",
    )
    assert plaintext_problem(bundle) == "a leaf outside sops is not ciphertext"


def test_corpus_is_not_empty(repo_root: Path) -> None:
    assert ciphertexts(repo_root)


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


def test_every_indexed_output_resolves_in_its_bundle(repo_root: Path) -> None:
    index = load_index(repo_root)
    state = state_dir(repo_root)
    bad: list[str] = []
    for output in index.get("outputs", []):
        bundle_path = state / output["bundle"]
        if not bundle_path.exists() or bundle_path.stat().st_size == 0:
            bad.append(f"{output['name']}({output['bundle']} is missing)")
            continue
        try:
            document = json.loads(bundle_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            bad.append(f"{output['name']}({output['bundle']} is not JSON)")
            continue
        value: object = document
        for part in output["key"].split("."):
            if not isinstance(value, dict) or part not in value or value[part] is None:
                bad.append(f"{output['name']}({output['bundle']}:{output['key']})")
                break
            value = value[part]
    assert bad == []


def test_boot_decrypt_extracts_every_manifest_output(tmp_path: Path, repo_root: Path) -> None:
    key_file = os.environ.get("SOPS_AGE_KEY_FILE", "")
    if not key_file or not os.access(key_file, os.R_OK):
        pytest.skip("no age identity: SOPS_AGE_KEY_FILE is unset or unreadable")
    if shutil.which("sops") is None:
        pytest.skip("sops is not installed")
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
    src = tmp_path / "src"
    run_dir = tmp_path / "run"
    copied = tmp_path / "secrets.manifest"
    src.mkdir()
    user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    group = subprocess.run(["id", "-gn"], capture_output=True, text=True, check=True).stdout.strip()
    rows: list[str] = []
    bundles: set[str] = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 7:
            parts[3] = user
            parts[4] = group
            bundles.add(parts[1])
        else:
            parts[1] = user
            parts[2] = group
            bundles.add(parts[0])
        rows.append(" ".join(parts))
    copied.write_text("\n".join(rows) + "\n", encoding="utf-8")
    for bundle in sorted(bundles):
        shutil.copyfile(state_dir(repo_root) / bundle, src / bundle)
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env.update(
        {
            "SMORTRESS_AGE_KEY": key_file,
            "SMORTRESS_SECRETS_SRC": str(src),
            "SMORTRESS_SECRETS_DST": str(run_dir),
            "HOMELAB_SECRETS_MANIFEST": str(copied),
            "PYTHONPATH": os.pathsep.join(
                part
                for part in (str(repo_root / "units" / "tooling" / "src"), existing_pythonpath)
                if part
            ),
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
