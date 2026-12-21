"""Tailscale Serve reconciliation and CLI wrapper behavior."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


MATERIA = "units/materia/state/components"
SCRIPT = "units/materia/state/components/host-jobs/tailscale-serve.sh"
CLI = "units/materia/state/components/host-jobs/tailscale-cli.sh"
SERVICE = "units/materia/state/components/host-jobs/tailscale-serve.service"
requires_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is not installed")


FAKE_TAILSCALE = r"""
import json
import os
import sys
from pathlib import Path

log = Path(os.environ["FAKE_LOG"])
status_path = Path(os.environ["FAKE_STATUS"])
argv = sys.argv[1:]
with log.open("a", encoding="utf-8") as stream:
    stream.write(" ".join(argv) + "\n")


def load():
    try:
        return json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(data):
    status_path.write_text(json.dumps(data), encoding="utf-8")


def fail(name):
    if os.environ.get(name) == "1":
        raise SystemExit(1)


if not argv or argv[0] != "serve":
    print(f"fake tailscale: unexpected command: {' '.join(argv)}", file=sys.stderr)
    raise SystemExit(2)
args = argv[1:]
command = args[0] if args else ""
if command == "status":
    if os.environ.get("FAKE_STATUS_FAIL") == "1":
        raise SystemExit(1)
    print(status_path.read_text(encoding="utf-8"))
    raise SystemExit(0)
if command == "reset":
    save({})
    raise SystemExit(0)
if command == "clear":
    fail("FAKE_FAIL_CLEAR")
    service = args[1] if len(args) > 1 else ""
    if not service:
        print("fake tailscale: clear without a service", file=sys.stderr)
        raise SystemExit(2)
    data = load()
    services = data.setdefault("Services", {})
    for key in list(services):
        if key.rsplit(":", 1)[0] == service:
            del services[key]
    save(data)
    raise SystemExit(0)

path = None
target = None
kind = "Proxy"
port = "443"
tcp = None
service = None
for arg in args:
    if arg.startswith("--set-path="):
        path = arg.split("=", 1)[1]
    elif arg.startswith("--https="):
        port = arg.split("=", 1)[1]
    elif arg.startswith("--tcp="):
        tcp = arg.split("=", 1)[1]
    elif arg.startswith("--service="):
        service = arg.split("=", 1)[1]
    elif (
        arg.startswith("http://")
        or arg.startswith("https+insecure://")
        or arg.startswith("tcp://")
    ):
        target = arg
    elif arg.startswith("/"):
        target = arg
        kind = "Path"
    elif arg == "off":
        target = "off"

data = load()
if service:
    if os.environ.get("FAKE_FAIL_SERVICE") == "1" or os.environ.get(
        "FAKE_FAIL_SERVICE_NAME"
    ) == service:
        raise SystemExit(1)
    if not target or target == "off":
        print(f"fake tailscale: unparsed service declaration: {' '.join(argv)}", file=sys.stderr)
        raise SystemExit(2)
    services = data.setdefault("Services", {})
    services[f"{service}:{tcp or port}"] = {"Proxy": target}
    save(data)
    raise SystemExit(0)
if target == "off" and not path and not tcp:
    fail("FAKE_FAIL_OFF")
    web = data.get("Web", {})
    web.pop(f"host:{port}", None)
    save(data)
    raise SystemExit(0)
path = path or "/"
if kind == "Path":
    fail("FAKE_FAIL_PATH")
    if not Path(target).exists():
        print(f"fake tailscale: invalid path: {target}", file=sys.stderr)
        raise SystemExit(1)
    if Path(target).is_dir():
        path = path.rstrip("/") + "/"
web = data.setdefault("Web", {})
handler = web.setdefault(f"host:{port}", {"Handlers": {}})
if target == "off":
    handler["Handlers"].pop(path, None)
else:
    handler["Handlers"][path] = {kind: target}
save(data)
"""


def _setup_tools(tmp_path: Path, status: dict[str, Any]) -> dict[str, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    status_path = tmp_path / "status.json"
    status_path.write_text(json.dumps(status), encoding="utf-8")
    log = tmp_path / "log"
    log.write_text("", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    tailscale = _write_exe(
        bin_dir / "tailscale",
        f"#!{sys.executable}\n{FAKE_TAILSCALE}",
    )
    wallpapers = tmp_path / "wallpapers"
    wallpapers.mkdir(exist_ok=True)
    return {
        "status": status_path,
        "log": log,
        "tailscale": tailscale,
        "wallpapers": wallpapers,
    }


def _run(
    repo_root: Path,
    tools: dict[str, Path],
    extra_env: dict[str, str] | None = None,
    *,
    wallpapers: Path | None = None,  # type: ignore[assignment]
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(
        {
            "TAILSCALE_BIN": str(tools["tailscale"]),
            "WALLPAPERS_DIR": str(wallpapers or tools["wallpapers"]),
            "FAKE_LOG": str(tools["log"]),
            "FAKE_STATUS": str(tools["status"]),
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(repo_root / SCRIPT)],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@requires_jq
def test_core_routes_wallpaper_and_services_are_declared_last(
    repo_root: Path, tmp_path: Path
) -> None:
    tools = _setup_tools(tmp_path, {})
    completed = _run(repo_root, tools)
    assert completed.returncode == 0, completed.stderr
    state = json.loads(tools["status"].read_text(encoding="utf-8"))
    assert state["Web"]["host:443"]["Handlers"] == {
        "/": {"Proxy": "http://127.0.0.1:2283"},
        "/wallpapers/": {"Path": str(tools["wallpapers"])},
    }
    assert "host:8446" not in state["Web"]
    expected_services = {
        "svc:opds:443": "http://127.0.0.1:8083",
        "svc:immich:443": "http://127.0.0.1:2283",
        "svc:navidrome:443": "http://127.0.0.1:4533",
        "svc:assistant:443": "http://127.0.0.1:49376",
        "svc:sync:443": "http://127.0.0.1:8385",
        "svc:agent:443": "http://127.0.0.1:49374",
        "svc:dashboard:443": "http://127.0.0.1:8090",
        "svc:cache:443": "http://127.0.0.1:18080",
        "svc:agent-tools:443": "http://127.0.0.1:18015",
        "svc:access:443": "https+insecure://127.0.0.1:18020",
        "svc:access:2222": "tcp://127.0.0.1:18021",
        "svc:terminal:443": "http://127.0.0.1:8082",
    }
    assert {key: value["Proxy"] for key, value in state["Services"].items()} == expected_services
    log = tools["log"].read_text(encoding="utf-8").splitlines()
    assert log[0].startswith("serve --bg --https=443 http://127.0.0.1:2283")
    assert "serve --bg --service=svc:access --https=443 https+insecure://127.0.0.1:18020" in log
    assert "serve --bg --service=svc:access --tcp=2222 tcp://127.0.0.1:18021" in log
    assert any(f"--set-path=/wallpapers {tools['wallpapers']}" in line for line in log)
    service_lines = [index for index, line in enumerate(log) if "--service=" in line]
    assert service_lines
    assert service_lines[0] > 0
    assert "svc:terminal" in log[service_lines[-1]]
    assert "--https=443" in log[service_lines[-1]]


@requires_jq
def test_unreadable_status_still_declares_every_route(repo_root: Path, tmp_path: Path) -> None:
    tools = _setup_tools(tmp_path, {})
    completed = _run(repo_root, tools, {"FAKE_STATUS_FAIL": "1"})
    assert completed.returncode == 0, completed.stderr
    assert "could not read Serve status" in completed.stderr
    state = json.loads(tools["status"].read_text(encoding="utf-8"))
    assert "/" in state["Web"]["host:443"]["Handlers"]
    assert "/wallpapers/" in state["Web"]["host:443"]["Handlers"]
    assert "svc:terminal:443" in state["Services"]


@requires_jq
def test_stale_ports_and_services_are_pruned_once(repo_root: Path, tmp_path: Path) -> None:
    initial = {
        "Web": {
            "host:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2283"}}},
            "host:8446": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8080"}}},
            "host:10000": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8384"}}},
        },
        "Services": {
            "svc:old:443": {"Proxy": "http://127.0.0.1:1"},
            "svc:agent-ui:443": {"Proxy": "http://127.0.0.1:2"},
            "svc:immich:443": {"Proxy": "http://127.0.0.1:2283"},
            "svc:access:443": {"Proxy": "https+insecure://127.0.0.1:18020"},
            "svc:access:2222": {"Proxy": "tcp://127.0.0.1:18021"},
        },
    }
    tools = _setup_tools(tmp_path, initial)
    completed = _run(repo_root, tools)
    assert completed.returncode == 0, completed.stderr
    log = tools["log"].read_text(encoding="utf-8").splitlines()
    assert log.count("serve --https=8446 off") == 1
    assert log.count("serve --https=10000 off") == 1
    assert "serve --https=443 off" not in log
    assert log.count("serve clear svc:old") == 1
    assert log.count("serve clear svc:agent-ui") == 1
    assert "serve clear svc:immich" not in log
    assert "serve clear svc:access" not in log
    state = json.loads(tools["status"].read_text(encoding="utf-8"))
    assert "svc:old:443" not in state["Services"]
    assert "svc:agent-ui:443" not in state["Services"]
    assert "svc:immich:443" in state["Services"]
    assert state["Services"]["svc:access:443"] == {"Proxy": "https+insecure://127.0.0.1:18020"}
    assert state["Services"]["svc:access:2222"] == {"Proxy": "tcp://127.0.0.1:18021"}


@requires_jq
def test_a_refused_prune_fails_and_stops(repo_root: Path, tmp_path: Path) -> None:
    tools = _setup_tools(
        tmp_path,
        {
            "Web": {
                "host:8446": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}}},
                "host:9999": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2"}}},
            }
        },
    )
    off = _run(repo_root, tools, {"FAKE_FAIL_OFF": "1"})
    assert off.returncode != 0
    assert "could not turn off the stale route https/8446" in off.stderr
    log = tools["log"].read_text(encoding="utf-8")
    assert "serve --https=9999 off" not in log
    assert "serve clear " not in log
    assert "svc:terminal" not in log

    clear_tools = _setup_tools(
        tmp_path / "clear",
        {"Services": {"svc:old:443": {"Proxy": "http://127.0.0.1:2"}}},
    )
    clear = _run(repo_root, clear_tools, {"FAKE_FAIL_CLEAR": "1"})
    assert clear.returncode != 0
    assert "could not clear the stale Service svc:old" in clear.stderr
    assert "svc:terminal" not in clear_tools["log"].read_text(encoding="utf-8")


@requires_jq
def test_failures_keep_core_ingress_and_terminal_is_last(repo_root: Path, tmp_path: Path) -> None:
    missing = tmp_path / "missing-wallpapers"
    tools = _setup_tools(tmp_path / "missing", {})
    failed = _run(repo_root, tools, wallpapers=missing)
    assert failed.returncode != 0
    assert "is missing" in failed.stderr
    state = json.loads(tools["status"].read_text(encoding="utf-8"))
    assert state["Web"]["host:443"]["Handlers"]["/"] == {"Proxy": "http://127.0.0.1:2283"}
    assert "Services" not in state

    refused = _setup_tools(tmp_path / "refused", {})
    failed_path = _run(repo_root, refused, {"FAKE_FAIL_PATH": "1"})
    assert failed_path.returncode != 0
    state = json.loads(refused["status"].read_text(encoding="utf-8"))
    assert "/" in state["Web"]["host:443"]["Handlers"]

    terminal_tools = _setup_tools(tmp_path / "terminal", {})
    failed_terminal = _run(repo_root, terminal_tools, {"FAKE_FAIL_SERVICE_NAME": "svc:terminal"})
    assert failed_terminal.returncode != 0
    state = json.loads(terminal_tools["status"].read_text(encoding="utf-8"))
    assert "svc:terminal:443" not in state["Services"]
    assert "svc:cache:443" in state["Services"]
    log = terminal_tools["log"].read_text(encoding="utf-8").splitlines()
    assert "svc:terminal" in log[-1] or "svc:terminal" in log[-2]


def test_route_tables_match_reviewed_services_and_cli_contract(repo_root: Path) -> None:
    script = (repo_root / SCRIPT).read_text(encoding="utf-8")
    block = re.search(r"declare -A core_routes=\((.*?)\n\)", script, re.DOTALL)
    assert block
    assert re.findall(r"\[(\d+)\]=(\d+)", block.group(1)) == [("443", "2283")]
    services = re.findall(
        r"--service=(svc:[A-Za-z0-9._-]+) --https=443 "
        r"(http://127\.0\.0\.1:[0-9]+|https\+insecure://127\.0\.0\.1:18020)",
        script,
    )
    assert services == [
        ("svc:opds", "http://127.0.0.1:8083"),
        ("svc:immich", "http://127.0.0.1:2283"),
        ("svc:navidrome", "http://127.0.0.1:4533"),
        ("svc:assistant", "http://127.0.0.1:49376"),
        ("svc:sync", "http://127.0.0.1:8385"),
        ("svc:agent", "http://127.0.0.1:49374"),
        ("svc:dashboard", "http://127.0.0.1:8090"),
        ("svc:cache", "http://127.0.0.1:18080"),
        ("svc:agent-tools", "http://127.0.0.1:18015"),
        ("svc:access", "https+insecure://127.0.0.1:18020"),
        ("svc:terminal", "http://127.0.0.1:8082"),
    ]
    assert services[-1][0] == "svc:terminal"
    assert services[-2][0] == "svc:access"
    assert script.count("--service=svc:access --tcp=2222 tcp://127.0.0.1:18021") == 1
    index = re.search(r"^declared_services=\((.*)\)$", script, re.MULTILINE)
    assert index
    assert index.group(1).split() == [name for name, _ in services]
    assert script.count("--set-path=/wallpapers") == 1
    assert not re.search(r"--set-path=/wallpapers[^ ]* .*off", script)
    assert "host:443" not in script or "core_routes" in script
    assert "--service=svc:opencode" not in script
    assert "--https=443" in script
    service_unit = (repo_root / SERVICE).read_text(encoding="utf-8")
    assert re.search(r"^After=.*zfs-ready@raw-wallpapers\.service", service_unit, re.MULTILINE)
    cli = (repo_root / CLI).read_text(encoding="utf-8")
    assert 'exec /usr/bin/tailscale "$@"' in cli
    assert "podman" not in cli
    assert "#!/usr/bin/env bash" in cli


def test_tailscale_cli_wrapper_static_contract(repo_root: Path) -> None:
    script = (repo_root / CLI).read_text(encoding="utf-8")
    assert 'exec /usr/bin/tailscale "$@"' in script
    assert "#!/usr/bin/env bash" in script
    assert not re.search(
        r"podman|--entrypoint|TAILSCALE_IMAGE|--volume|--cap-drop|--security-opt|@sha256:",
        script,
    )
    serve_script = (repo_root / SCRIPT).read_text(encoding="utf-8")
    assert "TAILSCALE_BIN:-/var/lib/materia/scripts/tailscale-cli.sh" in serve_script
    service = (repo_root / SERVICE).read_text(encoding="utf-8")
    assert "ExecStart=/var/lib/materia/scripts/tailscale-serve.sh" in service
    daemon_unit = (
        repo_root / "units/hosts/server/state/systemd/tailscale-ssh-off.service"
    ).read_text(encoding="utf-8")
    exec_lines = [line for line in daemon_unit.splitlines() if line.startswith("ExecStart=")]
    assert exec_lines
    assert all(line.split("=", 1)[1].split()[0] == "/usr/bin/tailscale" for line in exec_lines)
    component = repo_root / "units/materia/state/components/host-jobs"
    for name in ("tailscale-cli.sh", "tailscale-serve.sh", "tailscale-serve.service"):
        assert (component / name).is_file()
    manifest = (component / "MANIFEST.toml").read_text(encoding="utf-8")
    assert (
        'Scripts = ["github-capture.sh", "state-snapshot.sh", "home-state-snapshot.sh", "tailscale-serve.sh", "tailscale-cli.sh"]'
        in manifest
    )
    assert 'Service = "tailscale-serve.service"' in manifest
    containerfile = (repo_root / "units/hosts/server/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert "tailscale-serve.sh" not in containerfile
    assert "tailscale-cli.sh" not in containerfile
    tmpfiles = (
        repo_root / "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf"
    ).read_text(encoding="utf-8")
    assert "tailscale-serve.service" not in tmpfiles


def test_serve_static_route_tables_and_listener_mapping(repo_root: Path) -> None:
    script = (repo_root / SCRIPT).read_text(encoding="utf-8")
    declared = re.search(r"^declared_services=\((.*)\)$", script, re.MULTILINE)
    assert declared
    names = declared.group(1).split()
    assert names == [
        "svc:opds",
        "svc:immich",
        "svc:navidrome",
        "svc:assistant",
        "svc:sync",
        "svc:agent",
        "svc:dashboard",
        "svc:cache",
        "svc:agent-tools",
        "svc:access",
        "svc:terminal",
    ]
    occurrences = re.findall(
        r"--service=(svc:[A-Za-z0-9._-]+) --https=443 "
        r"(http://127\.0\.0\.1:[0-9]+|https\+insecure://127\.0\.0\.1:18020)",
        script,
    )
    assert [name for name, _ in occurrences] == names
    service_targets = {int(target.rsplit(":", 1)[1]) for _, target in occurrences}
    assert ("svc:access", "https+insecure://127.0.0.1:18020") in occurrences
    assert "--service=svc:access --tcp=2222 tcp://127.0.0.1:18021" in script
    assert "--service=svc:opencode" not in script
    assert "--service=svc:opencode" not in names
    assert "svc:terminal" == names[-1]
    core_match = re.search(r"declare -A core_routes=\((.*?)\n\)", script, re.DOTALL)
    assert core_match
    core_targets = {
        int(target) for _, target in re.findall(r"\[(\d+)\]=(\d+)", core_match.group(1))
    }
    assert core_targets == {2283}
    assert script.count("--set-path=/wallpapers") == 1
    assert not re.search(r"--set-path=/wallpapers[^ ]* .*off", script)

    route_targets = service_targets | core_targets
    no_serve_ports = {9222}
    proxied_pairs = {8384: 8385}
    app_containers = [
        repo_root / MATERIA / path
        for path in (
            "immich/immich-server.container",
            "immich/immich-postgres.container",
            "immich/immich-valkey.container",
            "immich/immich-machine-learning.container",
            "syncthing/syncthing.container",
            "agent/agent-model.container",
            "agent/agent-local.container",
            "agent/agentgateway-agents.container",
            "agent/browser.container",
        )
    ]
    assert all(path.is_file() for path in app_containers)
    published: set[int] = set()
    for container in app_containers:
        for line in container.read_text(encoding="utf-8").splitlines():
            if line.startswith("PublishPort=127.0.0.1:"):
                published.add(int(line.split("=", 1)[1].split(":")[1]))
            if line.startswith("Environment=STGUIADDRESS=127.0.0.1:"):
                published.add(int(line.split("127.0.0.1:", 1)[1].split()[0]))
    assert published
    for port in published:
        if port in no_serve_ports:
            assert port not in route_targets, port
            continue
        front = proxied_pairs.get(port, port)
        assert front in route_targets, (port, front)
    assert core_targets <= published
    assert not (route_targets & no_serve_ports)
    assert 8384 in published
    assert 8385 in service_targets


def test_serve_static_core_routes_banner_and_status_behavior(
    repo_root: Path, tmp_path: Path
) -> None:
    tools = _setup_tools(tmp_path, {})
    completed = _run(repo_root, tools, {"FAKE_STATUS_FAIL": "1"})
    assert completed.returncode == 0, completed.stderr
    log = tools["log"].read_text(encoding="utf-8").splitlines()
    assert sum(1 for line in log if "--bg --https=" in line) >= 2
    assert all("--https=443" in line for line in log if "--bg --https=" in line)
    state = json.loads(tools["status"].read_text(encoding="utf-8"))
    assert list(state["Web"]) == ["host:443"]
    assert "svc:opencode:443" not in state.get("Services", {})
    assert state["Services"]["svc:assistant:443"]["Proxy"] == "http://127.0.0.1:49376"
    assert state["Services"]["svc:agent:443"]["Proxy"] == "http://127.0.0.1:49374"
    assert state["Services"]["svc:agent-tools:443"]["Proxy"] == "http://127.0.0.1:18015"
