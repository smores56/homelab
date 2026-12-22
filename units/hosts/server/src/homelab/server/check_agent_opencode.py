"""OpenCode host-agent and Serve-route assertions (ported from agent-opencode.sh)."""

from __future__ import annotations

from homelab.tooling.home_layout import home

from .check import Context, Report

ROOTFS = "units/hosts/server/state/rootfs"
SYSTEMD = "units/hosts/server/state/systemd"
RUNBOOK = "units/hosts/server/runbook.md"
AGENT_SYSUSERS = f"{ROOTFS}/etc/sysusers.d/agent.conf"
ASSISTANT_SYSUSERS = f"{ROOTFS}/etc/sysusers.d/assistant.conf"
AGENT_TMPFILES = f"{ROOTFS}/etc/tmpfiles.d/homelab.conf"
OPENCODE_SERVE = "units/materia/state/components/host-jobs/tailscale-serve.sh"
MATERIA_AGENT = "units/materia/state/components/agent"
MATERIA_PRINCIPALS = "units/materia/state/components/principals"
TILDE_HOME = "~" + "/"


def run(ctx: Context, report: Report) -> None:
    report.check(
        "the image ships no coding-agent account definition",
        not ctx.exists(AGENT_SYSUSERS),
    )
    report.check(
        "the image ships no assistant account definition",
        not ctx.exists(ASSISTANT_SYSUSERS),
    )
    report.check(
        "the image creates no agent home or linger row",
        ctx.lacks("agent agent -", AGENT_TMPFILES) and ctx.lacks("linger/agent", AGENT_TMPFILES),
    )
    report.check(
        "the image creates no assistant home row",
        ctx.lacks("assistant assistant -", AGENT_TMPFILES)
        and ctx.lacks("assistant smores -", AGENT_TMPFILES),
    )
    report.check(
        "the principals component declares the coding agent identity",
        ctx.has_line(
            f'u agent 968:968 "Coding agent" {home("agent")} /usr/sbin/nologin',
            f"{MATERIA_PRINCIPALS}/principals.conf.gotmpl",
        ),
    )
    report.check(
        "the principals component declares the assistant identity on smortress",
        ctx.has(
            f'u assistant 967:967 "Personal assistant" {home("assistant")} /usr/sbin/nologin',
            f"{MATERIA_PRINCIPALS}/principals.conf.gotmpl",
        )
        and "materia.hostname" in ctx.text(f"{MATERIA_PRINCIPALS}/principals.conf.gotmpl"),
    )
    report.check(
        "the principals component owns homes, linger and ACLs through tmpfiles",
        ctx.has_line(
            f"d {home('agent')} 0700 agent agent -",
            f"{MATERIA_PRINCIPALS}/homes.conf.gotmpl",
        )
        and ctx.has_line(
            "f /var/lib/systemd/linger/agent 0644 root root -",
            f"{MATERIA_PRINCIPALS}/homes.conf.gotmpl",
        )
        and ctx.has_line(
            f"d {home('assistant')} 0700 assistant assistant -",
            f"{MATERIA_PRINCIPALS}/homes.conf.gotmpl",
        ),
    )
    report.check(
        "the principals apply service delegates to systemd-sysusers and systemd-tmpfiles",
        ctx.has_line(
            "ExecStart=/usr/bin/systemd-sysusers /var/lib/materia/components/principals/principals.conf",
            f"{MATERIA_PRINCIPALS}/principals-apply.service",
        )
        and ctx.has_line(
            "ExecStart=/usr/bin/systemd-tmpfiles --create /var/lib/materia/components/principals/homes.conf",
            f"{MATERIA_PRINCIPALS}/principals-apply.service",
        ),
    )
    report.check(
        "the principals manifest owns its templates, scripts and apply service",
        all(
            name in ctx.text(f"{MATERIA_PRINCIPALS}/MANIFEST.toml")
            for name in (
                "principals.conf",
                "homes.conf",
                "principals-apply.service",
                "principals-subuid.sh",
                "principals-acl.sh",
                "principals-check.sh",
            )
        ),
    )
    report.check(
        "the agent component seeds the coding agent home and rootless Quadlet",
        ctx.nonempty(f"{MATERIA_AGENT}/agent-home-seed.sh")
        and ctx.nonempty(f"{MATERIA_AGENT}/agent-home-seed.service")
        and ctx.has("agent-home-seed.sh", f"{MATERIA_AGENT}/MANIFEST.toml")
        and ctx.has("templates/coding/opencode.json", f"{MATERIA_AGENT}/MANIFEST.toml")
        and ctx.has(
            "templates/coding/agent-coding.container.txt", f"{MATERIA_AGENT}/MANIFEST.toml"
        ),
    )
    report.check(
        "the agent seed is ordered after the principals apply service",
        ctx.has("After=principals-apply.service", f"{MATERIA_AGENT}/agent-home-seed.service")
        and ctx.has(
            "Requires=principals-apply.service", f"{MATERIA_AGENT}/agent-home-seed.service"
        ),
    )
    report.check(
        "the browser CDP gateway is a system component unit",
        ctx.nonempty(f"{MATERIA_AGENT}/browser-cdp-proxy.socket")
        and ctx.nonempty(f"{MATERIA_AGENT}/browser-cdp-proxy.service"),
    )
    report.check(
        "the browser CDP gateway socket binds the podman bridge",
        ctx.has_line("ListenStream=10.88.0.1:9223", f"{MATERIA_AGENT}/browser-cdp-proxy.socket"),
    )

    report.check(
        "the image ships no retired OpenCode update service",
        not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/opencode-update.service"),
    )
    report.check(
        "the image ships no retired OpenCode update timer",
        not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/opencode-update.timer"),
    )
    report.check(
        "the image writes no wants link for the OpenCode update timer",
        ctx.lacks("timers.target.wants/opencode-update.timer", AGENT_TMPFILES),
    )
    report.check(
        "the runtime image update runs podman auto-update",
        ctx.has_line(
            "ExecStart=/usr/bin/podman auto-update",
            f"{ROOTFS}/usr/lib/systemd/user/agent-image-update.service",
        ),
    )
    report.check(
        "the runtime image update timer is weekly",
        ctx.has_line(
            "OnCalendar=Sun *-*-* 05:00:00",
            f"{ROOTFS}/usr/lib/systemd/user/agent-image-update.timer",
        ),
    )
    report.check(
        "the runtime image update pins the agent",
        ctx.has_line(
            "ConditionUser=agent",
            f"{ROOTFS}/usr/lib/systemd/user/agent-image-update.timer",
        ),
    )
    missing = [
        unit
        for unit in ("agent-image-update.service", "agent-image-update.timer")
        if not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/{unit}")
    ]
    report.check(
        "the image ships the agent runtime image update units",
        not missing,
        "missing: " + " ".join(missing) if missing else "",
    )
    report.check(
        "the image enables the runtime image update timer",
        ctx.has_line(
            "L /etc/systemd/user/timers.target.wants/agent-image-update.timer - - - - "
            "/usr/lib/systemd/user/agent-image-update.timer",
            AGENT_TMPFILES,
        ),
    )

    report.check(
        "the retired direct OpenCode server unit is absent",
        not ctx.exists(f"{ROOTFS}/usr/lib/systemd/user/opencode.service"),
    )
    report.check(
        "the image writes no wants link for the retired server",
        ctx.lacks("default.target.wants/opencode.service", AGENT_TMPFILES),
    )

    report.check(
        "svc:agent points once at the host service",
        ctx.count_lines(
            "--service=svc:agent --https=443 http://127.0.0.1:49374",
            OPENCODE_SERVE,
        )
        == 1,
    )
    report.check(
        "no Serve route points at the retired container port",
        ctx.lacks("127.0.0.1:49375", OPENCODE_SERVE),
    )
    report.check(
        "the Serve prune list names svc:agent",
        ctx.has_line_re(OPENCODE_SERVE, r"^declared_services=\(.*[ \t]svc:agent[ \t]"),
    )
    report.check(
        "the Serve script no longer advertises svc:opencode",
        ctx.lacks("svc:opencode", OPENCODE_SERVE),
    )

    report.check(
        "the retired agent-opencode image is absent",
        not ctx.exists("units/agents/agent-opencode/image/Containerfile"),
    )
    report.check(
        "the retired agent-opencode Quadlet is absent",
        not ctx.exists("units/hosts/server/state/quadlet/agent-opencode.container"),
    )
    report.check(
        "the publish plan does not build agent-opencode",
        ctx.lacks("agent-opencode", "units/tooling/src/homelab/tooling/_catalog.py"),
    )
    report.check(
        "the Quadlet image table does not carry agent-opencode",
        ctx.lacks("agent-opencode", "units/tooling/src/homelab/tooling/_catalog.py"),
    )
    report.check(
        "the publish workflow does not watch agent-opencode",
        ctx.lacks("units/agents/agent-opencode", ".github/workflows/publish.yml"),
    )
    report.check(
        "the config seed no longer creates the container volume",
        ctx.lacks(
            "opencode/opt/opencode", "units/boot-helper/src/homelab/boot_helper/server_services.py"
        ),
    )
    report.check(
        "the config Quadlet no longer orders the container",
        ctx.lacks("agent-opencode", f"{MATERIA_AGENT}/agent-config.container"),
    )

    report.check(
        "the runbook names the rootless agent-coding Quadlet",
        ctx.has("agent-coding.container", RUNBOOK),
    )
    report.check(
        "the runbook names the pasta network", ctx.has("`pasta` network namespace", RUNBOOK)
    )
    report.check(
        "the runbook shares only the agent home and Documents",
        ctx.has(f"The only mounts are the agent home and `{TILDE_HOME}Documents`.", RUNBOOK),
    )
    report.check(
        "the runbook stops the container before changing its config",
        ctx.has("systemctl --user stop agent-coding.service", RUNBOOK),
    )
    report.check(
        "the runbook proves the container unit",
        ctx.has("systemctl --user is-active agent-coding.service", RUNBOOK),
    )
    report.check(
        "the runbook warns that the server is the agent's full environment",
        ctx.has("The server is the agent's full tool environment, not a sandbox.", RUNBOOK),
    )
    report.check(
        "the runbook does not call the owner's repos shared",
        ctx.lacks(f"shared `{TILDE_HOME}Repos`", RUNBOOK),
    )
    report.check(
        "the runbook names the Materia agent seed and tool pin",
        ctx.has("agent-home-seed.service", RUNBOOK)
        and ctx.has("mise-agent.toml", RUNBOOK)
        and ctx.has("2.6.6", RUNBOOK),
    )
    report.check(
        "the runbook names the principals drift check",
        ctx.has("/var/lib/materia/scripts/principals-check.sh", RUNBOOK),
    )
    report.check(
        "the runbook runs the boundary proof",
        ctx.has_line_re(RUNBOOK, r"^sudo .*/state/scripts/check-agent-boundary\.sh$"),
    )
    report.check(
        "the runbook proves the owner homeDir and drift repair without moving homes",
        ctx.has(".homeDir", RUNBOOK)
        and ctx.has("home-layout path smores", RUNBOOK)
        and ctx.has("homelab-tooling home-layout check smores agent assistant", RUNBOOK)
        and ctx.has(f"sudo usermod --home {home('smores')} smores", RUNBOOK)
        and ctx.lacks_re(RUNBOOK, r"\busermod\b[^\n]*\s(?:-m|--move-home)(?=\s|$)"),
    )
