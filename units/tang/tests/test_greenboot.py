"""The real greenboot runner with tang's assertion and stubbed probes."""

from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class GreenbootEnv:
    env: dict[str, str]
    keys: Path
    expected: Path
    log: Path


def _write_stub(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def greenboot_env(repo_root: Path, tmp_path: Path) -> GreenbootEnv:
    bin_dir = tmp_path / "bin"
    root = tmp_path / "greenboot-root"
    keys = root / "keys"
    bin_dir.mkdir()
    keys.mkdir(parents=True)
    _write_stub(
        bin_dir / "curl",
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >>"$STUB_LOG"\nexit "${STUB_CURL_EXIT:-0}"\n',
    )
    _write_stub(
        bin_dir / "tang-show-keys",
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' \"${STUB_TANG_KEYS:-}\"\n"
        'exit "${STUB_TANG_EXIT:-0}"\n',
    )
    log = tmp_path / "probes"
    log.write_text("", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["STUB_LOG"] = str(log)
    env["GREENBOOT_ASSERTIONS_DIR"] = str(
        repo_root / "units/platform/state/greenboot/assertions.d/tang"
    )
    env["GREENBOOT_TANG_BUDGET"] = "0"
    env["GREENBOOT_TANG_KEYS_DIR"] = str(keys)
    env["GREENBOOT_TANG_EXPECTED"] = str(root / "expected-thumbprint")
    return GreenbootEnv(env=env, keys=keys, expected=root / "expected-thumbprint", log=log)


def _run_runner(
    repo_root: Path, env: dict[str, str], **overrides: str
) -> subprocess.CompletedProcess[str]:
    full_env = env.copy()
    full_env.update(overrides)
    return subprocess.run(
        ["bash", str(repo_root / "units/platform/state/greenboot/required.d/10-health.sh")],
        env=full_env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_greenboot_passes_a_fresh_host_with_no_key_staged(
    repo_root: Path, greenboot_env: GreenbootEnv
) -> None:
    proc = _run_runner(repo_root, greenboot_env.env)
    assert proc.returncode == 0, proc.stderr
    assert "10-tang-health: no keys staged yet" in proc.stderr
    assert greenboot_env.log.read_text(encoding="utf-8") == ""


def test_greenboot_passes_when_the_advert_carries_the_staged_thumbprint(
    repo_root: Path, greenboot_env: GreenbootEnv
) -> None:
    thp = "fixture-thumbprint"
    (greenboot_env.keys / f"{thp}.jwk").touch()
    greenboot_env.expected.write_text(f"{thp}\n", encoding="utf-8")
    proc = _run_runner(repo_root, greenboot_env.env, STUB_TANG_KEYS=thp)
    assert proc.returncode == 0, proc.stderr
    assert "10-tang-health: advert answers" in proc.stderr


def test_greenboot_fails_a_keyed_host_with_no_staged_thumbprint(
    repo_root: Path, greenboot_env: GreenbootEnv
) -> None:
    (greenboot_env.keys / "any.jwk").touch()
    proc = _run_runner(repo_root, greenboot_env.env, STUB_TANG_KEYS="any")
    assert proc.returncode != 0
    assert "expected" in proc.stderr
    assert "expected-thumbprint is empty or missing" in proc.stderr


def test_greenboot_fails_a_keyed_host_whose_advert_does_not_answer(
    repo_root: Path, greenboot_env: GreenbootEnv
) -> None:
    (greenboot_env.keys / "any.jwk").touch()
    greenboot_env.expected.write_text("any\n", encoding="utf-8")
    proc = _run_runner(
        repo_root,
        greenboot_env.env,
        STUB_TANG_KEYS="any",
        STUB_CURL_EXIT="22",
    )
    assert proc.returncode != 0
    assert "10-tang-health: advert: did not answer on 7654" in proc.stderr


def test_greenboot_fails_an_advert_that_lacks_the_staged_thumbprint(
    repo_root: Path, greenboot_env: GreenbootEnv
) -> None:
    thp = "fixture-thumbprint"
    (greenboot_env.keys / f"{thp}.jwk").touch()
    greenboot_env.expected.write_text("other-thumbprint\n", encoding="utf-8")
    proc = _run_runner(repo_root, greenboot_env.env, STUB_TANG_KEYS=thp)
    assert proc.returncode != 0
    assert "does not carry the staged thumbprint other-thumbprint" in proc.stderr


def test_greenboot_assertion_is_data_the_shared_runner_can_call(repo_root: Path) -> None:
    assertion = (
        repo_root / "units/platform/state/greenboot/assertions.d/tang/10-health.sh"
    ).read_text()
    assert "assertions()" in assertion
    assert "check_name=" in assertion
    assert "budget=" in assertion
