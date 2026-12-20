"""OpenCode host-agent and Serve-route assertions (ported from agent-opencode.sh)."""

from __future__ import annotations

from homelab.tooling.home_layout import home

from .check import Context, Report

ROOTFS = "units/server/state/rootfs"
SYSTEMD = "units/server/state/systemd"
RUNBOOK = "units/server/runbook.md"
AGENT_SYSUSERS = f"{ROOTFS}/etc/sysusers.d/agent.conf"
ASSISTANT_SYSUSERS = f"{ROOTFS}/etc/sysusers.d/assistant.conf"
AGENT_TMPFILES = f"{ROOTFS}/etc/tmpfiles.d/homelab.conf"
OPENCODE_SERVE = "units/materia/state/components/host-jobs/tailscale-serve.sh"
MATERIA_AGENT = "units/materia/state/components/agent"
TILDE_HOME = "~" + "/"


def run(ctx: Context, report: Report) -> None:
    report.check(
        "the image gives the coding agent its own group",
        ctx.has_line("g agent 968", AGENT_SYSUSERS),
    )
    report.check(
        "the image creates the coding agent outside the owner's group",
        ctx.has_line(
            f'u agent 968:968 "Coding agent" {home("agent")} /usr/sbin/nologin',
            AGENT_SYSUSERS,
        ),
    )
    report.check(
        "the image creates the agent's private home",
        ctx.has_line(f"d {home('agent')} 0700 agent agent -", AGENT_TMPFILES),
    )
    report.check(
        "the image creates the assistant with its canonical home",
        ctx.has_line(
            f'u assistant 967:967 "Personal assistant" {home("assistant")} /usr/sbin/nologin',
            ASSISTANT_SYSUSERS,
        ),
    )
    report.check(
        "the image creates the assistant's private home",
        ctx.has_line(f"d {home('assistant')} 0750 assistant smores -", AGENT_TMPFILES),
    )
    report.check(
        "the image lingers the agent",
        ctx.has_line("f /var/lib/systemd/linger/agent 0644 root root -", AGENT_TMPFILES),
    )

    report.check(
        "the agent component installs the OpenCode update wrapper",
        ctx.nonempty(f"{MATERIA_AGENT}/agent-opencode-update.sh"),
    )
    report.check(
        "the agent component manifest lists the OpenCode update wrapper",
        ctx.has("agent-opencode-update.sh", f"{MATERIA_AGENT}/MANIFEST.toml"),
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
        not ctx.exists("units/agent-opencode/image/Containerfile"),
    )
    report.check(
        "the retired agent-opencode Quadlet is absent",
        not ctx.exists("units/server/state/quadlet/agent-opencode.container"),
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
        ctx.lacks("units/agent-opencode", ".github/workflows/publish-images.yml"),
    )
    report.check(
        "the config seed no longer creates the container volume",
        ctx.lacks("opencode/opt/opencode", "units/tooling/src/homelab/tooling/server_services.py"),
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
        "the runbook names the mise-declared OpenCode update timer",
        ctx.has("dev.mise.opencode-update-timer.timer", RUNBOOK),
    )
    report.check(
        "the runbook runs the boundary proof",
        ctx.has_line_re(RUNBOOK, r"^sudo .*/state/scripts/check-agent-boundary\.sh$"),
    )
    report.check(
        "the runbook proves the rendered owner homeDir from the shared layout",
        ctx.has(".homeDir", RUNBOOK) and ctx.has("home-layout path smores", RUNBOOK),
    )
    report.check(
        "the runbook checks live principal homes and documents owner drift repair",
        ctx.has("homelab-tooling home-layout check smores agent assistant", RUNBOOK)
        and ctx.has(f"sudo usermod --home {home('smores')} smores", RUNBOOK)
        and ctx.lacks("usermod -m", RUNBOOK)
        and ctx.lacks("usermod --move-home", RUNBOOK),
    )
