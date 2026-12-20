"""Deploy, image-table, assistant and boot-verdict assertions (ported from deploy.sh)."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from .check import Context, Report

CF = "units/server/image/Containerfile"
ROOTFS = "units/server/state/rootfs"
SYSTEMD = "units/server/state/systemd"
MATERIA = "units/materia/state/components"
RUNBOOK = "units/server/runbook.md"


def _runtime_stage_dnf(text: str) -> list[str] | None:
    lines = text.splitlines()
    last = None
    for index, line in enumerate(lines):
        if re.match(r"^FROM \$\{BASE_IMAGE\}([ \t]+AS[ \t]+[A-Za-z0-9_.-]+)?[ \t]*$", line):
            last = index
    if last is None:
        return None
    return [line for line in lines[last + 1 :] if "dnf" in line]


def _runtime_installs_only_caddy(text: str) -> bool:
    dnf_lines = _runtime_stage_dnf(text)
    if dnf_lines is None:
        return False
    for line in dnf_lines:
        if not line.strip():
            continue
        if (
            "--setopt=install_weak_deps=False install caddy greenboot git-core google-noto-sans-cjk-vf-fonts;"
            in line
        ):
            continue
        if "dnf5 clean all;" in line or "rm -rf /var/cache/dnf /var/cache/libdnf5" in line:
            continue
        return False
    return True


def _state_tree_copy_sources(sources: list[str]) -> list[str]:
    prefixes = ("units/materia/state", "units/laptop/state/sysext")
    return [
        source
        for source in sources
        if any(source == prefix or source.startswith(prefix + "/") for prefix in prefixes)
    ]


def _copy_sources_exist(ctx: Context, containerfile: str) -> bool:
    content = ctx.text(containerfile)
    raw_lines = content.splitlines()
    index = 0
    sources: set[str] = set()
    while index < len(raw_lines):
        line = raw_lines[index]
        index += 1
        if not line.startswith("COPY "):
            continue
        while line.rstrip().endswith("\\"):
            line = line.rstrip()[:-1]
            if index >= len(raw_lines):
                break
            line += " " + raw_lines[index]
            index += 1
        if "--from=" in line:
            continue
        for token in re.split(r"[ \t\\]+", line[len("COPY ") :]):
            if token and token.startswith("units/"):
                sources.add(token)
    missing = [source for source in sorted(sources) if not (ctx.root / source).exists()]
    return not missing


def _quadlet_autoupdates(ctx: Context, path: str) -> bool:
    return ctx.has_line("AutoUpdate=registry", path)


def run(ctx: Context, report: Report) -> None:
    report.check(
        "the runtime stage installs only the proxy, git, boot and font packages",
        _runtime_installs_only_caddy(ctx.containerfile_text()),
    )
    base_fixture = (
        "FROM ${BASE_IMAGE} AS sudo-build\n"
        "RUN dnf install -y git\n"
        "FROM ${BASE_IMAGE} AS runtime\n"
        f"COPY {ROOTFS}/ /\n"
    )
    report.check(
        "a named final stage is still the runtime stage",
        _runtime_installs_only_caddy(base_fixture),
    )
    install_line = (
        "    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot git-core "
        "google-noto-sans-cjk-vf-fonts; \\\n"
    )
    report.check(
        "the runtime stage's four package names are accepted",
        _runtime_installs_only_caddy(base_fixture + install_line),
    )
    report.check(
        "an unlisted package name in the runtime stage is refused",
        not _runtime_installs_only_caddy(
            base_fixture
            + install_line
            + "    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot git-core "
            "google-noto-sans-cjk-vf-fonts pam; \\\n"
        ),
    )

    completed = ctx.tooling("publish-scope", "--host", "server", "--check")
    report.check(
        "the publish filters are the tree's boot contract and runtime plane",
        completed.returncode == 0,
        (completed.stdout + completed.stderr).strip(),
    )
    deploy_files = (
        "units/tooling/src/homelab/tooling/deploy_page.py",
        "units/tooling/src/homelab/tooling/notify.py",
        f"{ROOTFS}/usr/share/homelab/deploy-units.txt",
        "units/platform/state/systemd/units/image-update.service.in",
        "units/platform/state/systemd/units/image-update.timer.in",
        "units/platform/state/systemd/units/boot-counter-arm.service.in",
        "units/platform/state/systemd/units/boot-counter.service.in",
        "units/platform/state/systemd/units/boot-rw.service.in",
        "units/platform/state/systemd/units/deploy-page@.service.in",
        "units/platform/state/hosts.d/server.env",
        "units/secrets/state/boot.json",
    )
    present = [relative for relative in deploy_files if ctx.exists(relative)]
    unpublished: list[str] = [
        f"{relative}(missing)" for relative in deploy_files if not ctx.exists(relative)
    ]
    completed = ctx.tooling("publish-scope", "--host", "server", *present)
    if completed.returncode != 0:
        unpublished.append((completed.stdout + completed.stderr).strip())
    else:
        for line in completed.stdout.splitlines():
            if not line.strip():
                continue
            scope, _, path = line.partition("\t")
            if scope not in {"boot", "both"}:
                unpublished.append(path)
    report.check(
        "every file the deploy plane ships is boot contract",
        not unpublished,
        " ".join(unpublished),
    )

    for timer in ctx.glob(f"{SYSTEMD}/*.timer"):
        unit = timer.name
        report.check(
            f"image enables {unit}",
            re.search(
                rf"^[ \t]*{re.escape(unit)}([ \t]|;)",
                ctx.containerfile_text(),
                re.MULTILINE,
            )
            is not None,
        )

    serve_script = f"{MATERIA}/host-jobs/tailscale-serve.sh"
    report.check(
        "Serve declares the wallpaper library as static files",
        ctx.has('serve --bg --https=443 --set-path=/wallpapers "$wallpapers"', serve_script),
    )
    report.check(
        "the wallpaper library is the dataset mount point",
        ctx.has("WALLPAPERS_DIR:-/srv/wallpapers", serve_script),
    )
    report.check(
        "a port that left core_routes is turned off on the next run",
        ctx.has('serve --https="$port" off', serve_script),
    )
    report.check(
        "a Service that left the declarations is cleared on the next run",
        ctx.has('serve clear "$name"', serve_script),
    )
    report.check(
        "the Services reconcile reads the declared index",
        ctx.has("declared_services=(", serve_script),
    )
    report.check(
        "pruning never removes the wallpaper route",
        not ctx.has_re(serve_script, r"--set-path=/wallpapers[^ ]* .*off"),
    )
    report.check(
        "the Serve unit is ordered after the wallpapers dataset is ready",
        ctx.has_line_re(
            f"{MATERIA}/host-jobs/tailscale-serve.service",
            r"^After=.*zfs-ready@raw-wallpapers\.service",
        ),
    )

    report.check(
        "the image ships no terminal user unit files",
        all(
            not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/{unit}")
            for unit in ("zellij-main.service", "zellij-main.timer", "zellij-web.service")
        ),
    )
    report.check(
        "the image writes no terminal wants links from tmpfiles",
        not ctx.has_re(
            f"{ROOTFS}/etc/tmpfiles.d/homelab.conf",
            r"^L /etc/systemd/user/.*wants/zellij-",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the image enables no terminal unit at build time",
        not ctx.has_re(CF, r"systemctl --global enable zellij-"),
    )
    report.check(
        "the image lingers the owner so the terminal starts at boot",
        ctx.has(
            "f /var/lib/systemd/linger/smores 0644 root root -",
            f"{ROOTFS}/etc/tmpfiles.d/homelab.conf",
        ),
    )
    report.check(
        "the terminal route keeps its loopback port",
        ctx.has("--service=svc:terminal --https=443 http://127.0.0.1:8082", serve_script),
    )
    report.check(
        "the terminal has no system unit",
        not ctx.exists(f"{SYSTEMD}/zellij-web.service"),
    )

    agent_sock = f"{ROOTFS}/usr/libexec/ssh-agent-sock"
    report.check(
        "the agent socket publisher is shipped executable",
        ctx.executable(agent_sock),
    )
    report.check(
        "the agent socket publisher lives under the user runtime dir",
        ctx.has("XDG_RUNTIME_DIR", agent_sock)
        or ctx.has("XDG_RUNTIME_DIR", "units/server/src/homelab/server/ssh_agent_sock.py"),
    )
    report.check(
        "the agent socket publisher is handed the directory, not a home path",
        ctx.has_line(
            "Environment=AGENT_DIR=%h/.ssh/agent",
            f"{ROOTFS}/usr/lib/systemd/user/ssh-agent-sock.service",
        ),
    )
    report.check(
        "the agent path unit watches the directory sshd fills",
        ctx.has_line(
            "PathChanged=%h/.ssh/agent",
            f"{ROOTFS}/usr/lib/systemd/user/ssh-agent-sock.path",
        ),
    )
    report.check(
        "the agent path unit is enabled globally",
        ctx.has("systemctl --global enable ssh-agent-sock.path", CF),
    )

    for name in ctx.tooling("quadlet-images", "app-image-names").stdout.split():
        ref = ctx.tooling("quadlet-images", "app-image-ref", name).stdout.strip()
        escaped = re.escape(ref)
        pattern = rf"^[ \t]+{escaped}[ \t]+\\$"
        defined = rf"^Environment=[A-Z][A-Z0-9_]*_IMAGE={escaped}$"
        container_files = [
            *ctx.glob("units/server/state/quadlet/*.container"),
            *ctx.glob(f"{MATERIA}/*/*.container"),
        ]
        service_files = [
            *ctx.glob(f"{SYSTEMD}/*.service"),
            *ctx.glob(f"{SYSTEMD}/*.service.d/*.conf"),
            *ctx.glob(f"{MATERIA}/*/*.service"),
            *ctx.glob("units/server/state/quadlet/*.service"),
        ]
        found = any(ctx.has(f"Image={ref}", path) for path in container_files)
        if not found:
            found = any(ctx.has_line_re(path, pattern) for path in service_files)
        if not found:
            found = any(ctx.has_line_re(path, defined) for path in ctx.glob(f"{SYSTEMD}/*.service"))
        report.check(f"{name} runs its table reference", found)

    for quadlet in ctx.glob("units/server/state/quadlet/*.container"):
        relative = quadlet.relative_to(ctx.root).as_posix()
        image_lines = [
            line.removeprefix("Image=") for line in ctx.lines(relative) if line.startswith("Image=")
        ]
        ref = image_lines[0] if image_lines else ""
        if ctx.tooling("quadlet-images", "app-image-matches", ref).returncode != 0:
            report.fail(f"{relative} names a table image reference")
            continue
        report.check(
            f"{relative} re-resolves its tag",
            _quadlet_autoupdates(ctx, relative),
        )
    with tempfile.TemporaryDirectory() as fixture_dir:
        fixture = Path(fixture_dir) / "x.container"
        fixture.write_text(
            "[Container]\nImage=ghcr.io/smores56/homelab/x:latest\n",
            encoding="utf-8",
        )
        report.check(
            "a Quadlet without AutoUpdate=registry is refused",
            not _quadlet_autoupdates(ctx, str(fixture)),
        )

    template_file = f"{ROOTFS}/usr/share/homelab/agent/opencode.json"
    report.check(
        "image rootfs carries the assistant config template",
        ctx.nonempty(template_file),
    )
    template: dict[str, object] = {}
    if ctx.is_file(template_file):
        try:
            parsed = json.loads(ctx.text(template_file))
        except (ValueError, TypeError):
            parsed = {}
        template = parsed if isinstance(parsed, dict) else {}
    providers = template.get("providers", {})
    provider_map = providers if isinstance(providers, dict) else {}
    report.check(
        "the assistant template opencode.json carries no real api key",
        all(
            (
                provider.get("settings", {}).get("apiKey", "none") == "none"
                if isinstance(provider, dict)
                else False
            )
            for provider in provider_map.values()
        ),
    )
    report.check(
        "the tinyfish image builds the proxy unit wheel",
        ctx.has(
            "uv build --wheel --no-cache --out-dir /wheels units/tinyfish-proxy",
            "units/tinyfish-proxy/image/Containerfile",
        ),
    )
    report.check(
        "the tinyfish image installs the shared proxy core",
        ctx.has(
            "homelab.core.proxy_core",
            "units/tinyfish-proxy/image/Containerfile",
        ),
    )
    report.check(
        "the tinyfish proxy pins its upstream",
        ctx.has(
            'UPSTREAM_HOST = "agent.tinyfish.ai"',
            "units/tinyfish-proxy/src/homelab/tinyfish_proxy/proxy.py",
        ),
    )
    report.check(
        "the tinyfish proxy serves the MCP path only",
        ctx.has(
            'UPSTREAM_PATH = "/mcp"', "units/tinyfish-proxy/src/homelab/tinyfish_proxy/proxy.py"
        ),
    )
    report.check(
        "the tinyfish proxy's upstream is not configurable at runtime",
        not ctx.has_re(
            "units/tinyfish-proxy/src/homelab/tinyfish_proxy/proxy.py",
            r'environ\[.*(UPSTREAM|HOST)|os\.environ\.get\("TINYFISH_PROXY_UPSTREAM',
        ),
    )
    local_provider = provider_map.get("local", {})
    local_settings = local_provider.get("settings", {}) if isinstance(local_provider, dict) else {}
    report.check(
        "the assistant config names the local model container",
        local_settings.get("baseURL") == "http://agent-model:8080/v1",
    )
    mcp = template.get("mcp", {})
    mcp_servers = mcp.get("servers", {}) if isinstance(mcp, dict) else {}
    tinyfish = mcp_servers.get("tinyfish", {}) if isinstance(mcp_servers, dict) else {}
    report.check(
        "the assistant config names only the TinyFish sidecar",
        isinstance(tinyfish, dict)
        and tinyfish.get("url") == "http://tinyfish-proxy:18009/mcp"
        and isinstance(mcp_servers, dict)
        and len(mcp_servers) == 1,
    )
    report.check(
        "the opencode.json names the tinyfish proxy, not the provider",
        ctx.has("http://tinyfish-proxy:18009/mcp", template_file),
    )
    report.check(
        "the opencode.json never names the tinyfish upstream",
        ctx.lacks("agent.tinyfish.ai", template_file),
    )
    report.check(
        "the opencode.json exposes the MCP tools directly",
        isinstance(tinyfish, dict)
        and tinyfish.get("type") == "remote"
        and tinyfish.get("oauth") is False
        and tinyfish.get("codemode") is False,
    )
    key_mentioning = sorted(
        path.relative_to(ctx.root).as_posix()
        for path in [
            *ctx.glob("units/server/state/quadlet/*.container"),
            *ctx.glob(f"{MATERIA}/*/*.container"),
            *ctx.glob(f"{ROOTFS}/usr/share/homelab/agent/*.json"),
        ]
        if "tinyfish-api-key" in ctx.text(path)
    )
    report.check(
        "only the tinyfish proxy names the search key",
        key_mentioning == [f"{MATERIA}/agent/tinyfish-proxy.container"],
        " ".join(key_mentioning) or "none",
    )
    report.check(
        "the model container requires the CDI spec unit",
        ctx.has_line_re(
            f"{MATERIA}/agent/agent-model.container",
            r"^Requires=.*nvidia-cdi\.service",
        ),
    )
    report.check(
        "the model container is ordered after the CDI spec unit",
        ctx.has_line_re(
            f"{MATERIA}/agent/agent-model.container",
            r"^After=.*nvidia-cdi\.service",
        ),
    )
    report.check(
        "the CDI unit runs the documented command",
        ctx.has(
            "nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml",
            f"{SYSTEMD}/nvidia-cdi.service",
        ),
    )
    for unit in ("nvidia-cdi.service", "selinux-nvidia-map.service"):
        report.check(f"image enables {unit}", ctx.has(unit, CF))
    report.check(
        "agent config is installed read-only",
        ctx.has("0o444", "units/tooling/src/homelab/tooling/server_services.py"),
    )
    report.check(
        "image rootfs carries the hledger account mapping",
        ctx.nonempty(f"{ROOTFS}/usr/share/homelab/agent/hledger-accounts.json"),
    )
    report.check(
        "the hledger mapping is seeded once and never overwritten",
        ctx.has(
            "if not os.path.lexists(accounts_destination):",
            "units/tooling/src/homelab/tooling/server_services.py",
        ),
    )
    report.check(
        "the runtime image copies the tooling package",
        ctx.has(
            "COPY units/tooling/src/homelab/tooling/ /usr/lib/homelab/tooling-src/homelab/tooling/",
            "units/agent-runtime/image/Containerfile",
        ),
    )
    report.check(
        "the runtime image installs the seed shim",
        ctx.has(
            "for command in source-watch syncthing-hostcheck agent-config-seed; do",
            "units/agent-runtime/image/Containerfile",
        ),
    )
    report.check(
        "the seed quadlet runs the installed script",
        ctx.has(
            "Entrypoint=/usr/libexec/agent-config-seed",
            f"{MATERIA}/agent/agent-config.container",
        ),
    )
    report.check(
        "the host image ships no native Materia or sysext state tree",
        not _state_tree_copy_sources(ctx.copy_sources()),
    )
    report.check(
        "the host image keeps the data plane out of /usr/lib/data-plane",
        ctx.lacks("/usr/lib/data-plane", CF),
    )
    for unit in (
        f"{MATERIA}/agent/agent-collect-sync.service",
        f"{MATERIA}/agent/agent-collect-calendar.service",
        f"{MATERIA}/agent/agent-collect-finance.service",
        f"{MATERIA}/agent/agent-mail-stream.service",
    ):
        report.check(
            f"{unit} mounts no host copy of the tree",
            ctx.lacks("--volume /usr/lib/data-plane", unit),
        )
    report.check(
        "the runtime image installs the data-plane package",
        ctx.has(
            "units/data-plane/src/homelab/data_plane/collectors/",
            "units/agent-runtime/image/Containerfile",
        )
        and ctx.has(
            "/usr/lib/data-plane/python/homelab/data_plane/collectors/",
            "units/agent-runtime/image/Containerfile",
        ),
    )
    report.check(
        "the runtime image ships no test suite",
        not ctx.has_re(
            "units/agent-runtime/image/Containerfile",
            r"^COPY.*/tests",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "the browsing gate's proxy ships in the agent component",
        ctx.nonempty(f"{MATERIA}/agent/agent-egress-proxy.container"),
    )
    report.check(
        "Syncthing's sync port is permitted on the tailscale zone",
        ctx.has(
            '<port port="22000" protocol="tcp"/>', f"{ROOTFS}/etc/firewalld/zones/tailscale.xml"
        ),
    )
    report.check(
        "Syncthing's QUIC port is permitted on the tailscale zone",
        ctx.has(
            '<port port="22000" protocol="udp"/>', f"{ROOTFS}/etc/firewalld/zones/tailscale.xml"
        ),
    )
    zone_ports = " ".join(
        re.findall(
            r'<port port="[0-9]+" protocol="[a-z]+"/>',
            ctx.text(f"{ROOTFS}/etc/firewalld/zones/tailscale.xml"),
        )
    )
    expected_zone_ports = '<port port="22000" protocol="tcp"/> <port port="22000" protocol="udp"/>'
    report.check(
        "the tailscale zone opens only Syncthing's two ports",
        zone_ports == expected_zone_ports,
        zone_ports,
    )
    report.check("the image ships no per-uid manager drop-in", ctx.lacks("user@1001.service.d", CF))
    report.check("the image ships no per-uid slice drop-in", ctx.lacks("user-1001.slice.d", CF))
    report.check(
        "the cache quota finishes before a user manager can start",
        ctx.has_re(
            f"{SYSTEMD}/cache-quota.service",
            r"^Before=.*systemd-logind.service",
            flags=re.MULTILINE,
        ),
    )
    report.check(
        "every COPY source in the server Containerfile exists",
        _copy_sources_exist(ctx, CF),
    )
    report.check(
        "every COPY source in the edge Containerfile exists",
        _copy_sources_exist(ctx, "units/edge/image/Containerfile"),
    )
    report.check(
        "workflow actions are SHA-pinned",
        ctx.tooling("check-action-pins").returncode == 0,
    )
    report.check(
        "PR workflows hold no secrets",
        ctx.tooling("check-pr-secret-boundary").returncode == 0,
    )

    greenboot_units = f"{ROOTFS}/usr/share/homelab/greenboot-units.txt"
    deploy_units = f"{ROOTFS}/usr/share/homelab/deploy-units.txt"
    verdict_data_units = {
        "sops-decrypt.service",
        "crypttab-fix.service",
        "data-init.service",
        "zpool.service",
        "zfs-ready@state.service",
        "user-password.service",
    }
    if not ctx.is_file(greenboot_units):
        report.fail("the boot verdict has a list")
    else:
        green_lines = [
            line for line in ctx.lines(greenboot_units) if line.strip() and not line.startswith("#")
        ]
        deploy_lines = [
            line
            for line in ctx.lines(deploy_units)
            if line.strip() and not line.lstrip().startswith("#")
        ]
        report.check(
            "the required units are a subset of the deploy wait list",
            all(line in deploy_lines for line in green_lines),
        )
        difference = set(deploy_lines) - set(green_lines)
        report.check(
            "the boot counter judges no data unit and no unit that requires one",
            difference == verdict_data_units,
            " ".join(sorted(difference)),
        )
    report.check(
        "a hung PID 1 reboots",
        ctx.has(
            "RuntimeWatchdogSec=1min",
            f"{ROOTFS}/etc/systemd/system.conf.d/10-watchdog.conf",
        ),
    )
    report.check(
        "no panic reboot without a counter",
        not ctx.exists(f"{ROOTFS}/etc/sysctl.d/10-panic.conf"),
    )
