"""publish-inputs validates workflow inputs before the signing job exists."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"

VALID = {
    "NAME": "agent-jmap",
    "DOCKERFILE": "units/agents/agent-jmap/image/Containerfile",
    "CONTEXT": ".",
    "PIN_PREFIX": "units/agents/agent-jmap/image/Containerfile",
}


def run_inputs(
    cwd: Path = REPO, overrides: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("GITHUB_OUTPUT", None)
    env["PYTHONPATH"] = str(SRC)
    env.update(VALID)
    if overrides:
        env.update(overrides)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "publish-inputs"],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_valid_inputs_are_accepted() -> None:
    proc = run_inputs()
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == (
        "check-publish-inputs: agent-jmap from "
        "units/agents/agent-jmap/image/Containerfile (context .), pinned as "
        "units/agents/agent-jmap/image/Containerfile\n"
    )


def test_name_carrying_command_substitution_is_refused(tmp_path: Path) -> None:
    canary = tmp_path / "canary"
    proc = run_inputs(overrides={"NAME": f"$(touch {canary})"})
    assert proc.returncode == 1
    combined = proc.stdout + proc.stderr
    assert "does not match ^[a-z0-9-]+$" in combined
    assert not canary.exists()


def test_rejected_input_cannot_write_second_workflow_command() -> None:
    proc = run_inputs(overrides={"NAME": "evil\n::error::pwned"})
    assert proc.returncode == 1
    assert "evil ::error::pwned" in (proc.stdout + proc.stderr)
    assert len([line for line in proc.stdout.splitlines() if line.startswith("::error::")]) == 1
    assert not any(line.startswith("::error::") for line in proc.stderr.splitlines())


def test_name_that_is_a_path_or_shell_syntax_is_refused() -> None:
    for name in (
        "smores/runtime",
        "../images/runtime",
        "Runtime",
        "runtime$(id)",
        "runtime;id",
    ):
        proc = run_inputs(overrides={"NAME": name})
        assert proc.returncode == 1, name
        assert f"name '{name}' does not match" in (proc.stdout + proc.stderr)


def test_unset_or_empty_input_is_refused() -> None:
    env = os.environ.copy()
    env.pop("GITHUB_OUTPUT", None)
    env["PYTHONPATH"] = str(SRC)
    env.update(VALID)
    for variable in ("NAME", "DOCKERFILE", "CONTEXT", "PIN_PREFIX"):
        proc = run_inputs(overrides={variable: ""})
        assert proc.returncode == 1, variable
        assert f"{variable} is unset or empty" in (proc.stdout + proc.stderr)

        missing_env = env.copy()
        missing_env.pop(variable, None)
        missing = subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "publish-inputs"],
            cwd=REPO,
            env=missing_env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert missing.returncode == 1, variable
        assert f"{variable} is unset or empty" in (missing.stdout + missing.stderr)


def test_path_inputs_outside_the_checkout_are_refused() -> None:
    for dockerfile in (
        "/etc/passwd",
        "../units/materia/state/secrets/vault.yml",
        "units/$(id)/image/Containerfile",
    ):
        proc = run_inputs(overrides={"DOCKERFILE": dockerfile})
        assert proc.returncode == 1, dockerfile
        assert "check-publish-inputs: agent-jmap from" not in proc.stdout
    bad = run_inputs(overrides={"DOCKERFILE": "units/nosuch/image/Containerfile"})
    assert bad.returncode == 1
    assert "dockerfile 'units/nosuch/image/Containerfile' is not a file" in (
        bad.stdout + bad.stderr
    )
    bad_context = run_inputs(overrides={"CONTEXT": "no/such/context"})
    assert bad_context.returncode == 1
    assert "context 'no/such/context' is not a directory" in (
        bad_context.stdout + bad_context.stderr
    )
    # A path input is checked against the tree; a missing context still reports
    # the malformed input path before path existence.
    bad_prefix = run_inputs(overrides={"PIN_PREFIX": "../outside"})
    assert bad_prefix.returncode == 1
    assert "escapes the checkout" in (bad_prefix.stdout + bad_prefix.stderr)


def test_not_a_git_checkout_is_refused(tmp_path: Path) -> None:
    proc = run_inputs(cwd=tmp_path)
    assert proc.returncode == 2
    assert "check-publish-inputs: not a git checkout" in proc.stderr
