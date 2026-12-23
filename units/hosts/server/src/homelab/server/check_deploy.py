"""Deploy, image-table, assistant and boot-verdict assertions (ported from deploy.sh)."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from .check import Context, Report

CF = "units/hosts/server/image/Containerfile"
ROOTFS = "units/hosts/server/state/rootfs"
SYSTEMD = "units/hosts/server/state/systemd"
MATERIA = "units/materia/state/components"
RUNBOOK = "units/hosts/server/runbook.md"
GATEWAY_DOC_FILES = (
    "units/hosts/server/runbook.md",
    "docs/secrets.md",
    "docs/agent-data-plane.md",
    "docs/conventions.md",
    "units/materia/README.md",
    "units/recovery/README.md",
    "units/agents/agent-jmap/README.md",
    "units/agents/agent-egress/README.md",
    "units/agents/assistant/README.md",
)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD)\b")
STALE_LIVE_RE = re.compile(r"tinyfish-proxy|(?<!unit:)agent-media|18009|18010")


def _missing(text: str, needles: tuple[str, ...]) -> list[str]:
    return [needle for needle in needles if needle not in text]


def _docs_with_placeholders(texts: dict[str, str]) -> list[str]:
    return sorted(path for path, text in texts.items() if PLACEHOLDER_RE.search(text))


def _docs_with_stale_live_commands(texts: dict[str, str]) -> list[str]:
    return sorted(path for path, text in texts.items() if STALE_LIVE_RE.search(text))


def _runtime_stage_dnf(text: str) -> list[str] | None:
    lines = text.splitlines()
    last = None
    for index, line in enumerate(lines):
        if re.match(r"^FROM \$\{BASE_IMAGE\}([ \t]+AS[ \t]+[A-Za-z0-9_.-]+)?[ \t]*$", line):
            last = index
    if last is None:
        return None
    return [line for line in lines[last + 1 :] if "dnf" in line]


def _runtime_installs_only_greenboot(text: str) -> bool:
    dnf_lines = _runtime_stage_dnf(text)
    if dnf_lines is None:
        return False
    for line in dnf_lines:
        if not line.strip():
            continue
        if re.fullmatch(
            r"(?:RUN[ \t]+)?--mount=type=cache,target=/var/cache/(?:dnf|libdnf5),sharing=locked[ \t]*\\?[ \t]*",
            line.strip(),
        ):
            continue
        if "--setopt=install_weak_deps=False install greenboot;" in line:
            continue
        if "dnf5 clean all;" in line or "rm -rf /var/cache/dnf /var/cache/libdnf5" in line:
            continue
        return False
    return True


def _state_tree_copy_sources(sources: list[str]) -> list[str]:
    prefixes = ("units/materia/state", "units/hosts/laptop/state/sysext")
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
        "the runtime stage installs only the boot package",
        _runtime_installs_only_greenboot(ctx.containerfile_text()),
    )
    base_fixture = (
        "FROM ${BASE_IMAGE} AS sudo-build\n"
        "RUN dnf install -y git\n"
        "FROM ${BASE_IMAGE} AS runtime\n"
        f"COPY {ROOTFS}/ /\n"
    )
    report.check(
        "a named final stage is still the runtime stage",
        _runtime_installs_only_greenboot(base_fixture),
    )
    install_line = "    dnf5 -y --setopt=install_weak_deps=False install greenboot; \\\n"
    report.check(
        "the runtime stage's greenboot package is accepted",
        _runtime_installs_only_greenboot(base_fixture + install_line),
    )
    report.check(
        "an unlisted package name in the runtime stage is refused",
        not _runtime_installs_only_greenboot(
            base_fixture
            + install_line
            + "    dnf5 -y --setopt=install_weak_deps=False install greenboot pam; \\\n"
        ),
    )
    report.check(
        "a removed host package in the runtime stage is refused",
        not _runtime_installs_only_greenboot(
            base_fixture + "    dnf5 -y --setopt=install_weak_deps=False install caddy greenboot "
            "git-core google-noto-sans-cjk-vf-fonts; \\\n"
        ),
    )

    completed = ctx.tooling("publish-scope", "--host", "server", "--check")
    report.check(
        "the publish filters are the tree's boot contract and runtime plane",
        completed.returncode == 0,
        (completed.stdout + completed.stderr).strip(),
    )
    deploy_files = (
        "units/platform/state/modules/boot-helper-runtime/scripts/deploy-page",
        "units/boot-helper/src/homelab/boot_helper/notify.py",
        f"{ROOTFS}/usr/share/homelab/deploy-units.txt",
        "units/platform/state/systemd/units/image-update.service.in",
        "units/platform/state/systemd/units/image-update.timer.in",
        "units/platform/state/systemd/units/boot-counter-arm.service.in",
        "units/platform/state/systemd/units/boot-counter.service.in",
        "units/platform/state/systemd/units/boot-rw.service.in",
        "units/platform/state/systemd/units/deploy-page@.service.in",
        "units/platform/state/hosts.d/server.env",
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
        "Serve declares the wallpaper library as its own Service",
        ctx.has(
            "serve --bg --service=svc:wallpapers --https=443 http://127.0.0.1:8485",
            serve_script,
        ),
    )
    report.check(
        "the wallpaper container serves the dataset read-only on loopback",
        ctx.has(
            "Volume=/srv/wallpapers:/raw/wallpapers:ro,z",
            f"{MATERIA}/wallpapers/wallpapers.container",
        ),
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
        "the retired host wallpaper route is gone",
        "set-path=/wallpapers" not in ctx.text(serve_script),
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
        "the terminal Service is no longer advertised",
        "--service=svc:terminal" not in ctx.text(serve_script),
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
        or ctx.has(
            "XDG_RUNTIME_DIR", "units/boot-helper/src/homelab/boot_helper/ssh_agent_sock.py"
        ),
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
            *ctx.glob("units/hosts/server/state/quadlet/*.container"),
            *ctx.glob(f"{MATERIA}/*/*.container"),
        ]
        service_files = [
            *ctx.glob(f"{SYSTEMD}/*.service"),
            *ctx.glob(f"{SYSTEMD}/*.service.d/*.conf"),
            *ctx.glob(f"{MATERIA}/*/*.service"),
            *ctx.glob("units/hosts/server/state/quadlet/*.service"),
        ]
        found = any(ctx.has(f"Image={ref}", path) for path in container_files)
        if not found:
            found = any(ctx.has_line_re(path, pattern) for path in service_files)
        if not found:
            found = any(ctx.has_line_re(path, defined) for path in ctx.glob(f"{SYSTEMD}/*.service"))
        report.check(f"{name} runs its table reference", found)

    for quadlet in ctx.glob("units/hosts/server/state/quadlet/*.container"):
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

    template_file = f"{MATERIA}/agent/templates/opencode.json"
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
        "the agent-egress image keeps the shared proxy core import",
        ctx.has("homelab.core.proxy_core", "units/agents/agent-egress/image/Containerfile"),
    )
    local_provider = provider_map.get("local", {})
    local_settings = local_provider.get("settings", {}) if isinstance(local_provider, dict) else {}
    report.check(
        "the assistant config names the local model container",
        local_settings.get("baseURL") == "http://agent-model:8080/v1",
    )
    mcp = template.get("mcp", {})
    mcp_servers = mcp.get("servers", {}) if isinstance(mcp, dict) else {}
    gateway = mcp_servers.get("gateway", {}) if isinstance(mcp_servers, dict) else {}
    report.check(
        "the assistant config names only the gateway broker remote MCP server",
        isinstance(gateway, dict)
        and gateway.get("url") == "http://10.89.75.2:18011/mcp"
        and gateway.get("type") == "remote"
        and gateway.get("oauth") is False
        and gateway.get("codemode") is False
        and isinstance(mcp_servers, dict)
        and sorted(mcp_servers) == ["gateway"],
    )
    report.check(
        "the assistant template enables built-in TinyFish websearch",
        template.get("websearch") == {"provider": "tinyfish"}
        and ctx.lacks("agent.tinyfish.ai", template_file),
    )
    template_policies = template.get("policies", [])
    template_policy_list = (
        [entry for entry in template_policies if isinstance(entry, dict)]
        if isinstance(template_policies, list)
        else []
    )
    report.check(
        "the assistant template allows only local provider and gateway MCP with direct web denies",
        any(
            entry.get("action") == "provider.use"
            and entry.get("resource") == "*"
            and entry.get("effect") == "deny"
            for entry in template_policy_list
        )
        and any(
            entry.get("action") == "provider.use"
            and entry.get("resource") == "local"
            and entry.get("effect") == "allow"
            for entry in template_policy_list
        )
        and any(
            entry.get("action") == "mcp.use"
            and entry.get("resource") == "gateway"
            and entry.get("effect") == "allow"
            for entry in template_policy_list
        )
        and not any(
            entry.get("action") == "mcp.use" and entry.get("resource") == "tinyfish"
            for entry in template_policy_list
        )
        and not any(
            entry.get("action") == "tool.use"
            and entry.get("resource") in ("tinyfish_fetch_content", "websearch:*")
            for entry in template_policy_list
        )
        and any(
            entry.get("action") == "tool.use"
            and entry.get("resource") == "webfetch:*"
            and entry.get("effect") == "deny"
            for entry in template_policy_list
        ),
    )
    key_mentioning = sorted(
        path.relative_to(ctx.root).as_posix()
        for path in [
            *ctx.glob("units/hosts/server/state/quadlet/*.container"),
            *ctx.glob(f"{MATERIA}/*/*.container"),
            *ctx.glob(f"{MATERIA}/agent/templates/*.json"),
        ]
        if "agent-tinyfish-api-key" in ctx.text(path)
    )
    report.check(
        "the assistant and agent broker containers name the search key, not the seed or templates",
        key_mentioning
        == [
            f"{MATERIA}/agent/agent-local.container",
            f"{MATERIA}/agent/agentgateway-agents.container",
        ],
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
        ctx.has("0o444", "units/boot-helper/src/homelab/boot_helper/server_services.py"),
    )
    report.check(
        "image rootfs carries the hledger account mapping",
        ctx.nonempty(f"{MATERIA}/agent/templates/hledger-accounts.json"),
    )
    report.check(
        "the hledger mapping is seeded once and never overwritten",
        ctx.has(
            "if not os.path.lexists(accounts_destination):",
            "units/boot-helper/src/homelab/boot_helper/server_services.py",
        ),
    )
    report.check(
        "the runtime image copies the tooling package",
        ctx.has(
            "COPY units/tooling/src/homelab/tooling/ /usr/lib/homelab/tooling-src/homelab/tooling/",
            "units/agents/agent-runtime/image/Containerfile",
        ),
    )
    report.check(
        "the runtime image installs the seed shim",
        ctx.has(
            "for command in source-watch syncthing-hostcheck agent-config-seed; do",
            "units/agents/agent-runtime/image/Containerfile",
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
            "units/agents/data-plane/src/homelab/data_plane/collectors/",
            "units/agents/agent-runtime/image/Containerfile",
        )
        and ctx.has(
            "/usr/lib/data-plane/python/homelab/data_plane/collectors/",
            "units/agents/agent-runtime/image/Containerfile",
        ),
    )
    report.check(
        "the runtime image ships no test suite",
        not ctx.has_re(
            "units/agents/agent-runtime/image/Containerfile",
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
        _copy_sources_exist(ctx, "units/hosts/edge/image/Containerfile"),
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

    runbook = ctx.text(RUNBOOK)
    preflight_needles = (
        '.transports.docker["cr.agentgateway.dev/agentgateway"][0].type == "insecureAcceptAnything"',
        "sudo podman network ls",
        "sudo podman network inspect --format",
        "10.89.75.0/24",
        "10.89.78.0/24",
        "10.89.76.0/24",
        "10.89.77.0/24",
        "10.89.79.0/24",
        "10.89.80.0/24",
        "publish.yml",
    )
    missing_preflight = _missing(runbook, preflight_needles)
    report.check(
        "the runbook preflights the gateway policy entry and dedicated subnets",
        not missing_preflight,
        " ".join(missing_preflight),
    )
    report.check(
        "the runbook names the four images the publish workflow builds",
        "Only the four images this repository" in runbook and "Only the five images" not in runbook,
    )
    report.check(
        "the runbook starts the gateway, proxy, adapter, model and assistant in order",
        "sudo systemctl start agentgateway.service\n"
        "sudo systemctl start agentgateway-egress.service\n"
        "sudo systemctl start agent-jmap.service\n"
        "sudo systemctl start agent-model.service\n"
        "sudo systemctl start agent-config.service\n"
        "sudo systemctl start agent-local.service" in runbook,
    )
    report.check(
        "the runbook starts the agent-tools bridges, egress adapter and broker in order",
        "sudo systemctl start agent-tools-network.service agent-tools-egress-network.service\n"
        "sudo systemctl start agentgateway-agents-egress.service\n"
        "sudo systemctl start agentgateway-agents.service" in runbook,
    )
    gateway_runbook_needles = (
        "10.89.75.2:18011",
        "10.89.78.2:18012",
        "10.89.77.3:18013",
        "ss -ltnH",
        "nsenter -t",
        "cat /proc/net/route",
        "cat /proc/net/ipv6_route",
        "no_default_route",
        "agent-egress.network",
        "agent-proxy.network",
        "systemd-agent-gateway 10.89.75.2",
        "systemd-agent-proxy 10.89.78.2",
        "systemd-agent-jmap 10.89.77.3",
        "systemd-agent-immich 10.89.76.3",
        "agent-model",
        "systemd-agent-egress",
        "systemd-immich",
        "systemd-agent-jmap",
        "systemd-agent-immich",
        "immich-server",
        "peer_refused",
        "network_refused",
        "host_refused",
        "coding_refused",
        "agent_gateway_guard",
        "agent_proxy_guard",
        "guard table missing",
        "probe failed: host ->",
        "probe failed: agent-coding ->",
        "unexpected reachability: host ->",
        "unexpected reachability: agent-coding ->",
        "probe failed: broker -> proxy",
        "unexpected reachability: broker -> proxy",
        "unexpected reachability: proxy -> broker",
        '10.89.76.3", 2283',
        '10.89.77.3", 18013',
        "curl -fsS http://10.89.77.3:18013/healthz",
    )
    missing_gateway = _missing(runbook, gateway_runbook_needles)
    report.check(
        "the runbook proves listeners, routes, fixed addresses and peer isolation",
        not missing_gateway,
        " ".join(missing_gateway),
    )
    agent_tools_runbook_needles = (
        "10.89.79.2:18014",
        "10.89.79.2:18015",
        "10.89.80.3:18016",
        "10.89.80.3:18017",
        "systemd-agent-tools 10.89.79.2",
        "systemd-agent-tools-egress 10.89.80.2",
        "systemd-agent-tools-egress 10.89.80.3",
        "agent_tools_guard",
        "agentgateway-agents-egress",
        "agentgateway-agents",
        "http://10.89.79.2:18014/mcp",
        "https://agent-tools.stonecat-jazz.ts.net/mcp",
        "agent-tools 34 tools",
        "agent-tools-unlisted-refused",
        "agent-tools-host-refused",
        "agent-tools-routed-refused",
        "svc:agent-tools",
        "agent-coding-github-token",
        "agent-tinyfish-api-key",
    )
    missing_agent_tools = _missing(runbook, agent_tools_runbook_needles)
    report.check(
        "the runbook proves the coding-agent MCP endpoints, guard, tools and refusals",
        not missing_agent_tools,
        " ".join(missing_agent_tools),
    )
    assistant_runbook_needles = (
        "service.json",
        "TINYFISH_API_KEY",
        "HTTPS_PROXY=http://10.89.78.2:18012",
        "NO_PROXY=agent-model,localhost,127.0.0.1,::1,"
        "agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2",
        '(keys | sort) == ["env", "password", "port"]',
        '.password | type == "string" and length > 0',
        '.env | keys == ["SHELL"]',
        '{"provider": "tinyfish"}',
        "webfetch:*",
        "two `true` lines and `env-ok`",
        "opencode service set env TINYFISH_API_KEY",
    )
    missing_assistant = _missing(runbook, assistant_runbook_needles)
    report.check(
        "the runbook proves the assistant config, proxy environment and key-free service.json",
        not missing_assistant,
        " ".join(missing_assistant),
    )
    connect_needles = (
        "openssl s_client",
        "-proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443",
        "-servername other.example",
        "https://example.com/",
        "https://agent.tinyfish.ai:8443/",
        "http://example.com/",
        "https://1.1.1.1/",
        "https://[2606:4700:4700::1111]/",
        "-L -o /dev/null",
        "location:",
        "https://agent.tinyfish.ai/mcp",
        "X-API-Key",
        'os.environ["TINYFISH_API_KEY"]',
        "status 200 has_result True",
        "sudo podman logs agent-local",
        "sudo podman logs agentgateway-egress",
    )
    missing_connect = _missing(runbook, connect_needles)
    report.check(
        "the runbook proves the CONNECT allow/deny matrix and X-API-Key websearch",
        not missing_connect,
        " ".join(missing_connect),
    )
    tools_needles = (
        "Mcp-Session-Id",
        "tools 11",
        "unlisted-tool-refused",
        "immich_album_list",
        "immich_album_create",
        "immich_album_rename",
        "immich_album_delete",
        "immich_album_add_asset",
        "immich_album_remove_asset",
        "immich_asset_search",
        '"body": {"query": "homelab"}',
        '"path": {"album_id": album_id}',
        '"body": {"albumName": scratch_album}',
        'set(value) == {"data"}',
        "cannot delete a system or role mail folder",
        "import http.client",
        "mail_folder_list",
        "mail_folder_create",
        "mail_folder_rename",
        "mail_folder_delete",
        "Mailbox/get",
        "materia-agent-fastmail-api-token",
        "FASTMAIL_API_TOKEN_FILE",
        "https://api.fastmail.com",
        "Authorization: Bearer",
        "session_http_status 200",
        "roles",
        "no-sieve-calendar-tools",
        "mail-folder-lifecycle",
        "Sieve or calendar tool is exposed",
    )
    missing_tools = _missing(runbook, tools_needles)
    report.check(
        "the runbook proves the MCP tools and JMAP probe",
        not missing_tools,
        " ".join(missing_tools),
    )
    rotation_needles = (
        "opencode service set env TINYFISH_API_KEY",
        "sudo systemctl restart agent-config.service",
        "sudo systemctl restart agent-local.service",
        "sudo systemctl restart agentgateway.service",
        "sudo systemctl restart agent-mail-stream.service",
        "sudo systemctl start agent-collect-calendar.service",
        "`agent-fastmail-api-token`",
        "agent-fastmail-app-password",
        "x-fastmail-api-token",
        "agentgateway-egress.service` is secret-free and does not restart",
        "agent-jmap.service` mounts no secret",
    )
    missing_rotation = _missing(runbook, rotation_needles)
    report.check(
        "the runbook rotates every credential and names the restarted readers",
        not missing_rotation,
        " ".join(missing_rotation),
    )
    fastmail_collector_needles = (
        "imap.fastmail.com:993",
        "https://caldav.fastmail.com/dav/",
        "agent-fastmail-app-password",
        "feeds-backup-$target.service",
        "unit:feeds,verified",
        "/raw/email",
        "/raw/calendar",
        "/state/agent/feeds",
        'find "$directory" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +',
        "mail/INBOX/state.json",
        "fastmail.mail",
        "fastmail.calendar",
        "scratch `--target` location",
        "no on-host archive",
    )
    missing_fastmail_collectors = _missing(runbook, fastmail_collector_needles)
    report.check(
        "the runbook documents the Fastmail collector endpoints and pre-cutover feed epoch",
        not missing_fastmail_collectors,
        " ".join(missing_fastmail_collectors),
    )
    cleanup_needles = (
        "sudo rm -rf /var/lib/state/agent/media",
        "test ! -e /var/lib/state/agent/media",
        "forget --prune --host smortress --tag unit:agent-media",
        "snapshots --json --no-lock --host smortress --tag unit:agent-media",
        "set -euo pipefail",
        "including any without `verified`",
        "r2-credentials.yaml",
        "no scheduled retention forgets",
        "The two local snapshot queries and the R2 snapshot query each print `[]`",
        "prove the 36 new template instances",
        "# 36 enabled",
        "`list-timers` must show 36 rows",
    )
    missing_cleanup = _missing(runbook, cleanup_needles)
    report.check(
        "the runbook documents post-proof media cleanup and the 36-profile backup set",
        not missing_cleanup and "unit:agent-media,verified" not in runbook,
        " ".join(missing_cleanup),
    )
    recovery_needles = (
        "agent-local.network",
        "agent-gateway.network",
        "agent-proxy.network",
        "agent-tools.network",
        "agent-tools-egress.network",
        "agent-immich.network",
        "agent-jmap.network",
        "agent-egress.network",
        "agent-collect.network",
        "agent-ffs.network",
        "immich.network",
    )
    report.check(
        "the runbook recovery matrix names every shared network",
        not _missing(runbook, recovery_needles),
    )

    docs_texts = {relative: ctx.text(relative) for relative in GATEWAY_DOC_FILES}
    secrets_doc = docs_texts["docs/secrets.md"]
    secrets_needles = (
        "`agent-config`, `agent-collect-calendar`, `agent-collect-finance`, "
        "`agent-local`, `agent-mail-stream`, `agentgateway`",
        "`agent-coding-github-token`",
        "`agentgateway-agents`",
        "`agentgateway-agents-egress.service` is secret-free",
        "`agent-immich-api-key`",
        "`agent-fastmail-api-token`",
        "`agent-fastmail-app-password`",
        "`agentgateway-egress.service` is secret-free",
        "`agent-jmap` adapter is secret-free at rest",
        "`opencode service set env TINYFISH_API_KEY`",
    )
    missing_secrets = _missing(secrets_doc, secrets_needles)
    report.check(
        "docs/secrets.md names the final consumers and rotation readers",
        not missing_secrets,
        " ".join(missing_secrets),
    )
    materia_doc = docs_texts["units/materia/README.md"]
    materia_needles = (
        "agentgateway",
        "agentgateway-egress",
        "agentgateway-agents",
        "agentgateway-agents-egress",
        "agent-jmap",
        "10.89.75.0/24",
        "10.89.78.0/24",
        "10.89.79.0/24",
        "10.89.80.0/24",
        "10.89.76.0/24",
        "10.89.77.0/24",
        "fixed-listener nftables guards",
        "svc:agent-tools",
        "§5.28",
    )
    missing_materia = _missing(materia_doc, materia_needles)
    report.check(
        "units/materia/README.md describes the gateway split and dedicated bridges",
        not missing_materia,
        " ".join(missing_materia),
    )
    plane_doc = docs_texts["docs/agent-data-plane.md"]
    plane_needles = (
        "Typed tools and the only web path",
        "agentgateway",
        "agentgateway-egress",
        "agentgateway-agents",
        "agentgateway-agents-egress",
        "agent-jmap",
        "agent-tools",
        "TINYFISH_API_KEY",
        "webfetch",
        "10.89.75.2:18011",
        "10.89.78.2:18012",
        "10.89.79.2:18014",
        "10.89.80.3:18016",
        "Fixed-listener nftables guards",
    )
    missing_plane = _missing(plane_doc, plane_needles)
    report.check(
        "docs/agent-data-plane.md documents the gateway tools and search path",
        not missing_plane,
        " ".join(missing_plane),
    )
    recovery_doc = docs_texts["units/recovery/README.md"]
    report.check(
        "units/recovery/README.md records the retired media cleanup without a restore path",
        all(
            needle in recovery_doc
            for needle in (
                "/var/lib/state/agent/media",
                "has no restore unit",
                "gateway proof",
                "scheduled retention does not forget",
                "unit:agent-media",
                "including any without `verified`",
                "`ssd`",
                "`hdd`",
                "`r2`",
                "verifies none remain",
                "`agent-local`",
                "`feeds`",
            )
        ),
    )
    conventions_doc = docs_texts["docs/conventions.md"]
    report.check(
        "docs/conventions.md keeps the application unit layout",
        all(
            needle in conventions_doc
            for needle in ("agent-egress/", "agent-jmap/", "data-plane/", "recovery/")
        ),
    )
    report.check(
        "gateway docs contain no TODO or TBD placeholders",
        not _docs_with_placeholders(docs_texts),
        " ".join(_docs_with_placeholders(docs_texts)),
    )
    report.check(
        "gateway docs contain no stale retired live commands or ports",
        not _docs_with_stale_live_commands(docs_texts),
        " ".join(_docs_with_stale_live_commands(docs_texts)),
    )
