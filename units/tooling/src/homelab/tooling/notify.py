"""One sender for every pinger in this repository.

The document holds one URL per check, keyed by what the check watches, so a host
can carry a key document and still be unable to page a check it does not own.
The URL is a capability: it reaches curl through a config file on stdin and
never through argv.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

DEFAULT_DOCUMENT = "/run/homelab/secrets/notifications.yaml"
SPACE = " \t\v\f\r"


def notify_document() -> str:
    """Resolve the document path at call time, never at import time."""
    return os.environ.get("DEPLOY_PING_SECRET") or DEFAULT_DOCUMENT


def notify_url(key: str, file: str | Path | None = None) -> str | None:
    """Read one check's URL from the flat ``key: url`` document."""
    source = Path(notify_document() if file is None else file)
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    pattern = re.compile(rf"^[{SPACE}]*{re.escape(key)}[{SPACE}]*:[{SPACE}]*")
    for line in text.split("\n"):
        match = pattern.match(line)
        if match is None:
            continue
        value = line[match.end() :]
        # The edge stages this file by hand, so a trailing comment is a likely
        # typo and not a url: strip it before the value is trusted.
        value = re.sub(rf"[{SPACE}]#.*$", "", value)
        value = re.sub(rf"[{SPACE}]+$", "", value)
        if value[:1] in {"'", '"'}:
            value = value[1:]
        if value[-1:] in {"'", '"'}:
            value = value[:-1]
        return value or None
    return None


def _warn(prog: str, message: str) -> None:
    print(f"{prog}: {message}", file=sys.stderr)


def notify_ping(
    key: str,
    action: str,
    *,
    body: str | None = None,
    require: bool = False,
    document: str | None = None,
    prog: str = "homelab-tooling",
) -> int:
    """Post one check's outcome, returning 1 only when ``require`` asks for it."""
    doc = notify_document() if document is None else document
    url = notify_url(key, doc)
    if url is None:
        _warn(prog, f"no '{key}' url in {doc}; not pinging")
        return 1 if require else 0
    if action == "success":
        pass
    elif action in {"fail", "start"}:
        base = url[:-1] if url.endswith("/") else url
        url = f"{base}/{action}"
    else:
        _warn(prog, f"unknown notify action: {action}")
        return 0
    escaped = url.replace("\\", "\\\\").replace('"', '\\"')
    timeout = os.environ.get("NOTIFY_TIMEOUT") or "10"
    args = [
        "--fail",
        "--silent",
        "--show-error",
        "--max-time",
        timeout,
        "--config",
        "-",
    ]
    if body:
        try:
            readable = os.access(body, os.R_OK)
        except OSError:
            readable = False
        if readable:
            args += ["--data-binary", f"@{body}"]
        else:
            _warn(prog, f"cannot read the body at {body}; pinging without it")
    curl = os.environ.get("DEPLOY_CURL_BIN") or "curl"
    proc: subprocess.CompletedProcess[str] | None
    try:
        proc = subprocess.run(
            [curl, *args],
            input=f'url = "{escaped}"\n',
            text=True,
            stdout=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        proc = None
    # A failed ping is a lost page, not a failed job: turning it into an exit
    # status would make every caller's failure path a retry loop.
    if proc is None or proc.returncode != 0:
        _warn(prog, f"could not notify '{key}' ({action})")
        return 1 if require else 0
    return 0


def _command_notify_ping(args: list[str]) -> int:
    if args and args[0] in {"-h", "--help"}:
        print("usage: notify-ping <key> <success|fail|start> [--body FILE] [--require]")
        return 0
    if len(args) < 2:
        print(
            "usage: notify-ping <key> <success|fail|start> [--body FILE] [--require]",
            file=sys.stderr,
        )
        return 2
    key, action = args[0], args[1]
    body: str | None = None
    require = False
    index = 2
    while index < len(args):
        option = args[index]
        if option == "--body":
            if index + 1 < len(args):
                body = args[index + 1]
                index += 2
            else:
                index += 1
        elif option == "--require":
            require = True
            index += 1
        else:
            index += 1
    return notify_ping(key, action, body=body, require=require, prog="notify-ping")


COMMANDS: dict[str, Callable[[list[str]], int]] = {"notify-ping": _command_notify_ping}
