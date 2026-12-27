"""Hold the healthchecks account to the declaration."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from homelab.control.inventory._checks import resolve_repo
from homelab.control.inventory._tsv import tsv_rows


def _seconds(value: str) -> str | None:
    if not value:
        return None
    unit = value[-1]
    number = value[:-1]
    if unit not in {"s", "m", "h", "d"}:
        return None
    try:
        count = int(number)
    except ValueError:
        return None
    factor = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return str(count * factor)


def _tsv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _command(args: list[str]) -> int:
    repo = resolve_repo()
    api = os.environ.get("HEALTHCHECKS_URL") or "https://healthchecks.io"
    curl_bin = os.environ.get("CURL_BIN") or "curl"
    strict = False
    index = 0
    while index < len(args):
        argument = args[index]
        if argument == "--assert":
            index += 1
        elif argument == "--strict":
            strict = True
            index += 1
        elif argument == "--repo":
            if index + 1 >= len(args):
                print("--repo needs a directory", file=sys.stderr)
                return 2
            repo = Path(args[index + 1])
            index += 2
        elif argument in {"-h", "--help"}:
            print("Hold the account to the declaration.")
            print("usage: notify-sync --assert [--strict] [--repo DIR]")
            return 0
        else:
            print("usage: notify-sync --assert [--strict] [--repo DIR]", file=sys.stderr)
            return 2

    declaration = repo / "hosts/shared/notify/checks.tsv"
    problems = 0
    checks = 0

    def ok(what: str) -> None:
        nonlocal checks
        checks += 1
        print(f"ok   {what}")

    def fail(what: str, why: str) -> None:
        nonlocal checks, problems
        checks += 1
        problems += 1
        print(f"FAIL {what}: {why}")

    def note(message: str) -> None:
        print(f"note {message}")

    key = os.environ.get("HEALTHCHECKS_API_KEY", "")
    if not key:
        fail(
            "the account can be read",
            "HEALTHCHECKS_API_KEY is unset (a read-only project key)",
        )
        print(f"{checks} checks, {problems} problems")
        return 1

    live: list[tuple[str, str, str, str]] = []
    url = f"{api}/api/v3/checks/"
    try:
        descriptor, config_path = tempfile.mkstemp(prefix="notify-sync-")
        try:
            os.chmod(config_path, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(f'header = "X-Api-Key: {key}"\n')
            try:
                proc = subprocess.run(
                    [
                        curl_bin,
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--max-time",
                        "20",
                        "--config",
                        config_path,
                        url,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            except OSError:
                proc = None
        finally:
            try:
                os.unlink(config_path)
            except OSError:
                pass
    except OSError:
        proc = None

    if proc is not None and proc.returncode == 0:
        try:
            payload = json.loads(proc.stdout)
        except (json.JSONDecodeError, TypeError):
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("checks"), list):
            for entry in payload["checks"]:
                if not isinstance(entry, dict):
                    continue
                timeout = entry.get("timeout")
                period = entry.get("period") if timeout is None or timeout is False else timeout
                slug = _tsv_value(entry.get("slug"))
                name = _tsv_value(entry.get("name"))
                grace = _tsv_value(entry.get("grace"))
                live.append((slug, name, _tsv_value(period), grace))

    if not live:
        fail(
            "the account can be read",
            f"{url} returned no checks (wrong key, or the API changed)",
        )
        print(f"{checks} checks, {problems} problems")
        return 1

    live_period: dict[str, str] = {}
    live_grace: dict[str, str] = {}
    for slug, _name, period, grace in live:
        live_period[slug] = period
        live_grace[slug] = grace

    declared: set[str] = set()
    rows, error = tsv_rows(declaration, 5, 5)
    if error is not None:
        print(error, file=sys.stderr)
        fail(
            "the declaration parses",
            f"{declaration} has a row without its five columns",
        )
    for row in rows:
        name, period, grace, _delivery, _pingers = row.split("\t")
        if not name:
            continue
        declared.add(name)
        if not live_period.get(name):
            fail(
                f"{name} is in the account",
                "the declaration names it and the account does not (create it, or delete the row)",
            )
            continue
        want_period = _seconds(period) or period
        want_grace = _seconds(grace) or grace
        if live_period[name] != want_period:
            fail(
                f"{name} has its declared period",
                f"declared {period} ({want_period}s), account has {live_period[name]}s",
            )
        if live_grace[name] != want_grace:
            fail(
                f"{name} has its declared grace",
                f"declared {grace} ({want_grace}s), account has {live_grace[name]}s",
            )

    for slug, name, _period, _grace in live:
        if slug in declared:
            continue
        if strict:
            fail(
                "the account has no undeclared check",
                f"{slug} ({name}) is not in {declaration}",
            )
        else:
            note(f"{slug} ({name}) is in the account and not in {declaration}")

    if problems == 0:
        ok(f"the account matches {declaration} ({len(declared)} check(s))")
    print(f"{checks} checks, {problems} problems")
    return 0 if problems == 0 else 1


COMMANDS: dict[str, Callable[[list[str]], int]] = {"notify-sync": _command}
