"""Agent egress policy assertions (ported from agent-egress.sh)."""

from __future__ import annotations

import re

from .check import Context, Report

AGENT_EGRESS_SCRIPT = "units/materia/state/components/agent/agent-egress.sh"
AGENT_EGRESS_POLICY = "units/materia/state/components/agent/agent-egress.nft"
AGENT_EGRESS_DROPIN = "units/hosts/server/state/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf"
AGENT_EGRESS_BRIDGE_UNITS = (
    "units/materia/state/components/agent/agentgateway-egress.container",
    "units/materia/state/components/agent/agentgateway-agents-egress.container",
    "units/materia/state/components/agent/agent-jmap.container",
)
RUNBOOK = "units/hosts/server/runbook.md"
BLOCKED_EGRESS = (
    "100.64.0.0/10",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "127.0.0.0/8",
)
HOST_DROP = 'comment "host destinations"'


def _dropin_is_bridge_unit() -> bool:
    remainder = AGENT_EGRESS_DROPIN.split("/etc/systemd/system/", 1)[1]
    unit = remainder.split(".service.d/", 1)[0]
    return f"{unit}.service" == "agent-egress-network.service"


def _ordered_before(ctx: Context, first: str, second: str, path: str) -> bool:
    lines = ctx.lines(path)
    first_index = next((index for index, line in enumerate(lines) if first in line), None)
    second_index = next((index for index, line in enumerate(lines) if second in line), None)
    return first_index is not None and second_index is not None and first_index < second_index


def run(ctx: Context, report: Report) -> None:
    report.check(
        "the egress policy ships in the agent component",
        ctx.is_file(AGENT_EGRESS_POLICY),
    )
    report.check(
        "the egress renderer ships in the agent component",
        ctx.nonempty(AGENT_EGRESS_SCRIPT),
    )
    report.check(
        "the agent component installs the egress renderer as a script",
        ctx.has(
            'Scripts = ["agent-egress.sh"',
            "units/materia/state/components/agent/MANIFEST.toml",
        ),
    )
    report.check(
        "the egress renderer defaults to the component policy path",
        ctx.has("/var/lib/materia/components/agent/agent-egress.nft", AGENT_EGRESS_SCRIPT),
    )
    report.check("the policy is installed by agent-egress's network unit", _dropin_is_bridge_unit())
    report.check(
        "the policy loads after the bridge exists",
        ctx.has_line(
            "ExecStartPost=/var/lib/materia/scripts/agent-egress.sh apply",
            AGENT_EGRESS_DROPIN,
        ),
    )
    report.check(
        "a failed apply keeps the network unit failed",
        not ctx.has_line_re(AGENT_EGRESS_DROPIN, r"^-[ \t]*ExecStartPost="),
    )
    report.check(
        "the policy never replaces the network's own create",
        ctx.lacks("ExecStart=", AGENT_EGRESS_DROPIN),
    )
    report.check(
        "a network stop removes the policy table",
        ctx.has_line(
            "ExecStopPost=-/var/lib/materia/scripts/agent-egress.sh flush",
            AGENT_EGRESS_DROPIN,
        ),
    )
    report.check(
        "every container on the bridge joins the network",
        all(
            ctx.has_line("Network=agent-egress.network", unit) for unit in AGENT_EGRESS_BRIDGE_UNITS
        ),
    )
    report.check(
        "the policy is one network-wide table",
        ctx.has_line("table inet agent_egress {", AGENT_EGRESS_POLICY),
    )
    report.check(
        "the policy matches the bridge's source subnet, not a container",
        not ctx.has_re(AGENT_EGRESS_POLICY, r"iifname|oifname|agent-browser|agent-local")
        and not ctx.has_re(AGENT_EGRESS_SCRIPT, r"iifname|oifname|agent-browser|agent-local"),
    )
    report.check(
        "the renderer reads the allocator's subnet and gateway",
        ctx.has('network inspect "$network"', AGENT_EGRESS_SCRIPT),
    )
    report.check(
        "the policy carries the allocator placeholders",
        ctx.has("@AGENT_EGRESS_SUBNET@", AGENT_EGRESS_POLICY),
    )
    report.check(
        "the policy carries the DNS gateway placeholder",
        ctx.has("@AGENT_EGRESS_GATEWAY@", AGENT_EGRESS_POLICY),
    )
    hooks = re.findall(
        r"hook (?:forward|input) priority -10; policy accept;",
        ctx.text(AGENT_EGRESS_POLICY),
    )
    report.check("the forward and input hooks run before filter's own accepts", len(hooks) == 2)
    report.check(
        "the bridge's own subnet is allowed before any private drop",
        _ordered_before(
            ctx,
            "ip saddr @agent_egress_subnets ip daddr @agent_egress_subnets accept",
            "ip saddr @agent_egress_subnets ip daddr @agent_egress_blocked drop",
            AGENT_EGRESS_POLICY,
        ),
    )
    report.check(
        "DNS over UDP is allowed before the host drop",
        _ordered_before(ctx, "udp dport 53 accept", HOST_DROP, AGENT_EGRESS_POLICY),
    )
    report.check(
        "DNS over TCP is allowed before the host drop",
        _ordered_before(ctx, "tcp dport 53 accept", HOST_DROP, AGENT_EGRESS_POLICY),
    )
    report.check(
        "replies to host-published ports pass before the host drop",
        _ordered_before(
            ctx,
            "ct state established,related accept",
            HOST_DROP,
            AGENT_EGRESS_POLICY,
        ),
    )
    report.check(
        "the policy drops every protected range",
        all(ctx.has(item, AGENT_EGRESS_POLICY) for item in BLOCKED_EGRESS),
    )
    report.check(
        "the policy keeps public egress",
        not ctx.has_re(AGENT_EGRESS_POLICY, r"0\.0\.0\.0/0.*drop")
        and ctx.text(AGENT_EGRESS_POLICY).count("policy accept") == 2,
    )
    report.check(
        "the policy does not carry the personal agent's bridge",
        ctx.lacks("agent-local", AGENT_EGRESS_POLICY),
    )
    report.check(
        "the runbook proves the secret-free egress proxy listener and SNI CONNECT matrix",
        all(
            needle in ctx.text(RUNBOOK)
            for needle in (
                "10.89.78.2:18012",
                "agent.tinyfish.ai:443",
                "-proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443",
                "-servername other.example",
                "https://example.com/",
                "https://agent.tinyfish.ai:8443/",
                "http://example.com/",
                "http://10.89.78.2:18012",
                "https://agent.tinyfish.ai/mcp",
                "X-API-Key",
            )
        ),
    )
    report.check(
        "the runbook names the filtered egress bridge members and secret-free proxy",
        all(
            needle in ctx.text(RUNBOOK)
            for needle in (
                "agentgateway-egress.service` is secret-free and does not restart",
                "agent-egress",
                "10.89.75.2:18011",
                "systemd-agent-egress",
            )
        ),
    )
