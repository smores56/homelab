"""Local Zot cache assertions (ported from registry.sh)."""

from __future__ import annotations

import json
import tomllib
from typing import Any

from .check import Context, Report

MATERIA = "units/materia/state/components"
ZOT_CONFIG = f"{MATERIA}/zot/config.json"
ZOT_QUADLET = f"{MATERIA}/zot/zot.container"
ZOT_REGISTRIES = "units/hosts/server/state/rootfs/etc/containers/registries.conf.d/50-zot.conf"
ZOT_CACHE = "/var/lib/cache/zot"


def _json_object(ctx: Context, path: str) -> dict[str, Any]:
    try:
        data = json.loads(ctx.text(path))
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _mirror_matches(ctx: Context, prefix: str, mirror: str) -> bool:
    try:
        data = tomllib.loads(ctx.text(ZOT_REGISTRIES))
    except (ValueError, tomllib.TOMLDecodeError):
        return False
    for registry in data.get("registry", []):
        if registry.get("prefix") != prefix:
            continue
        mirrors = registry.get("mirror", [])
        if len(mirrors) != 1:
            return False
        if mirrors[0].get("location") != mirror or mirrors[0].get("insecure") is not True:
            return False
        if registry.get("location") != prefix:
            return False
        return True
    return False


def _excludes_ok(ctx: Context) -> bool:
    try:
        data = tomllib.loads(ctx.text(ZOT_REGISTRIES))
    except (ValueError, tomllib.TOMLDecodeError):
        return False
    registries = data.get("registry", [])
    if len(registries) != 3:
        return False
    for registry in registries:
        locations = [registry.get("prefix", ""), registry.get("location", "")]
        locations += [mirror.get("location", "") for mirror in registry.get("mirror", [])]
        for location in locations:
            if location == "ghcr.io" or location.startswith(
                ("ghcr.io/smores56", "ghcr.io/project-zot")
            ):
                return False
            if "smores56" in location or "project-zot" in location:
                return False
    return True


def run(ctx: Context, report: Report) -> None:
    zot_ref = ctx.tooling("quadlet-images", "app-image-ref", "zot").stdout.strip()
    report.check("the Zot config is tracked", ctx.nonempty(ZOT_CONFIG))
    report.check("the Zot Quadlet is tracked", ctx.nonempty(ZOT_QUADLET))
    if ctx.is_file(ZOT_CONFIG):
        config = _json_object(ctx, ZOT_CONFIG)
        http = config.get("http", {})
        compat = http.get("compat", []) if isinstance(http, dict) else []
        report.check(
            "Zot keeps Docker media types and upstream digests as-is", "docker2s2" in compat
        )
        report.check(
            "the deprecated preserveDigest key is absent", ctx.lacks('"preserveDigest"', ZOT_CONFIG)
        )
        sync = config.get("extensions", {}).get("sync", {}).get("registries", [])
        report.check(
            "Zot rechecks cached tags every 15 minutes",
            bool(sync) and all(entry.get("manifestCheckInterval") == "15m" for entry in sync),
        )
        policies = config.get("storage", {}).get("retention", {}).get("policies", [])
        report.check(
            "Zot keeps a tag only while it is pulled within 7 days",
            any(
                "168h" in keep.get("pulledWithin", [])
                for policy in policies
                for keep in policy.get("keepTags", [])
            ),
        )
        report.check(
            "Zot keeps untagged content only while it is pulled within 7 days",
            any(
                "168h" in policy.get("keepUntagged", {}).get("pulledWithin", [])
                for policy in policies
            ),
        )
        report.check("Zot runs garbage collection", config.get("storage", {}).get("gc") is True)
        prefixes = [
            content.get("prefix") for registry in sync for content in registry.get("content", [])
        ]
        for prefix in (
            "/valkey/valkey",
            "/koalilla/opds-server",
            "/henrygd/beszel",
            "/henrygd/beszel-agent",
            "/syncthing/syncthing",
            "/navidrome/navidrome",
            "/creativeprojects/resticprofile",
            "/chromedp/headless-shell",
            "/library/postgres",
            "/immich-app/immich-server",
            "/immich-app/immich-machine-learning",
            "/immich-app/postgres",
            "/ggml-org/llama.cpp",
        ):
            report.check(f"Zot syncs {prefix}", prefix in prefixes)
    report.check("the Zot mirror config is tracked", ctx.nonempty(ZOT_REGISTRIES))
    report.check(
        "the Zot mirror config parses as TOML",
        _parses_toml(ctx),
    )
    for prefix, mirror in (
        ("docker.io", "127.0.0.1:5000/docker-images"),
        ("ghcr.io/immich-app", "127.0.0.1:5000/ghcr-images/immich-app"),
        ("ghcr.io/ggml-org", "127.0.0.1:5000/ghcr-images/ggml-org"),
    ):
        report.check(
            f"{prefix} tries Zot before the primary registry",
            _mirror_matches(ctx, prefix, mirror),
        )
    report.check("the mirror config leaves the built and Zot namespaces direct", _excludes_ok(ctx))
    report.check(
        "the Zot Quadlet names the direct upstream image",
        ctx.has_line(f"Image={zot_ref}", ZOT_QUADLET),
    )
    report.check("Zot re-resolves its tag", ctx.has_line("AutoUpdate=registry", ZOT_QUADLET))
    report.check(
        "Zot publishes only on the host loopback",
        ctx.has_line("PublishPort=127.0.0.1:5000:5000", ZOT_QUADLET),
    )
    report.check(
        "Zot caches on tank/cache", ctx.has_line(f"Volume={ZOT_CACHE}:/var/lib/zot:Z", ZOT_QUADLET)
    )
    report.check(
        "Zot mounts its component config",
        ctx.has_line(
            "Volume=/var/lib/materia/components/zot/config.json:/etc/zot/config.json:ro,z",
            ZOT_QUADLET,
        ),
    )
    report.check(
        "Zot requires the cache readiness unit",
        ctx.has_line_re(ZOT_QUADLET, r"^Requires=.*zfs-ready@cache\.service"),
    )
    report.check(
        "Zot starts after the cache readiness unit",
        ctx.has_line_re(ZOT_QUADLET, r"^After=.*zfs-ready@cache\.service"),
    )
    report.check(
        "the zot component manifest declares its service",
        ctx.has('Service = "zot.service"', f"{MATERIA}/zot/MANIFEST.toml"),
    )
    report.check(
        "tmpfiles creates the Zot cache",
        ctx.has_line(
            f"d {ZOT_CACHE} 0750 root root -",
            "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        ),
    )
    policy = ctx.render_policy()
    docker = policy.get("transports", {}).get("docker", {})
    report.check(
        "policy allows the exact Zot image",
        _first_type(docker.get("ghcr.io/project-zot/zot")) == "insecureAcceptAnything",
    )
    for repo in (
        "docker.io/valkey/valkey",
        "docker.io/koalilla/opds-server",
        "docker.io/henrygd/beszel",
        "docker.io/henrygd/beszel-agent",
        "docker.io/syncthing/syncthing",
        "docker.io/navidrome/navidrome",
        "docker.io/creativeprojects/resticprofile",
        "docker.io/chromedp/headless-shell",
        "docker.io/library/postgres",
        "ghcr.io/immich-app/immich-server",
        "ghcr.io/immich-app/immich-machine-learning",
        "ghcr.io/immich-app/postgres",
        "ghcr.io/ggml-org/llama.cpp",
        "ghcr.io/jdx/mbx-cache",
        "cr.agentgateway.dev/agentgateway",
        "ghcr.io/warp-tech/warpgate",
    ):
        report.check(
            f"policy allows the exact upstream repository {repo}",
            _first_type(docker.get(repo)) == "insecureAcceptAnything",
        )
    report.check("policy has no broad docker.io entry", docker.get("docker.io") is None)
    report.check("policy has no broad ghcr.io entry", docker.get("ghcr.io") is None)
    report.check(
        "policy names user-intent refs, not mirror paths",
        not any(key.startswith("127.0.0.1:5000") for key in docker),
    )


def _parses_toml(ctx: Context) -> bool:
    try:
        tomllib.loads(ctx.text(ZOT_REGISTRIES))
    except (ValueError, tomllib.TOMLDecodeError):
        return False
    return True


def _first_type(entries: Any) -> Any:
    if isinstance(entries, list) and entries and isinstance(entries[0], dict):
        return entries[0].get("type")
    return None
