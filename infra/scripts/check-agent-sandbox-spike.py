#!/usr/bin/env python3
"""Validate the tracked agent sandbox spike report.

The report is the record the design claims read: one row per cell and host, a
recomputed aggregate per common cell, and the exact two-host summary. This
checker never trusts an aggregate row: it rebuilds it from the two per-host rows
and fails a missing, failed, unmeasured or mismatched cell. Strict mode also
requires the human decision, the eight accepted decision nodes in the state
tree, and a report committed at `origin/main` with a clean working-tree copy.

usage:
  infra/scripts/check-agent-sandbox-spike.py [--measurement] [--state DIR] [REPORT]

`--measurement` checks only the measurement cells and the summary, so task 2 can
run before the decision task records the human outcome. With no argument the
report is `docs/agent-sandbox-spike.md` and the mode is strict.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = ROOT / "docs" / "agent-sandbox-spike.md"

SMORTRESS = "smortress"
SMORESPRO = "smorespro"
OVERALL = "overall"
HOSTS = (SMORTRESS, SMORESPRO)

COMMON_CELLS = (
    "p0-choices",
    "rootless-same-store",
    "nested-multi-uid",
    "network-allow-deny",
    "loopback-ingress",
    "host-execution-negative",
    "cache-quota",
    "outer-limits",
    "capabilities",
    "selinux",
    "broker-shape",
    "agent-boundary-proof",
)
LAPTOP_CELLS = ("laptop-packages", "laptop-vpn")
CELLS = COMMON_CELLS + LAPTOP_CELLS

SUMMARY = "smortress=RECORDED smorespro=RECORDED"
METADATA_KEYS = ("decision", "follow-up", "no-mac-acceptance")
DECISIONS = (
    "assistant-data-without-runtime",
    "host-filtered-public-nat",
    "nested-runtime-not-shared-socket",
    "podman-shared-kernel-residual",
    "private-checkouts-and-brokers",
    "root-owned-system-launcher",
    "shared-chromium-not-session-boundary",
    "spike-before-production",
)

ALLOWED_STATUSES = {"PASS", "FAIL", "NOT_TESTED", "ACCEPTED_NO_MAC"}
MEASURED_STATUSES = {"PASS", "ACCEPTED_NO_MAC"}


@dataclass(frozen=True)
class Row:
    cell: str
    host: str
    status: str
    evidence: str


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def parse(text: str) -> tuple[dict[tuple[str, str], Row], dict[str, Row], list[str]]:
    """Split the report into cell rows and metadata rows.

    A line without a tab is Markdown prose and carries no result. A cell row is
    exactly `cell<TAB>host<TAB>status<TAB>evidence`; a `summary` row is exactly
    two fields. Every other tabbed line is an error, so a typo cannot hide.
    """
    rows: dict[tuple[str, str], Row] = {}
    metadata: dict[str, Row] = {}
    errors: list[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        if "\t" not in line:
            continue
        if line == "cell\thost\tstatus\tevidence":
            continue
        fields = line.split("\t")
        key = fields[0]
        if key == "summary":
            if len(fields) != 2:
                errors.append(f"line {number}: summary must be `summary<TAB>{SUMMARY}`")
                continue
            if key in metadata:
                errors.append("duplicate summary row")
                continue
            metadata[key] = Row(key, "", "", fields[1])
            continue
        if key not in CELLS and key not in METADATA_KEYS:
            errors.append(f"line {number}: unknown report row {key!r}")
            continue
        if len(fields) != 4:
            errors.append(f"line {number}: {key} row must have four tab-separated fields")
            continue
        row = Row(key, fields[1], fields[2], fields[3])
        if key in METADATA_KEYS:
            if row.host != OVERALL:
                errors.append(f"{key} row names host {row.host!r}, expected {OVERALL!r}")
                continue
            if key in metadata:
                errors.append(f"duplicate {key} row")
                continue
            metadata[key] = row
            continue
        pair = (row.cell, row.host)
        if pair in rows:
            errors.append(f"duplicate row {row.cell} {row.host}")
            continue
        rows[pair] = row
    return rows, metadata, errors


def check_rows(rows: dict[tuple[str, str], Row]) -> list[str]:
    """The rules every cell row meets in both modes."""
    errors: list[str] = []
    for (cell, host), row in sorted(rows.items()):
        if cell in COMMON_CELLS:
            if host not in (*HOSTS, OVERALL):
                errors.append(f"unexpected host {host!r} for cell {cell}")
        elif host != SMORESPRO:
            errors.append(
                f"laptop-only cell {cell} {host} has no result; only smorespro records it"
            )
        if row.status not in ALLOWED_STATUSES:
            errors.append(f"status {row.status!r} is not a spike result for {cell} {host}")
        elif row.status == "ACCEPTED_NO_MAC" and cell != "selinux":
            errors.append(f"{cell} {host}: ACCEPTED_NO_MAC is only allowed for selinux")
        evidence_error = check_evidence(cell, host, row.evidence)
        if evidence_error:
            errors.append(evidence_error)
    return errors


def check_evidence(what: str, host: str, evidence: str) -> str | None:
    where = f"{what} {host}".strip()
    if not evidence.strip():
        return f"{where}: evidence is empty"
    if evidence != evidence.strip():
        return f"{where}: evidence is not trimmed"
    return None


def expected_overall(cell: str, hosts: dict[str, Row]) -> str:
    if cell == "selinux" and any(row.status == "ACCEPTED_NO_MAC" for row in hosts.values()):
        return "ACCEPTED_NO_MAC"
    return "PASS"


def check_measurement(rows: dict[tuple[str, str], Row], metadata: dict[str, Row]) -> list[str]:
    """Every canonical cell measured, and every aggregate recomputed."""
    errors: list[str] = []
    for (cell, host), row in sorted(rows.items()):
        if row.status in {"FAIL", "NOT_TESTED"}:
            errors.append(f"{cell} {host} is {row.status}; the spike is not done")
        elif row.status not in MEASURED_STATUSES:
            errors.append(f"{cell} {host} is {row.status}; expected PASS")
    for cell in COMMON_CELLS:
        present: dict[str, Row] = {}
        for host in HOSTS:
            row = rows.get((cell, host))
            if row is None:
                errors.append(f"missing cell {cell} {host}")
            else:
                present[host] = row
        overall = rows.get((cell, OVERALL))
        if overall is None:
            errors.append(f"missing aggregate {cell} {OVERALL}")
        elif len(present) == len(HOSTS) and all(
            row.status in MEASURED_STATUSES for row in present.values()
        ):
            want = expected_overall(cell, present)
            if overall.status != want:
                errors.append(
                    f"mismatched overall {cell}: recorded {overall.status}, recomputed {want}"
                )
    for cell in LAPTOP_CELLS:
        if (cell, SMORESPRO) not in rows:
            errors.append(f"missing laptop cell {cell} {SMORESPRO}")
    summary = metadata.get("summary")
    if summary is None:
        errors.append("summary row is missing")
    elif summary.evidence != SUMMARY:
        errors.append(f"summary is {summary.evidence!r}, expected {SUMMARY!r}")
    return errors


def check_metadata(metadata: dict[str, Row], rows: dict[tuple[str, str], Row]) -> list[str]:
    """The accepted human outcome, and the conditional no-MAC acceptance."""
    errors: list[str] = []
    for key, expected in (("decision", "ACCEPTED"), ("follow-up", "RECORDED")):
        row = metadata.get(key)
        if row is None:
            errors.append(f"{key} row is missing")
            continue
        if row.status != expected:
            errors.append(f"{key} status is {row.status!r}, expected {expected!r}")
        evidence_error = check_evidence(key, OVERALL, row.evidence)
        if evidence_error:
            errors.append(evidence_error)
    no_mac = rows.get(("selinux", OVERALL))
    required = no_mac is not None and no_mac.status == "ACCEPTED_NO_MAC"
    acceptance = metadata.get("no-mac-acceptance")
    if acceptance is None:
        if required:
            errors.append("no-mac-acceptance row is missing while selinux is ACCEPTED_NO_MAC")
        return errors
    if acceptance.status != "ACCEPTED":
        errors.append(f"no-mac-acceptance status is {acceptance.status!r}, expected 'ACCEPTED'")
    evidence_error = check_evidence("no-mac-acceptance", OVERALL, acceptance.evidence)
    if evidence_error:
        errors.append(evidence_error)
    return errors


def is_state_tree(path: Path) -> bool:
    return (path / "flow.toml").is_file() and (path / "designs").is_dir()


def resolve_state(explicit: str | None, report: Path) -> tuple[Path | None, list[str]]:
    if explicit is not None:
        path = Path(explicit).expanduser().resolve()
        if is_state_tree(path):
            return path, []
        return None, [f"--state {explicit} is not a state tree (no flow.toml and designs/)"]
    candidates: list[Path] = []
    env = os.environ.get("AI_SDLC_STATE")
    if env:
        candidates.append(Path(env))
    candidates.append(Path.cwd())
    candidates.append(report.resolve().parents[1].parent / "ai-sdlc-state")
    for candidate in candidates:
        path = candidate.expanduser().resolve()
        if is_state_tree(path):
            return path, []
    return None, [
        "no state tree found (--state, $AI_SDLC_STATE, the current directory, "
        "or the estate sibling ai-sdlc-state)"
    ]


def check_decisions(state: Path) -> list[str]:
    """All eight decision nodes are accepted; a proposed or rejected node fails."""
    errors: list[str] = []
    root = state / "designs" / "agent-sandboxes" / "decisions"
    for name in DECISIONS:
        path = root / name / "state.json"
        if not path.is_file():
            errors.append(f"state decision {name} has no state.json")
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            errors.append(f"state decision {name} is not JSON: {error}")
            continue
        status = document.get("status") if isinstance(document, dict) else None
        if status != "accepted":
            errors.append(f"state decision {name} is {status!r}, expected 'accepted'")
    return errors


def report_estate(report: Path) -> tuple[Path | None, list[str]]:
    top = git(report.parent, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return None, [f"report {report} is not inside a git checkout"]
    return Path(top.stdout.strip()), []


def marker(text: str, key: str) -> tuple[str | None, list[str]]:
    """One `<key>: <40 hex>` line, the shape a commit marker must have."""
    lines = [line for line in text.splitlines() if line.startswith(f"{key}:")]
    if not lines:
        return None, [f"{key} row is missing"]
    if len(lines) > 1:
        return None, [f"duplicate {key} row"]
    value = lines[0].split(":", 1)[1].strip()
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        return None, [f"{key} is {value!r}, expected a 40-character lowercase hex commit"]
    return value, []


def check_base(text: str, report: Path) -> list[str]:
    """The pre-spike base is a real commit and the report's HEAD descends from it."""
    sha, errors = marker(text, "pre-spike-main")
    if sha is None:
        return errors
    estate, estate_errors = report_estate(report)
    if estate is None:
        return estate_errors
    if git(estate, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        return [f"pre-spike-main {sha} does not resolve in {estate}"]
    if git(estate, "merge-base", "--is-ancestor", sha, "HEAD").returncode != 0:
        return [f"pre-spike-main {sha} is not an ancestor of HEAD"]
    return []


def pr_marker(text: str) -> tuple[str | None, list[str]]:
    """The merged spike PR, recorded as `spike-pr-merge: <40 hex>` under `## PRs`."""
    heading = False
    inside = False
    values: list[str] = []
    for line in text.splitlines():
        if re.fullmatch(r"##\s+PRs\s*", line):
            heading = True
            inside = True
            continue
        if inside and line.startswith("## "):
            inside = False
        if inside and line.startswith("spike-pr-merge:"):
            values.append(line.split(":", 1)[1].strip())
    if not heading:
        return None, ["spike-pr-merge row is missing: no ## PRs heading"]
    if not values:
        return None, ["spike-pr-merge row is missing"]
    if len(values) > 1:
        return None, ["duplicate spike-pr-merge row"]
    value = values[0]
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        return None, [f"spike-pr-merge is {value!r}, expected a 40-character lowercase hex commit"]
    return value, []


def check_pr_merge(text: str, report: Path) -> list[str]:
    """The recorded spike PR is a real commit already merged into origin/main."""
    sha, errors = pr_marker(text)
    if sha is None:
        return errors
    estate, estate_errors = report_estate(report)
    if estate is None:
        return estate_errors
    if git(estate, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        return [f"spike-pr-merge {sha} does not resolve in {estate}"]
    if git(estate, "rev-parse", "--verify", "origin/main").returncode != 0:
        return [f"spike-pr-merge {sha} cannot be checked: {estate} has no origin/main"]
    if git(estate, "merge-base", "--is-ancestor", sha, "origin/main").returncode != 0:
        return [f"spike-pr-merge {sha} is not an ancestor of origin/main"]
    return []


def check_estate(report: Path) -> list[str]:
    """The report is committed at origin/main and the working-tree copy is clean."""
    estate, errors = report_estate(report)
    if estate is None:
        return errors
    try:
        relative = report.resolve().relative_to(estate.resolve())
    except ValueError:
        return [f"report {report} is outside the git checkout {estate}"]
    head = git(estate, "rev-parse", "HEAD")
    origin = git(estate, "rev-parse", "--verify", "origin/main")
    if origin.returncode != 0:
        errors.append(f"estate {estate} has no origin/main to compare HEAD with")
    elif head.returncode != 0:
        errors.append(f"estate {estate} has no HEAD to compare origin/main with")
    elif head.stdout.strip() != origin.stdout.strip():
        errors.append(
            f"estate HEAD {head.stdout.strip()[:12]} is not origin/main "
            f"{origin.stdout.strip()[:12]}"
        )
    tracked = git(estate, "ls-files", "--error-unmatch", "--", str(relative))
    if tracked.returncode != 0:
        errors.append(f"report {relative} is not tracked at HEAD")
    dirty = git(estate, "diff", "--quiet", "HEAD", "--", str(relative))
    if dirty.returncode != 0:
        errors.append(f"report {relative} has uncommitted changes")
    return errors


def validate(report: Path, measurement: bool, state_argument: str | None) -> list[str]:
    try:
        text = report.read_text(encoding="utf-8")
    except OSError as error:
        return [f"cannot read report {report}: {error}"]
    rows, metadata, errors = parse(text)
    errors += check_rows(rows)
    errors += check_measurement(rows, metadata)
    errors += check_base(text, report)
    if measurement:
        return errors
    errors += check_metadata(metadata, rows)
    state, state_errors = resolve_state(state_argument, report)
    errors += state_errors
    if state is not None:
        errors += check_decisions(state)
    errors += check_pr_merge(text, report)
    errors += check_estate(report)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--measurement",
        action="store_true",
        help="check only the measured cells and the summary (task 2)",
    )
    parser.add_argument(
        "--state",
        default=None,
        help="the state tree whose decision nodes strict mode reads",
    )
    parser.add_argument(
        "report",
        nargs="?",
        default=None,
        help=f"the tracked report (default: {DEFAULT_REPORT})",
    )
    args = parser.parse_args()

    report = Path(args.report) if args.report else DEFAULT_REPORT
    errors = validate(report, args.measurement, args.state)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        print(f"agent sandbox spike: {len(errors)} problem(s)", file=sys.stderr)
        return 1
    mode = "measurement" if args.measurement else "strict"
    print(f"ok   agent sandbox spike report: {mode} checks pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
