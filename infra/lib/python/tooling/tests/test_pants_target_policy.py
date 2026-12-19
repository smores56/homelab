from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest


def script_path() -> Path:
    candidate = Path.cwd() / "infra/scripts/check/pants-target-policy.py"
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parents[4] / "infra/scripts/check/pants-target-policy.py"


def run_policy(metadata: object):
    return subprocess.run(
        [sys.executable, str(script_path()), "--metadata-json", str(metadata)],
        capture_output=True,
        text=True,
        check=False,
    )


VALID_ENVS = [
    {"address": "//:workspace", "target_type": "experimental_workspace_environment"},
    {
        "address": "//:remote_hermetic",
        "target_type": "remote_environment",
        "fallback_environment": "__local__",
    },
]
VALID_TARGET = {
    "address": "tests:bats-demo",
    "target_type": "test_shell_command",
    "environment": "workspace",
    "cache_scope": "session",
}


def write_metadata(tmp_path, payload) -> Path:
    path = tmp_path / "metadata.json"
    if isinstance(payload, list):
        payload = {"targets": payload}
    path.write_text(json.dumps(payload))
    return path


@pytest.mark.parametrize(
    "name,payload",
    [
        ("default_hermetic", [{"address": "tests:bats-demo", "target_type": "test_shell_command"}]),
        (
            "local_hermetic",
            [
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "__local__",
                }
            ],
        ),
        (
            "remote_hermetic",
            [
                *VALID_ENVS,
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "remote_hermetic",
                },
            ],
        ),
        ("workspace_session", [*VALID_ENVS, VALID_TARGET]),
        ("python_test_workspace", [*VALID_ENVS, {**VALID_TARGET, "target_type": "python_test"}]),
        (
            "python_test_hermetic",
            [*VALID_ENVS, {"address": "apps:py", "target_type": "python_test"}],
        ),
        ("only_environments", VALID_ENVS),
    ],
)
def test_valid_targets_pass(tmp_path, name, payload):
    del name
    result = run_policy(write_metadata(tmp_path, payload))
    assert result.returncode == 0, result.stderr
    assert "targets pass" in result.stdout


@pytest.mark.parametrize(
    "name,payload,fragment",
    [
        (
            "workspace_missing_scope",
            [
                *VALID_ENVS,
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "workspace",
                },
            ],
            'cache_scope="session"',
        ),
        (
            "workspace_wrong_scope",
            [*VALID_ENVS, {**VALID_TARGET, "cache_scope": "per_process"}],
            'cache_scope="session"',
        ),
        (
            "session_missing_environment",
            [
                *VALID_ENVS,
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "cache_scope": "session",
                },
            ],
            'environment="workspace"',
        ),
        (
            "session_local_environment",
            [
                *VALID_ENVS,
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "__local__",
                    "cache_scope": "session",
                },
            ],
            'environment="workspace"',
        ),
        (
            "session_remote_environment",
            [
                *VALID_ENVS,
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "remote_hermetic",
                    "cache_scope": "session",
                },
            ],
            'environment="workspace"',
        ),
        (
            "custom_environment",
            {
                "targets": [
                    {
                        "address": "tests:bats-demo",
                        "target_type": "test_shell_command",
                        "environment": "custom",
                    }
                ]
            },
            "unsupported environment",
        ),
        (
            "python_custom_environment",
            {
                "targets": [
                    {"address": "apps:py", "target_type": "python_test", "environment": "other"}
                ]
            },
            "unsupported environment",
        ),
        (
            "remote_environment_missing",
            [
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "remote_hermetic",
                }
            ],
            "remote_hermetic requires",
        ),
        (
            "remote_environment_wrong_type",
            [
                {
                    "address": "//:remote_hermetic",
                    "target_type": "local_environment",
                    "fallback_environment": "__local__",
                },
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "remote_hermetic",
                },
            ],
            "remote_environment",
        ),
        (
            "remote_environment_no_local_fallback",
            [
                {
                    "address": "//:remote_hermetic",
                    "target_type": "remote_environment",
                    "fallback_environment": "other",
                },
                {
                    "address": "tests:bats-demo",
                    "target_type": "test_shell_command",
                    "environment": "remote_hermetic",
                },
            ],
            'fallback_environment="__local__"',
        ),
        (
            "hermetic_cache_scope_other",
            {
                "targets": [
                    {
                        "address": "tests:bats-demo",
                        "target_type": "test_shell_command",
                        "cache_scope": "per_process",
                    }
                ]
            },
            "unsupported cache_scope",
        ),
        (
            "multiple_errors_are_reported",
            [
                {
                    "address": "tests:a",
                    "target_type": "test_shell_command",
                    "environment": "workspace",
                },
                {
                    "address": "tests:b",
                    "target_type": "test_shell_command",
                    "environment": "custom",
                },
            ],
            "pants-target-policy:",
        ),
    ],
)
def test_invalid_targets_fail(tmp_path, name, payload, fragment):
    del name
    result = run_policy(write_metadata(tmp_path, payload))
    assert result.returncode != 0
    assert fragment in result.stderr


def test_address_keyed_metadata_is_accepted(tmp_path):
    path = tmp_path / "metadata.json"
    path.write_text(
        json.dumps(
            {
                "tests:bats-demo": {
                    "target_type": "test_shell_command",
                    "environment": "workspace",
                    "cache_scope": "session",
                }
            }
        )
    )
    assert run_policy(path).returncode == 0
