"""Provider boundary, pinning, read-only scopes and credential guards for tofu state."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from homelab.control.inventory.tofu_state import code_text, state_dir, tf_files

PROVIDERS = (
    "registry.opentofu.org/cloudflare/cloudflare",
    "registry.opentofu.org/tailscale/tailscale",
)
READ_SCOPES = (
    "policy_file:read",
    "devices:core:read",
    "devices:posture_attributes:read",
    "services:read",
)


def test_state_holds_native_opentofu_config(repo_root: Path) -> None:
    state = state_dir(repo_root)
    assert state.is_dir()
    assert tf_files(state)
    assert (state / ".terraform.lock.hcl").is_file()
    assert (state / "terraform.tfvars").is_file()


def test_provider_constraints_match_the_reviewed_major_lines(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert re.search(r'version\s*=\s*"~>\s*5\.0"', code)
    assert re.search(r'version\s*=\s*"~>\s*0\.29', code)


def test_lock_file_lists_exactly_the_reviewed_providers(repo_root: Path) -> None:
    lock = (state_dir(repo_root) / ".terraform.lock.hcl").read_text(encoding="utf-8")
    locked = tuple(re.findall(r'^provider\s+"([^"]+)"', lock, re.MULTILINE))
    assert locked == PROVIDERS


def test_tailscale_provider_declares_only_read_only_plan_scopes(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert re.search(
        r"scopes\s*=\s*var\.tailscale_readonly\s*\?\s*local\.tailscale_plan_scopes\s*:\s*null",
        code,
    )
    assert re.search(r'variable\s+"tailscale_readonly"', code)
    for scope in READ_SCOPES:
        assert f'"{scope}"' in code
    assert not re.search(
        r'"(policy_file|services|devices:core|devices:posture_attributes)",',
        code,
    )


def test_no_credentials_are_authored_in_the_config(repo_root: Path) -> None:
    state = state_dir(repo_root)
    code = code_text(state)
    assert not re.search(r"^\s*(client_secret|client_id)\s*=", code, re.MULTILINE)
    assert not re.search(r'oauth_client_(id|secret)\s*=\s*"[^"]', code)
    assert not re.search(
        r'^(api_key|oauth_client_id|oauth_client_secret|identity_token)\s*=\s*"[^"]',
        code,
        re.MULTILINE,
    )

    credential_assignment = re.compile(
        r'^(oauth_client_id|oauth_client_secret|api_key|identity_token)\s*=\s*"[^"]',
        re.MULTILINE,
    )
    for path in state.rglob("*"):
        if not path.is_file() or ".terraform" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not credential_assignment.search(text), path


def test_tfvars_and_backend_carry_no_credential(repo_root: Path) -> None:
    state = state_dir(repo_root)
    tfvars = (state / "terraform.tfvars").read_text(encoding="utf-8")
    assert not re.search(r"token|secret|password", tfvars, re.IGNORECASE)

    backend = (state / "backend.tf").read_text(encoding="utf-8")
    assert re.search(r'backend\s+"s3"', backend)
    assert not re.search(r"(access_key|secret_key|token)\s*=", backend)


def test_no_token_variable_attribute_or_bearer_literal(repo_root: Path) -> None:
    code = code_text(state_dir(repo_root))
    assert not re.search(r'variable\s+"[^"]*token', code)
    assert not re.search(r"(api_token|api-key|apikey)\s*=", code)
    assert not re.search(r"Bearer [A-Za-z0-9]", code)


def test_no_tofu_state_file_is_tracked(repo_root: Path) -> None:
    result = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = result.stdout.splitlines()
    assert not [path for path in tracked if ".tfstate" in path]
