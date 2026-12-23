"""The one table of images this repository runs or builds.

The application Quadlet table, the publish planner's rows, and the built-image
helpers all read this declaration. A built row's runtime reference is
`ghcr.io/smores56/homelab/<name>:latest`; a third-party row names its exact
upstream reference, with a version tag as the deliberate hold.
"""

from __future__ import annotations

APP_REPO = "ghcr.io/smores56/homelab"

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
    # Stremio's streaming server runs on the laptop as a Materia component; the
    # upstream image is unmodified and its state stays under /var/lib/state.
    "stremio|docker.io/stremio/server:latest",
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
    # Agent deployments. agent-model is the local inference server;
    # `server-cuda` is the upstream moving tag for the CUDA server build.
    # agentgateway runs the credential-injecting MCP broker and the separate
    # secret-free allowlist egress proxy per host. The v1.8.1 OCI index
    # resolved 2026-12-20 is pinned by digest deliberately: tunnel-mode CONNECT
    # and fixed-address MCP behavior are validated on this release, and the
    # gateway is pulled directly from its registry (not through Zot). Both
    # Quadlets use this digest-pinned image with no registry auto-update.
    "agentgateway|cr.agentgateway.dev/agentgateway@sha256:d6298255637ec9712b02287d7eb097dc419dd2093b0946567714b51838b9b695",
    # The upstream Wolfi base the assistant and coding workloads start from
    # directly. The per-agent state tree receives the mounted entrypoint's
    # mise/OpenCode/tool bootstrap; no custom runtime image is built here.
    "wolfi-base|cgr.dev/chainguard/wolfi-base:latest",
    # The disposable upstream headless Chromium image for CDP browsing. It
    # includes the emoji and CJK font packages the former derived image added.
    "browser|docker.io/zenika/alpine-chrome:latest",
    # Warpgate is the temporary host-access broker (design:host-access). Its
    # release tag `0.32.0` was resolved to this immutable OCI index digest from
    # ghcr.io/warp-tech/warpgate on 2026-12-20; it is a deliberate digest hold
    # because database migrations and access-control behavior make automatic
    # updates inappropriate.
    "warpgate|ghcr.io/warp-tech/warpgate@sha256:0105e9c3ff9ed2d65a064973410db578eeeead7fb756e3a38f9dbb01e5f6ef5b",
    "agent-model|ghcr.io/ggml-org/llama.cpp:server-cuda",
    # The tiny scheduled Firefox Sync history snapshot image: pinned upstream
    # static binary only, no shell or package manager.
    "ffsclient|built:units/ffsclient/image/Containerfile",
    # The tiny weekly GitHub capture image: pinned managed Python, git,
    # git-lfs and the python-github-backup wheel plus token-redacting shims.
    "github-capture|built:units/github-capture/image/Containerfile",
    # The edge public ingress (units/materia/state/components/gateway/caddy.container).
    # The official Caddy 2.x moving tag tracks the major release line; the
    # Caddyfile requires 2.6+ for its P-384 tls block. The host policy allows
    # this exact upstream repository, never bare docker.io.
    "caddy|docker.io/library/caddy:2",
    # The edge recovery reader and copyparty file server, built in this
    # repository and published by the publish workflow (units/recovery/image).
    "recovery|built:units/recovery/image/Containerfile",
)

INFRA_IMAGES: tuple[str, ...] = ("zot|ghcr.io/project-zot/zot:latest",)

# The publish pipeline builds rows in this order; each is a built catalog row.
PUBLISH_PLAN_ORDER: tuple[str, ...] = ("ffsclient", "github-capture", "recovery")

# No built row derives FROM another built row's moving tag any more.
DERIVES_FROM: dict[str, str] = {}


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
    built = app_image_built(name)
    if built is None:
        raise KeyError(name)
    return built
