"""The one table of images this repository runs or builds.

The application Quadlet table, the publish planner's rows, and the built-image
helpers all read this declaration. A built row's runtime reference is
`ghcr.io/smores56/homelab/<name>:latest`; a third-party row names its exact
upstream reference, with a version tag as the deliberate hold.
"""

from __future__ import annotations

APP_REPO = "ghcr.io/smores56/homelab"
PYTHON_BASE = "python-base"
PYTHON_BASE_DOCKERFILE = "units/python-base/image/Containerfile"

# name|upstream reference, in table order.
APP_IMAGES: tuple[str, ...] = (
    # The local mise build cache server: upstream publishes no tagged release, so
    # the digest is the pin deliberately and a bump is a reviewed digest change.
    # Its dedicated PostgreSQL metadata image holds the major 17 tag because the
    # database format is the hold; it floats its minor updates on `17`.
    "mbx-cache|ghcr.io/jdx/mbx-cache@sha256:752475a5f46a9f15c56b11c376b1a78907f5daaaf8d202cc5ccaf7f090ba81f7",
    "build-cache-db|docker.io/library/postgres:17",
    # The Immich release moves together: server and machine learning use the
    # upstream `release` tag, and the database image follows Immich's own
    # compatibility table. The old v3.0.3 tags stay published for the live
    # cutover's rollback.
    "immich-server|ghcr.io/immich-app/immich-server:release",
    "immich-machine-learning|ghcr.io/immich-app/immich-machine-learning:release",
    # The Postgres tag is the hold: the extension set is the database format, and
    # the current Immich release requires vchord 1.5.0.
    "immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord1.5.0",
    "immich-valkey|docker.io/valkey/valkey:latest",
    "opdshelf|docker.io/koalilla/opds-server:latest",
    # The Beszel hub is the observability dashboard and the agent is its host
    # metrics collector (runbook §5.22–§5.25).
    "beszel|docker.io/henrygd/beszel:latest",
    "beszel-agent|docker.io/henrygd/beszel-agent:alpine",
    "syncthing|docker.io/syncthing/syncthing:latest",
    # The music server (SDLC #835). The library is mounted read-only; the database
    # is a state dataset in the music restore unit, not a second one.
    "navidrome|docker.io/navidrome/navidrome:latest",
    # The backup profiles' runner: the upstream resticprofile OCI image owns the
    # profile composition, retention, pruning and checks. Each component's backup
    # services reference this row's runtime reference on their podman command line.
    # The tag is the hold: the v2 mixin profile format is in preview and is
    # validated against this release, which CI pins as RESTICPROFILE_VERSION; a
    # bump is a reviewed commit that re-runs profiles, show and dry-run over all
    # seven component files.
    "resticprofile|docker.io/creativeprojects/resticprofile:0.35.0",
    # Agent deployments (SDLC #711). agent-model is the local inference server;
    # `server-cuda` is the upstream moving tag for the CUDA server build.
    # agent-runtime is the generic Python 3.14 runtime with this repository's
    # Fastmail mail-stream and calendar collector code baked in: those programs
    # used to ride the bootc image and be bind-mounted in, which made an agent
    # change an OS rebuild and a reboot.
    # b12602 is the first build carrying the merged Inkling 2 loop architecture
    # (llama.cpp PR #32694, merged 2026-11-20): the previous pin, b12464 of
    # 2026-11-17, cannot load an `inkling2_loop` GGUF at all.
    # agentgateway pilots the credential-brokering MCP broker and secret-free
    # egress proxy for the personal assistant. The v1.8.1 OCI index resolved
    # 2026-12-20 is pinned by digest deliberately: tunnel-mode CONNECT and
    # fixed-address MCP behavior are validated on this release, and the gateway
    # is pulled directly from its registry (not through Zot). It runs the same
    # digest-pinned image in two Quadlets with no registry auto-update.
    "agentgateway|cr.agentgateway.dev/agentgateway@sha256:d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695",
    # Warpgate is the temporary host-access broker (design:host-access). Its
    # release tag `0.32.0` was resolved to this immutable OCI index digest from
    # ghcr.io/warp-tech/warpgate on 2026-12-20; it is a deliberate digest hold
    # because database migrations and access-control behavior make automatic
    # updates inappropriate.
    "warpgate|ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b",
    "agent-model|ghcr.io/ggml-org/llama.cpp:server-cuda",
    # 7246da also carries the Fastmail calendar feed (SDLC #983, #1207): the
    # collector writes `feeds/calendar` itself, and the mail stream reports a
    # successful republish instead of only a refusal. The package path inside the image is
    # now `/usr/lib/data-plane`, the facade name having outlived the facade. The
    # f243233 build adds todo.txt-cli 2.14.0 and the `/usr/local/bin/todo`
    # wrapper (SDLC #1000). The build carries `units/agents/data-plane/src/homelab/data_plane` at
    # `/usr/lib/data-plane/python/homelab/data_plane`, the path the collector units name.
    # `sqlite3` is absent on purpose: the apt CLI and the image disagree about
    # libsqlite3, so the plane documents `python3 -m sqlite3` instead.
    "agent-runtime|built:units/agents/agent-runtime/image/Containerfile",
    # The personal assistant's OpenCode runtime: the agent-runtime toolchain plus
    # a pinned OpenCode bootstrap and the volume-resident current/last-good
    # entrypoint. Built here so a release bump is a signed image, not a runtime
    # download.
    "assistant|built:units/agents/assistant/image/Containerfile",
    # The secret-free-at-rest Fastmail JMAP adapter (units/agents/agent-jmap): the
    # gateway's curated mail-folder REST target. Built here.
    "agent-jmap|built:units/agents/agent-jmap/image/Containerfile",
    # The collector egress gate (units/agents/agent-egress): an allowlist proxy, the only
    # peer a browsing collector may reach. Built here because the policy and the
    # checks that enforce it are ours.
    "agent-egress|built:units/agents/agent-egress/image/Containerfile",
    # The disposable browser agents drive (units/materia/state/components/agent/browser.container):
    # upstream headless Chromium with a CDP socket plus the Noto CJK font face,
    # built here so the font is signed/published with the browser image rather
    # than installed in the host bootc image.
    "browser|built:units/agents/browser/image/Containerfile",
    # The edge public ingress (units/materia/state/components/gateway/caddy.container).
    # The official Caddy 2.x moving tag tracks the major release line; the
    # Caddyfile requires 2.6+ for its P-384 tls block. The host policy allows
    # this exact upstream repository, never bare docker.io.
    "caddy|docker.io/library/caddy:2",
    # The edge recovery reader and copyparty file server, built in this
    # repository and signed by the publish workflow (units/recovery/image).
    "recovery|built:units/recovery/image/Containerfile",
)

INFRA_IMAGES: tuple[str, ...] = ("zot|ghcr.io/project-zot/zot:latest",)

# The publish pipeline builds rows in this order; each is a built catalog row.
PUBLISH_PLAN_ORDER: tuple[str, ...] = (
    "agent-egress",
    "agent-jmap",
    "agent-runtime",
    "assistant",
    "browser",
    "recovery",
)

# A derived image builds FROM its base image's tag, so the base image's inputs
# are the derived row's inputs too, and the caller builds base rows first.
DERIVES_FROM: dict[str, str] = {
    "agent-runtime": PYTHON_BASE,
    "assistant": "agent-runtime",
}


def image_rows() -> tuple[str, ...]:
    return APP_IMAGES + INFRA_IMAGES


def _rows(rows: tuple[str, ...]) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for row in rows:
        name, _, upstream = row.partition("|")
        if name:
            parsed.append((name, upstream))
    return parsed


def app_image_names() -> list[str]:
    return [name for name, _ in _rows(APP_IMAGES)]


def image_names() -> list[str]:
    return [name for name, _ in _rows(image_rows())]


def app_image_upstream(name: str) -> str | None:
    for row_name, upstream in _rows(image_rows()):
        if row_name == name:
            return upstream
    return None


def app_image_ref(name: str) -> str | None:
    upstream = app_image_upstream(name)
    if upstream is None:
        return None
    if upstream.startswith("built:"):
        return f"{APP_REPO}/{name}:latest"
    return upstream


def app_image_built(name: str) -> str | None:
    upstream = app_image_upstream(name)
    if upstream is None or not upstream.startswith("built:"):
        return None
    return upstream.removeprefix("built:")


def app_image_matches(ref: str) -> bool:
    return any(app_image_ref(name) == ref for name in image_names())


def built_dockerfile(name: str) -> str:
    if name == PYTHON_BASE:
        return PYTHON_BASE_DOCKERFILE
    built = app_image_built(name)
    if built is None:
        raise KeyError(name)
    return built
