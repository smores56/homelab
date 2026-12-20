"""Assistant image assertions (ported from assistant-image.sh)."""

from __future__ import annotations

from .check import Context, Report

ASSISTANT_IMAGE = "units/agents/assistant/image/Containerfile"
ASSISTANT_ENTRYPOINT = "units/agents/assistant/image/entrypoint.sh"


def run(ctx: Context, report: Report) -> None:
    report.check("the assistant image exists", ctx.is_file(ASSISTANT_IMAGE))
    report.check(
        "the assistant image starts from the agent-runtime toolchain",
        ctx.has("FROM ghcr.io/smores56/homelab/agent-runtime:latest", ASSISTANT_IMAGE),
    )
    report.check(
        "the assistant image pins the OpenCode release",
        ctx.has_line_re(ASSISTANT_IMAGE, r"^ARG OPENCODE_VERSION="),
    )
    report.check(
        "the assistant image verifies the release checksum",
        ctx.has("OPENCODE_SHA256", ASSISTANT_IMAGE),
    )
    report.check(
        "the assistant image ships the entrypoint",
        ctx.has(
            "COPY units/agents/assistant/image/entrypoint.sh /usr/libexec/assistant-entrypoint",
            ASSISTANT_IMAGE,
        ),
    )
    report.check(
        "the assistant entrypoint prefers the current tree",
        ctx.has("bin/current/opencode", ASSISTANT_ENTRYPOINT),
    )
    report.check(
        "the assistant entrypoint keeps a last-good fallback",
        ctx.has("bin/last-good/opencode", ASSISTANT_ENTRYPOINT),
    )
    report.check(
        "the assistant entrypoint falls back to the image bootstrap",
        ctx.has("/opt/opencode/bootstrap/opencode", ASSISTANT_ENTRYPOINT),
    )
    report.check(
        "the assistant image is in the publish plan",
        ctx.has(
            '"assistant|built:units/agents/assistant/image/Containerfile"',
            "units/tooling/src/homelab/tooling/_catalog.py",
        ),
    )
    report.check(
        "the assistant image derives from the agent-runtime tag",
        ctx.has('"assistant": "agent-runtime"', "units/tooling/src/homelab/tooling/_catalog.py"),
    )
