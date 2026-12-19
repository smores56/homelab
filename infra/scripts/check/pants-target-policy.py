#!/usr/bin/env python3
"""Enforce the hermetic/workspace boundary for Pants test targets.

A test target runs either in the default Pants sandbox (omitted environment or
`__local__`) or in a remote environment whose local fallback is that sandbox
(`remote_hermetic`, defined as a `remote_environment` with
`fallback_environment="__local__"`). LIVE_STATE suites opt out explicitly with
`environment = "workspace"` and `cache_scope = "session"`: the workspace
environment is the checkout, and a session scope keeps its results local to one
Pants invocation.

Usage:
  infra/scripts/check/pants-target-policy.py [--root DIR]
  infra/scripts/check/pants-target-policy.py --metadata-json FILE
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

TEST_TYPES = ("python_test", "test_shell_command")
REMOTE_ENV = "//:remote_hermetic"
WORKSPACE_ENV = "//:workspace"


def target_records(raw: object) -> list[dict[str, object]]:
    """Accept Pants peek's list or address-keyed mapping, plus a test seam."""
    if isinstance(raw, dict) and "targets" in raw:
        raw = raw["targets"]
    records: list[dict[str, object]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                records.append(item)
        return records
    if isinstance(raw, dict):
        for address, value in raw.items():
            if isinstance(value, dict):
                item = dict(value)
                item.setdefault("address", address)
                records.append(item)
        return records
    raise ValueError("metadata JSON must be a list or address-keyed object")


def load_metadata(root: Path, metadata_json: Path | None) -> list[dict[str, object]]:
    if metadata_json is not None:
        return target_records(json.loads(metadata_json.read_text()))
    listed = subprocess.run(
        [
            "pants",
            "list",
            "--filter-target-type=" + ",".join(TEST_TYPES),
            "::",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if listed.returncode != 0:
        print(listed.stderr.strip() or listed.stdout.strip(), file=sys.stderr)
        raise SystemExit(1)
    specs = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    specs.extend([WORKSPACE_ENV, REMOTE_ENV])
    peeked = subprocess.run(
        ["pants", "peek", "--exclude-defaults", *specs],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if peeked.returncode != 0:
        print(peeked.stderr.strip() or peeked.stdout.strip(), file=sys.stderr)
        raise SystemExit(1)
    text = peeked.stdout.strip()
    if not text:
        return []
    start = text.find("[")
    if start < 0:
        start = text.find("{")
    return target_records(json.loads(text[start:]))


def check_policy(records: list[dict[str, object]]) -> tuple[int, list[str]]:
    by_address = {
        str(record.get("address", "")): record
        for record in records
        if isinstance(record.get("address"), str)
    }
    remote_definition = by_address.get(REMOTE_ENV)
    remote_ok = (
        isinstance(remote_definition, dict)
        and remote_definition.get("target_type") == "remote_environment"
        and remote_definition.get("fallback_environment") == "__local__"
    )
    errors: list[str] = []
    checked = 0
    for address, target in sorted(by_address.items()):
        if target.get("target_type") not in TEST_TYPES:
            continue
        checked += 1
        environment = target.get("environment")
        cache_scope = target.get("cache_scope")
        if environment == "workspace" or cache_scope == "session":
            if environment != "workspace":
                errors.append(
                    f'{address}: cache_scope="session" requires explicit '
                    'environment="workspace" (missing explicit environment="workspace")'
                )
            elif cache_scope != "session":
                errors.append(
                    f'{address}: workspace target is missing explicit cache_scope="session"'
                )
            continue
        if cache_scope is not None and cache_scope != "session":
            errors.append(
                f"{address}: unsupported cache_scope={cache_scope!r} for a hermetic target"
            )
            continue
        if environment in (None, "__local__"):
            continue
        if environment == "remote_hermetic":
            if not remote_ok:
                errors.append(
                    f"{address}: remote_hermetic requires {REMOTE_ENV} to be a "
                    'remote_environment with fallback_environment="__local__"'
                )
            continue
        errors.append(
            f"{address}: unsupported environment={environment!r}; hermetic targets "
            "must use the default sandbox, remote_hermetic with a local sandbox "
            'fallback, or explicit environment="workspace" plus cache_scope="session"'
        )
    return checked, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--metadata-json", type=Path)
    args = parser.parse_args()
    records = load_metadata(args.root.resolve(), args.metadata_json)
    checked, errors = check_policy(records)
    if errors:
        for error in errors:
            print(f"pants-target-policy: {error}", file=sys.stderr)
        return 1
    print(f"pants-target-policy: {checked} targets pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
