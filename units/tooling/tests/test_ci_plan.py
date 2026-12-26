"""Behavior of the umbrella publish/check planners and the check aggregator."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
DIGEST = "sha256:" + "a" * 64
OTHER_DIGEST = "sha256:" + "b" * 64


def run_cli(
    args: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env["PYTHONPATH"] = str(SRC)
    full_env.pop("GITHUB_OUTPUT", None)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def base_overrides(*hosts: str, digest: str = DIGEST) -> list[str]:
    args: list[str] = []
    for host in hosts:
        args.extend(["--base-digest", f"{host}={digest}"])
    return args


ALL_BASE = base_overrides("server", "edge", "laptop")


def fake_skopeo(tmp_path: Path, digest: str = DIGEST) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "skopeo.log"
    script = bin_dir / "skopeo"
    script.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >>"$SKOPEO_LOG"\nprintf "%s\\n" "{digest}"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bin_dir, log


# --- publish planner ---------------------------------------------------------


def test_publish_plan_orders_base_before_derived_and_carries_inputs() -> None:
    proc = run_cli(["plan-publish", "--all", *ALL_BASE, "--json"])
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert [row["name"] for row in plan["base"]] == ["ffsclient", "github-capture", "recovery"]
    assert plan["derived"] == []
    bases = {row["name"]: row for row in plan["base"]}
    assert bases["ffsclient"]["dockerfile"] == "units/ffsclient/image/Containerfile"
    assert bases["github-capture"]["dockerfile"] == "units/github-capture/image/Containerfile"
    assert bases["recovery"]["dockerfile"] == "units/recovery/image/Containerfile"
    assert [row["image"] for row in plan["hosts"]] == ["server", "edge", "laptop"]
    assert {row["base_digest"] for row in plan["hosts"]} == {DIGEST}
    assert plan["sysext"] == [
        {"host": "laptop", "layer": "laptop-credential-apps"},
        {"host": "laptop", "layer": "laptop-desktop-runtime"},
        {"host": "laptop", "layer": "laptop-print-runtime"},
        {"host": "laptop", "layer": "laptop-session-apps"},
    ]
    assert plan["counts"] == {"base": 3, "derived": 0, "sysext": 4, "hosts": 3}


def test_publish_contract_change_rebuilds_hosts_and_app_images() -> None:
    for path in (
        ".github/workflows/publish.yml",
        "units/tooling/src/homelab/tooling/ci_plan.py",
    ):
        proc = run_cli(["plan-publish", "--path", path, *ALL_BASE, "--json"])
        assert proc.returncode == 0, (path, proc.stderr)
        plan = json.loads(proc.stdout)
        assert [row["image"] for row in plan["hosts"]] == [
            "server",
            "edge",
            "laptop",
        ], path
    app = json.loads(
        run_cli(
            ["plan-publish", "--path", ".github/workflows/publish.yml", *ALL_BASE, "--json"]
        ).stdout
    )
    assert app["counts"] == {"base": 3, "derived": 0, "sysext": 4, "hosts": 3}


def test_changed_paths_select_only_the_affected_image_and_sysext() -> None:
    base = run_cli(
        [
            "plan-publish",
            "--path",
            "units/recovery/image/Containerfile",
            *ALL_BASE,
            "--json",
        ]
    )
    assert base.returncode == 0, base.stderr
    plan = json.loads(base.stdout)
    assert [row["name"] for row in plan["base"]] == ["recovery"]
    assert plan["derived"] == []
    assert plan["sysext"] == []
    assert plan["hosts"] == []

    layer = run_cli(
        [
            "plan-publish",
            "--path",
            "units/hosts/laptop/state/sysext/layers/laptop-session-apps/manifest.toml",
            *ALL_BASE,
            "--json",
        ]
    )
    assert layer.returncode == 0, layer.stderr
    plan = json.loads(layer.stdout)
    assert plan["sysext"] == [{"host": "laptop", "layer": "laptop-session-apps"}]
    assert plan["base"] == []
    assert plan["hosts"] == []


def test_sibling_package_table_change_rebuilds_the_closure_owner() -> None:
    proc = run_cli(
        [
            "plan-publish",
            "--path",
            "units/hosts/laptop/state/sysext/layers/laptop-print-runtime/packages.txt",
            *ALL_BASE,
            "--json",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["sysext"] == [
        {"host": "laptop", "layer": "laptop-desktop-runtime"},
        {"host": "laptop", "layer": "laptop-print-runtime"},
    ]


def test_empty_affected_paths_produce_empty_valid_matrices() -> None:
    proc = run_cli(
        [
            "plan-publish",
            "--path",
            "docs/conventions.md",
            "--github-output",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    outputs = dict(line.split("=", 1) for line in proc.stdout.splitlines())
    for prefix in ("base", "derived", "sysext", "host"):
        assert outputs[f"{prefix}_count"] == "0"
        assert json.loads(outputs[f"{prefix}_matrix"]) == {"include": []}


def test_schedule_plans_only_sysext_layers() -> None:
    proc = run_cli(["plan-publish", "--schedule", "--github-output"])
    assert proc.returncode == 0, proc.stderr
    outputs = dict(line.split("=", 1) for line in proc.stdout.splitlines())
    assert outputs["base_count"] == "0"
    assert outputs["derived_count"] == "0"
    assert outputs["host_count"] == "0"
    assert outputs["sysext_count"] == "4"
    assert json.loads(outputs["sysext_matrix"]) == {
        "include": [
            {"host": "laptop", "layer": "laptop-credential-apps"},
            {"host": "laptop", "layer": "laptop-desktop-runtime"},
            {"host": "laptop", "layer": "laptop-print-runtime"},
            {"host": "laptop", "layer": "laptop-session-apps"},
        ]
    }


def test_host_digest_is_resolved_once_from_the_moving_base(tmp_path: Path) -> None:
    bin_dir, log = fake_skopeo(tmp_path)
    proc = run_cli(
        ["plan-publish", "--path", "units/hosts/server/image/Containerfile", "--json"],
        env={"PATH": f"{bin_dir}:{os.environ['PATH']}", "SKOPEO_LOG": str(log)},
    )
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["hosts"] == [{"image": "server", "base_digest": DIGEST}]
    calls = log.read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1
    assert "inspect --format {{.Digest}} docker://ghcr.io/ublue-os/ucore-minimal:stable" in calls[0]


def test_explicit_base_digest_avoids_registry_and_must_be_a_digest() -> None:
    proc = run_cli(
        [
            "plan-publish",
            "--path",
            "units/hosts/server/image/Containerfile",
            "--base-digest",
            f"server={OTHER_DIGEST}",
            "--json",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["hosts"][0]["base_digest"] == OTHER_DIGEST
    bad = run_cli(
        [
            "plan-publish",
            "--all",
            "--base-digest",
            "server=not-a-digest",
        ]
    )
    assert bad.returncode == 2
    assert "invalid base digest for server" in bad.stderr


def test_first_push_without_a_predecessor_publishes_every_artifact() -> None:
    proc = run_cli(
        [
            "plan-publish",
            "--changed",
            "0" * 40,
            "HEAD",
            *ALL_BASE,
            "--json",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["counts"] == {"base": 3, "derived": 0, "sysext": 4, "hosts": 3}


def test_publish_plan_refuses_bad_arguments() -> None:
    for args, fragment in (
        (["plan-publish"], "no selection mode"),
        (["plan-publish", "--changed", "a"], "--changed needs"),
        (["plan-publish", "--path"], "--path needs"),
        (["plan-publish", "--wat"], "unknown argument"),
    ):
        proc = run_cli(args)
        assert proc.returncode == 2, args
        assert fragment in proc.stderr


# --- check planner -----------------------------------------------------------


def write_check_inputs(
    tmp_path: Path,
    paths: list[str],
    tasks: list[str],
) -> tuple[Path, Path]:
    changed = tmp_path / "changed"
    changed.write_text("\n".join(paths) + ("\n" if paths else ""), encoding="utf-8")
    affected = tmp_path / "affected.json"
    affected.write_text(
        json.dumps({"tasks": [{"name": task} for task in tasks]}),
        encoding="utf-8",
    )
    return changed, affected


def test_check_plan_splits_machine_and_user_tasks_and_marks_lanes(tmp_path: Path) -> None:
    changed, affected = write_check_inputs(
        tmp_path,
        ["units/dotfiles/engine/src/homelab/dotfiles/cli.py"],
        ["//units/hosts/server:test", "//units/dotfiles/engine:test"],
    )
    proc = run_cli(
        [
            "plan-check",
            "--changed-file",
            str(changed),
            "--affected-json",
            str(affected),
            "--event",
            "pull_request",
            "--github-output",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    outputs = dict(line.split("=", 1) for line in proc.stdout.splitlines())
    assert outputs["user"] == "true"
    assert outputs["tofu"] == "true"
    assert outputs["tests_count"] == "1"
    assert json.loads(outputs["tests_matrix"]) == {
        "include": [{"task": "//units/hosts/server:test"}]
    }
    assert outputs["user_tests_count"] == "1"
    assert json.loads(outputs["user_tests_matrix"]) == {
        "include": [{"task": "//units/dotfiles/engine:test"}]
    }


def test_check_plan_empty_affected_and_machine_only_paths(tmp_path: Path) -> None:
    changed, affected = write_check_inputs(
        tmp_path,
        ["units/hosts/server/state/rootfs/etc/profile"],
        ["//units/hosts/server:test"],
    )
    proc = run_cli(
        [
            "plan-check",
            "--changed-file",
            str(changed),
            "--affected-json",
            str(affected),
            "--event",
            "push",
            "--github-output",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    outputs = dict(line.split("=", 1) for line in proc.stdout.splitlines())
    assert outputs["user"] == "false"
    assert outputs["tofu"] == "false"
    assert outputs["tests_count"] == "1"
    assert outputs["user_tests_count"] == "0"
    assert json.loads(outputs["user_tests_matrix"]) == {"include": []}

    empty_changed, empty_affected = write_check_inputs(tmp_path, [], [])
    empty = run_cli(
        [
            "plan-check",
            "--changed-file",
            str(empty_changed),
            "--affected-json",
            str(empty_affected),
            "--event",
            "merge_group",
            "--github-output",
        ]
    )
    assert empty.returncode == 0, empty.stderr
    outputs = dict(line.split("=", 1) for line in empty.stdout.splitlines())
    assert outputs["changed_count"] == "0"
    assert outputs["tests_count"] == "0"
    assert outputs["user_tests_count"] == "0"
    assert json.loads(outputs["tests_matrix"]) == {"include": []}
    assert outputs["user"] == "false"
    assert outputs["tofu"] == "false"


def test_check_plan_shared_workspace_and_homelab_paths_reach_the_user_lane(
    tmp_path: Path,
) -> None:
    for path in (
        "units/homelab/tests/test_scope_boundary.py",
        "units/hosts/laptop/state/dotfiles/desktop-linux/mise.desktop-linux.toml",
        "units/hosts/work/state/dotfiles/work/home/.claude/work.md",
        "mise.toml",
        "units/mise.toml",
        "units/tasks.toml",
        "units/ruff.toml",
        ".github/workflows/check.yml",
    ):
        changed, affected = write_check_inputs(tmp_path, [path], [])
        proc = run_cli(
            [
                "plan-check",
                "--changed-file",
                str(changed),
                "--affected-json",
                str(affected),
                "--event",
                "pull_request",
                "--json",
            ]
        )
        assert proc.returncode == 0, (path, proc.stderr)
        assert json.loads(proc.stdout)["user"] is True, path


def test_check_plan_refuses_unsafe_affected_task_names(tmp_path: Path) -> None:
    changed, affected = write_check_inputs(
        tmp_path,
        ["units/hosts/server/image/Containerfile"],
        ["//units/hosts/server:test; touch /tmp/pwned"],
    )
    proc = run_cli(
        [
            "plan-check",
            "--changed-file",
            str(changed),
            "--affected-json",
            str(affected),
        ]
    )
    assert proc.returncode == 2
    assert "invalid affected task name" in proc.stderr


# --- aggregator --------------------------------------------------------------


def aggregate(
    plan_result: str,
    plan_values: dict[str, str],
    results: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    args = ["aggregate-check", "--plan-result", plan_result]
    for key, value in plan_values.items():
        args.extend(["--plan-value", f"{key}={value}"])
    for key, value in results.items():
        args.extend(["--result", f"{key}={value}"])
    return run_cli(args)


def successful_results() -> dict[str, str]:
    return {
        "format": "success",
        "lint-ruff": "success",
        "ty": "success",
        "lint-shell": "success",
        "actionlint": "success",
        "action-pins": "success",
        "pr-secret-boundary": "success",
        "change-impact": "success",
        "guards": "success",
        "tests": "success",
        "user-tests": "success",
        "user-locked": "success",
        "user-apply-linux": "success",
        "tofu-plan": "success",
    }


def successful_plan_values() -> dict[str, str]:
    return {
        "tests_count": "2",
        "user_tests_count": "1",
        "user": "true",
        "tofu": "true",
    }


def test_aggregator_accepts_every_applicable_success() -> None:
    proc = aggregate("success", successful_plan_values(), successful_results())
    assert proc.returncode == 0, proc.stderr
    assert "every applicable child passed" in proc.stdout


def test_aggregator_allows_skips_only_when_plan_marks_them_inapplicable() -> None:
    plan_values = {
        "tests_count": "0",
        "user_tests_count": "0",
        "user": "false",
        "tofu": "false",
    }
    results = successful_results()
    for key in ("tests", "user-tests", "user-locked", "user-apply-linux", "tofu-plan"):
        results[key] = "skipped"
    proc = aggregate("success", plan_values, results)
    assert proc.returncode == 0, proc.stderr

    applicable = aggregate("success", successful_plan_values(), results)
    assert applicable.returncode == 1
    output = applicable.stderr
    assert "child tests was skipped although plan marked it applicable" in output
    assert "child tofu-plan was skipped although plan marked it applicable" in output

    inapplicable = successful_results()
    unexpected = aggregate("success", plan_values, inapplicable)
    assert unexpected.returncode == 1
    assert "child tests succeeded although plan marked it not applicable" in unexpected.stderr


def test_aggregator_fails_on_plan_or_child_failure_and_cancellation() -> None:
    failed_plan = aggregate("failure", successful_plan_values(), successful_results())
    assert failed_plan.returncode == 1
    assert "plan reported failure" in failed_plan.stderr

    for result in ("failure", "cancelled"):
        results = successful_results()
        results["format"] = result
        proc = aggregate("success", successful_plan_values(), results)
        assert proc.returncode == 1
        assert f"always-on child format reported {result}" in proc.stderr

        results = successful_results()
        results["tests"] = result
        proc = aggregate("success", successful_plan_values(), results)
        assert proc.returncode == 1
        assert f"child tests reported {result}" in proc.stderr


def test_aggregator_fails_an_unexpected_skip_or_missing_result() -> None:
    results = successful_results()
    results["ty"] = "skipped"
    proc = aggregate("success", successful_plan_values(), results)
    assert proc.returncode == 1
    assert "always-on child ty reported skipped" in proc.stderr

    results = successful_results()
    del results["guards"]
    missing = aggregate("success", successful_plan_values(), results)
    assert missing.returncode == 1
    assert "result missing for guards" in missing.stderr

    unknown = aggregate(
        "success",
        successful_plan_values(),
        {**successful_results(), "extra": "success"},
    )
    assert unknown.returncode == 1
    assert "unknown child result: extra" in unknown.stderr
