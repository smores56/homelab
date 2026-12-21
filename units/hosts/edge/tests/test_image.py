"""Behavior tests for the edge static checker and its mutation coverage."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from homelab.edge import check

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")


def _copy_path(source: Path, destination: Path) -> None:
    if source.is_dir():
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination, dirs_exist_ok=True, ignore=IGNORE)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


@pytest.fixture(scope="session")
def check_template(tmp_path_factory: pytest.TempPathFactory, repo_root: Path) -> Path:
    base = tmp_path_factory.mktemp("edge-check-template") / "repo"
    for relative in (
        "units/hosts/edge/src",
        "units/hosts/edge/image",
        "units/hosts/edge/state",
        "units/materia/state/components/gateway",
        "units/platform/state",
        "units/platform/src/homelab/platform",
        "units/tooling/src",
    ):
        _copy_path(repo_root / relative, base / relative)
    for relative in (
        "units/hosts/edge/runbook.md",
        "units/hosts/edge/README.md",
        "units/hosts/edge/unit.toml",
        "units/hosts/edge/pyproject.toml",
        "units/hosts/edge/mise.toml",
    ):
        _copy_path(repo_root / relative, base / relative)
    workflows = base / ".github/workflows"
    workflows.mkdir(parents=True, exist_ok=True)
    (workflows / "ci.yml").write_text(
        "name: ci\non:\n  pull_request:\njobs:\n  check:\n    steps:\n      - run: mise run check\n",
        encoding="utf-8",
    )
    (workflows / "publish-bootc.yml").write_text(
        "# fixture reusable bootc publish definition\nenv:\n  BASE_DIGEST: ${{ env.BASE_DIGEST }}\n",
        encoding="utf-8",
    )
    return base


@pytest.fixture
def check_fixture(check_template: Path, tmp_path: Path) -> Path:
    destination = tmp_path / "repo"
    shutil.copytree(check_template, destination, ignore=IGNORE)
    return destination


def run_check(repo: Path, *, root: Path | None = None, lint: str = "no") -> tuple[int, str]:
    output: list[str] = []
    code = check.run_checks(
        repo,
        root=root,
        lint=lint,
        emitter=output.append,
    )
    return code, "\n".join(output)


def _mutate(repo: Path, path: str, operation: str, *arguments: str) -> None:
    target = repo / path
    if operation == "touch":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
        return
    if operation == "append":
        text = target.read_text(encoding="utf-8")
        separator = "" if not text or text.endswith("\n") else "\n"
        target.write_text(f"{text}{separator}{arguments[0]}\n", encoding="utf-8")
        return
    if operation == "sub":
        text = target.read_text(encoding="utf-8")
        updated, count = re.subn(
            arguments[0],
            arguments[1],
            text,
            flags=re.MULTILINE,
        )
        assert count > 0, f"mutation pattern {arguments[0]!r} did not match {path}"
        target.write_text(updated, encoding="utf-8")
        return
    raise AssertionError(f"unknown mutation operation: {operation}")


MUTATIONS = [
    (
        "caddy stop validation",
        "the Caddyfile validates at build and before every start",
        "units/hosts/edge/state/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf",
        "sub",
        r"^ExecStartPre=/usr/bin/caddy validate[^\n]*\n?",
        "",
    ),
    (
        "caddy p384 key dropped",
        "every public name requests a P-384 certificate",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*key_type p384$\n?",
        "",
    ),
    (
        "caddy tls floor dropped",
        "every public name requests a P-384 certificate",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*protocols tls1\.2 tls1\.3$\n?",
        "",
    ),
    (
        "photos renamed",
        "Caddy serves photos.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^photos\.sammohr\.dev",
        "photos.example.dev",
    ),
    (
        "opds renamed",
        "Caddy serves opds.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^opds\.sammohr\.dev",
        "opds.example.dev",
    ),
    (
        "mta-sts renamed",
        "Caddy serves mta-sts.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^mta-sts\.sammohr\.dev",
        "mta-sts.example.dev",
    ),
    (
        "mta-sts wrong mx",
        "the MTA-STS name serves the edge policy and nothing else",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^mx: us1-smtp\.messagingengine\.com$",
        "mx: mail.example.com",
    ),
    (
        "mta-sts answers every path",
        "the MTA-STS name serves the edge policy and nothing else",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*respond 404$\n?",
        "",
    ),
    (
        "mta-sts status 500",
        "the MTA-STS name serves the edge policy and nothing else",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^POLICY$",
        "POLICY 500",
    ),
    (
        "mta-sts second mx",
        "the MTA-STS name serves the edge policy and nothing else",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^mx: us1-smtp\.messagingengine\.com$",
        "mx: us1-smtp.messagingengine.com\nmx: mail.example.com",
    ),
    (
        "recovery renamed",
        "Caddy serves recovery.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^recovery\.sammohr\.dev",
        "recovery.example.dev",
    ),
    (
        "bootstrap renamed",
        "Caddy serves bootstrap.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^bootstrap\.sammohr\.dev",
        "bootstrap.example.dev",
    ),
    (
        "bootstrap redirect drifts",
        "the bootstrap name redirects to the user bootstrap script",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"units/dotfiles/engine/state/scripts/bootstrap\.sh 302",
        "units/dotfiles/engine/state/scripts/other.sh 302",
    ),
    (
        "apex renamed",
        "Caddy serves sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^sammohr\.dev \{",
        "sammohr.example.dev {",
    ),
    (
        "apex wrong root",
        "the apex serves the personal-site bytes",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"root \* /var/lib/materia/components/gateway/site",
        "root * /srv/public",
    ),
    (
        "apex stops serving files",
        "the apex serves the personal-site bytes",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*file_server$\n?",
        "",
    ),
    (
        "apex drops csp",
        "the apex serves the personal-site bytes",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^.*Content-Security-Policy.*\n?",
        "",
    ),
    (
        "resume renamed",
        "Caddy serves resume.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^resume\.sammohr\.dev",
        "resume.example.dev",
    ),
    (
        "resume permanent redirect",
        "the resume name redirects to the release asset",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"samuel-mohr-resume\.pdf 302",
        "samuel-mohr-resume.pdf 301",
    ),
    (
        "resume other asset",
        "the resume name redirects to the release asset",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"releases/latest/download/samuel-mohr-resume\.pdf",
        "releases/latest/download/other.pdf",
    ),
    (
        "keyboards renamed",
        "Caddy serves keyboards.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^keyboards\.sammohr\.dev",
        "keyboards.example.dev",
    ),
    (
        "www renamed",
        "Caddy serves www.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^www\.sammohr\.dev",
        "www.example.dev",
    ),
    (
        "keyboards temporary redirect",
        "the keyboards name redirects to the repository",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"smores56/keyboards 301",
        "smores56/keyboards 302",
    ),
    (
        "keyboards other repo",
        "the keyboards name redirects to the repository",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"smores56/keyboards",
        "smores56/other",
    ),
    (
        "www temporary redirect",
        "the www name redirects to the apex, path preserved",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"sammohr\.dev\{uri\} 301",
        "sammohr.dev{uri} 302",
    ),
    (
        "www other host",
        "the www name redirects to the apex, path preserved",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"https://sammohr\.dev\{uri\}",
        "https://example.dev{uri}",
    ),
    (
        "immich host proxy",
        "Caddy proxies Immich to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy \{\$IMMICH_UPSTREAM\}",
        "reverse_proxy https://smortress.example",
    ),
    (
        "opds host proxy",
        "Caddy proxies OPDShelf to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy \{\$OPDS_UPSTREAM\}",
        "reverse_proxy https://smortress.example",
    ),
    (
        "recovery auth leaves loopback",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"forward_auth 127\.0\.0\.1:9898",
        "forward_auth 127.0.0.1:9999",
    ),
    (
        "recovery view proxied to reader",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy 127\.0\.0\.1:3923",
        "reverse_proxy 127.0.0.1:9898",
    ),
    (
        "recovery lock stops reaching reader",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy 127\.0\.0\.1:9898",
        "reverse_proxy 127.0.0.1:9999",
    ),
    (
        "recovery file_server returns",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"handle /lock \{",
        "file_server\n\thandle /lock {",
    ),
    (
        "recovery raw handler returns",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"/lock",
        "/raw",
    ),
    (
        "recovery tar handler returns",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"/lock",
        "/tar",
    ),
    (
        "recovery indexable",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^.*X-Robots-Tag noindex.*\n?",
        "",
    ),
    (
        "http01 challenge returns",
        "Caddy never answers the HTTP-01 challenge",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*disable_http_challenge$\n?",
        "",
    ),
    (
        "admin api returns",
        "Caddy has no admin API",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^[ \t]*admin off[ \t]*$\n?",
        "",
    ),
    (
        "cache renamed",
        "Caddy serves cache.sammohr.dev",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^cache\.sammohr\.dev",
        "cache.example.dev",
    ),
    (
        "cache host proxy",
        "Caddy proxies the remote cache to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy \{\$CACHE_UPSTREAM\}",
        "reverse_proxy https://smortress.example",
    ),
    (
        "cache auth gate added",
        "Caddy proxies the remote cache to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"reverse_proxy \{\$CACHE_UPSTREAM\}",
        "forward_auth 127.0.0.1:9898\n\treverse_proxy {$CACHE_UPSTREAM}",
    ),
    (
        "cache strips authorization",
        "Caddy proxies the remote cache to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^([ \t]*)header X-Robots-Tag noindex$",
        r"\1header X-Robots-Tag noindex\n\1header_up -Authorization",
    ),
    (
        "cache compresses blobs",
        "Caddy proxies the remote cache to the Service upstream",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^([ \t]*)header X-Robots-Tag noindex$",
        r"\1header X-Robots-Tag noindex\n\1encode zstd gzip",
    ),
    (
        "eleventh public name",
        "Caddy serves exactly the ten public names",
        "units/materia/state/components/gateway/Caddyfile",
        "append",
        "extra.sammohr.dev {",
    ),
    (
        "site proxies 443",
        "no site proxies 443",
        "units/materia/state/components/gateway/Caddyfile",
        "append",
        ":443 {",
    ),
    (
        "plain http site",
        "no site answers plain HTTP",
        "units/materia/state/components/gateway/Caddyfile",
        "append",
        "http://photos.sammohr.dev {",
    ),
    (
        "port 80 redirect returns",
        "Caddy never binds port 80",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^.*auto_https disable_redirects.*\n?",
        "",
    ),
    (
        "operator env file in image",
        "the Caddy environment file is the operator's, at /etc/caddy/site.env",
        "units/hosts/edge/state/rootfs/etc/caddy/site.env",
        "touch",
    ),
    (
        "unit stops reading env file",
        "the Caddy environment file is the operator's, at /etc/caddy/site.env",
        "units/hosts/edge/state/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf",
        "sub",
        r"^EnvironmentFile=/etc/caddy/site\.env$\n?",
        "",
    ),
    (
        "caddyfile under etc",
        "the Caddyfile ships outside /etc",
        "units/hosts/edge/state/rootfs/etc/caddy/Caddyfile",
        "touch",
    ),
    (
        "default zone becomes public",
        "the default firewalld zone is drop",
        "units/hosts/edge/src/homelab/edge/firewall.py",
        "sub",
        r'DEFAULT_ZONE = "drop"',
        'DEFAULT_ZONE = "public"',
    ),
    (
        "public zone gains ssh service",
        "the public zone carries no service",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/public.xml",
        "append",
        '<service name="ssh"/>',
    ),
    (
        "public zone opens 80",
        "443 is the only public service",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/public.xml",
        "append",
        '<port port="80" protocol="tcp"/>',
    ),
    (
        "wireguard port tcp",
        "41641/udp is open for a direct WireGuard path",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/public.xml",
        "sub",
        r'port="41641" protocol="udp"',
        'port="41641" protocol="tcp"',
    ),
    (
        "public zone opens 22",
        "22 is never accepted from a public interface",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/public.xml",
        "append",
        '<port port="22" protocol="tcp"/>',
    ),
    (
        "tailscale0 unbound",
        "the tailnet interface is the only interface accepted",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/tailscale.xml",
        "sub",
        r'^[ \t]*<interface name="tailscale0"/>[ \t]*\n?',
        "",
    ),
    (
        "icmp echo blocked",
        "the public zone accepts ICMP echo, by block inversion",
        "units/hosts/edge/state/rootfs/usr/share/homelab/firewalld/zones/public.xml",
        "sub",
        r'^[ \t]*<icmp-block name="echo-request"/>[ \t]*\n?',
        "",
    ),
    (
        "zones not parsed at build",
        "the shipped zones are parsed by firewalld at build",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^.*firewall-offline-cmd --check-config.*\n?",
        "",
    ),
    (
        "sshd accepts password",
        "sshd refuses passwords",
        "units/hosts/edge/state/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf",
        "sub",
        r"^PasswordAuthentication no$",
        "PasswordAuthentication yes",
    ),
    (
        "root password login",
        "sshd refuses a root password login",
        "units/hosts/edge/state/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf",
        "sub",
        r"^PermitRootLogin prohibit-password$",
        "PermitRootLogin yes",
    ),
    (
        "firewall unit not enabled",
        "every unit the edge needs is enabled",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^[ \t]*firewall-public\.service[^\n]*\n?",
        "",
    ),
    (
        "auth key enters image",
        "no secret, key or operator file is in the image",
        "units/hosts/edge/state/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf",
        "append",
        "tskey-auth-k123CNTRL-0123456789abcdef",
    ),
    (
        "base becomes latest",
        "the base is a stream tag and the build records its digest",
        "units/platform/state/pins.env",
        "sub",
        r"^EDGE_TAG=stable$",
        "EDGE_TAG=latest",
    ),
    (
        "base becomes digest",
        "the base is a stream tag and the build records its digest",
        "units/platform/state/pins.env",
        "sub",
        r"^EDGE_TAG=stable$",
        "EDGE_TAG=stable@sha256:" + "0" * 64,
    ),
    (
        "no pull request workflow",
        "a pull_request workflow runs this checker on the edge tree",
        ".github/workflows/ci.yml",
        "sub",
        r"^  pull_request:\n?",
        "",
    ),
    (
        "image update timer not enabled",
        "the daily image update ships",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^[ \t]*image-update\.timer[^\n]*\n?",
        "",
    ),
    (
        "deploy-page shim uses removed tooling path",
        "the daily image update ships",
        "units/hosts/edge/state/rootfs/usr/libexec/deploy-page",
        "sub",
        r"exec /usr/libexec/homelab/venv/bin/python -m homelab\.tooling\.cli deploy-page",
        "exec env PYTHONPATH=/usr/lib/homelab/tooling-src python3 -m homelab.tooling.cli deploy-page",
    ),
    (
        "edge policy copies unrendered base",
        "the image ships the rendered containers signature policy",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"/tmp/containers/render-policy\.sh server >/etc/containers/policy\.json",
        "cp /tmp/containers/policy.json /etc/containers/policy.json",
    ),
    (
        "edge policy loses materia trust",
        "the image ships the rendered containers signature policy",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"ghcr\.io/stryan/materia",
        "ghcr.io/stryan/other",
    ),
    (
        "image update timer poll",
        "the daily image update ships",
        "units/platform/state/hosts.d/edge.env",
        "sub",
        r"^PLANE_ONCALENDAR=.*$",
        'PLANE_ONCALENDAR="*-*-* *:0/15:00"',
    ),
    (
        "edge stops applying update",
        "the daily image update ships",
        "units/platform/state/hosts.d/edge.env",
        "sub",
        r'^PLANE_UPGRADE_ARGS=" --apply --soft-reboot=auto"$',
        'PLANE_UPGRADE_ARGS=""',
    ),
    (
        "soft reboot required",
        "the daily image update ships",
        "units/platform/state/hosts.d/edge.env",
        "sub",
        r"--soft-reboot=auto",
        "--soft-reboot=required",
    ),
    (
        "restart is failure again",
        "the daily image update ships",
        "units/platform/state/systemd/units/image-update.service.in",
        "sub",
        r"^SuccessExitStatus=SIGTERM$\n?",
        "",
    ),
    (
        "vendor timer not masked",
        "the daily image update ships",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"systemctl mask rpm-ostreed-automatic\.timer bootc-fetch-apply-updates\.timer",
        "systemctl mask rpm-ostreed-automatic.timer",
    ),
    (
        "caddy storage directory not created",
        "every path the units name is created before boot",
        "units/hosts/edge/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "sub",
        r"^d /var/lib/caddy [^\n]*\n?",
        "",
    ),
    (
        "unit names uncreated path",
        "every path the units name is created before boot",
        "units/platform/state/systemd/units/image-update.service.in",
        "append",
        "ReadWritePaths=/var/lib/nothere",
    ),
    (
        "caddy unit stops naming storage",
        "every path the units name is created before boot",
        "units/hosts/edge/state/rootfs/usr/lib/systemd/system/caddy.service.d/10-homelab.conf",
        "sub",
        r"^ReadWritePaths=/var/lib/caddy$\n?",
        "",
    ),
    (
        "unit paths row missing",
        "every path the units name is created before boot",
        "units/hosts/edge/state/unit-paths.tsv",
        "sub",
        r"^/var/lib/caddy\t[^\n]*\n?",
        "",
    ),
    (
        "runbook operator anchor broken",
        "every path the units name is created before boot",
        "units/hosts/edge/runbook.md",
        "sub",
        r"^## Bootstrap the fresh edge$",
        "## Bootstrap the edge",
    ),
    (
        "copyparty view writable",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r"/run/recovery/view::r",
        "/run/recovery/view::rw",
    ),
    (
        "copyparty reads credentials",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r" --no-bauth",
        "",
    ),
    (
        "copyparty indexes view",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r" -v /run/recovery/view::r",
        " -e2dsa -v /run/recovery/view::r",
    ),
    (
        "copyparty thumbnails in view",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r" --no-thumb",
        "",
    ),
    (
        "copyparty history inside view",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r"--hist /var/lib/copyparty/hist",
        "--hist /run/recovery/view/.hist",
    ),
    (
        "copyparty renders html",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r" --no-html",
        "",
    ),
    (
        "copyparty leaves loopback",
        "the copyparty unit serves the view read-only from loopback",
        "units/materia/state/components/gateway/copyparty.service",
        "sub",
        r"-i 127\.0\.0\.1",
        "-i 0.0.0.0",
    ),
    (
        "gate forwards family password",
        "Caddy serves the recovery view from the local file server",
        "units/materia/state/components/gateway/Caddyfile",
        "sub",
        r"^.*header_up -Authorization.*\n?",
        "",
    ),
    (
        "reader private mount namespace",
        "the reader mounts the view where the file server can see it",
        "units/materia/state/components/gateway/recovery.service",
        "append",
        "ProtectSystem=strict",
    ),
    (
        "run chain broken",
        "the Containerfile RUN chains are intact",
        "units/hosts/edge/image/Containerfile",
        "append",
        "    echo orphaned",
    ),
    (
        "component drops apply script",
        "the gateway component owns the runtime state",
        "units/materia/state/components/gateway/MANIFEST.toml",
        "sub",
        r'^Scripts = \["caddy-apply\.sh"\]$\n?',
        "",
    ),
    (
        "component drops service",
        "the gateway component owns the runtime state",
        "units/materia/state/components/gateway/MANIFEST.toml",
        "sub",
        r'^Service = "recovery\.service"$\n?',
        "",
    ),
    (
        "image copies component",
        "the gateway component owns the runtime state",
        "units/hosts/edge/image/Containerfile",
        "append",
        "COPY units/materia/state/components/gateway/ /usr/share/homelab/edge/",
    ),
    (
        "edge sysext payload returns",
        "the edge sysext and its baseline DDI are absent",
        "units/hosts/edge/state/sysext/payload.tsv",
        "touch",
    ),
    (
        "edge sysext workflow returns",
        "the edge sysext and its baseline DDI are absent",
        ".github/workflows/publish-edge-sysext.yml",
        "touch",
    ),
    (
        "edge sysext facts return",
        "the edge sysext and its baseline DDI are absent",
        "units/platform/state/hosts.d/edge.env",
        "append",
        "SYSEXT_NAME=edge",
    ),
    (
        "signed sysext dropin returns",
        "the edge sysext and its baseline DDI are absent",
        "units/hosts/edge/state/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf",
        "touch",
    ),
    (
        "baseline ddi returns",
        "the edge sysext and its baseline DDI are absent",
        "units/hosts/edge/image/Containerfile",
        "append",
        "COPY build/baseline/ /run/build/baseline/",
    ),
    (
        "first sync marker removed",
        "greenboot waits for the first successful Materia sync",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync\.complete$\n?",
        "",
    ),
    (
        "greenboot not ordered",
        "greenboot waits for the first successful Materia sync",
        "units/hosts/edge/state/rootfs/usr/lib/systemd/system/greenboot-healthcheck.service.d/10-materia.conf",
        "sub",
        r"^After=gateway-update\.service$\n?",
        "",
    ),
    (
        "controller timer not enabled",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^[ \t]*gateway-update\.timer[^\n]*\n?",
        "",
    ),
    (
        "image enables component unit",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^      firewall-zones\.service",
        "      copyparty.service \\\n      firewall-zones.service",
    ),
    (
        "tmpfiles writes component wants",
        "the file server and reader units start from the Materia component",
        "units/hosts/edge/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "append",
        "L /etc/systemd/system/multi-user.target.wants/recovery.service - - - - "
        "/usr/lib/systemd/system/recovery.service",
    ),
    (
        "materia scripts label removed",
        "the file server and reader units start from the Materia component",
        "units/hosts/edge/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "sub",
        r"^Z /var/lib/materia/scripts[^\n]*\n?",
        "",
    ),
    (
        "controller hostname changed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"MATERIA_HOSTNAME=smoresnet",
        "MATERIA_HOSTNAME=elsewhere",
    ),
    (
        "controller source subpath changed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"MATERIA_SOURCE_SUBPATH=units/materia/state",
        "MATERIA_SOURCE_SUBPATH=units/other/state",
    ),
    (
        "controller source cache seed removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^ExecStartPre=/usr/bin/bash -c [^\n]*\n?",
        "",
    ),
    (
        "edge image drops git-core",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"policycoreutils git-core;",
        "policycoreutils;",
    ),
    (
        "controller sops attributes removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^[ \t]*--env MATERIA_ATTRIBUTES=sops[^\n]*\n?",
        "",
    ),
    (
        "controller sops base dir removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^[ \t]*--env MATERIA_SOPS__BASE_DIR=secrets[^\n]*\n?",
        "",
    ),
    (
        "controller sops vault removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^[ \t]*--env MATERIA_SOPS__VAULTS=vault\.yml[^\n]*\n?",
        "",
    ),
    (
        "controller age key file removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^[ \t]*--env SOPS_AGE_KEY_FILE=[^\n]*\n?",
        "",
    ),
    (
        "controller age mount removed",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/systemd/gateway-update.service",
        "sub",
        r"^[ \t]*--volume /var/lib/homelab/age:/run/materia-age:ro[^\n]*\n?",
        "",
    ),
    (
        "age identity directory not created",
        "the image keeps the boot contract and delegates component units",
        "units/hosts/edge/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "sub",
        r"^d /var/lib/homelab/age [^\n]*\n?",
        "",
    ),
    (
        "python base stage replaced",
        "the image consumes the shared Python runtime and workspace venv",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"FROM \$\{PYTHON_BASE_IMAGE\} AS python-runtime",
        "FROM scratch AS python-runtime",
    ),
    (
        "uv sync flags dropped",
        "the image consumes the shared Python runtime and workspace venv",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"uv sync --frozen --package homelab-edge --no-dev --no-editable",
        "uv sync --package homelab-edge",
    ),
    (
        "distro python installed",
        "the image consumes the shared Python runtime and workspace venv",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"fuse3 bzip2 policycoreutils",
        "fuse3 python3 bzip2 policycoreutils",
    ),
    (
        "build stops proving copyparty",
        "the build proves the shipped copyparty serves the view",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"^.*copyparty-smoke.*\n?",
        "",
    ),
    (
        "smoke mounts view writable",
        "the build proves the shipped copyparty serves the view",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r'::r"',
        '::rw"',
    ),
    (
        "smoke stops disabling thumbnails",
        "the build proves the shipped copyparty serves the view",
        "units/hosts/edge/image/Containerfile",
        "sub",
        r"--no-thumb ",
        "",
    ),
]


@pytest.mark.parametrize(
    ("fragment", "path", "operation", "arguments"),
    [
        pytest.param(entry[1], entry[2], entry[3], tuple(entry[4:]), id=entry[0])
        for entry in MUTATIONS
    ],
)
def test_checker_refuses_mutation(
    check_fixture: Path,
    fragment: str,
    path: str,
    operation: str,
    arguments: tuple[str, ...],
) -> None:
    _mutate(check_fixture, path, operation, *arguments)
    code, output = run_check(check_fixture)
    assert code == 1, output
    assert f"FAIL {fragment}" in output


def test_checker_passes_on_committed_unit_tree(check_fixture: Path) -> None:
    code, output = run_check(check_fixture)
    assert code == 0, output
    assert "FAIL" not in output
    assert "0 failed" in output
    assert "skip bootc container lint (disabled by --no-lint)" in output


def test_checker_runs_against_shipped_rootfs_without_repository(
    repo_root: Path,
    render_plane,
    tmp_path: Path,
) -> None:
    image = tmp_path / "image"
    shutil.copytree(
        repo_root / "units/hosts/edge/state/rootfs",
        image,
        ignore=IGNORE,
    )
    render_plane(image / "usr/lib/systemd/system")
    empty_repo = tmp_path / "no-repository"
    empty_repo.mkdir()
    code, output = run_check(empty_repo, root=image, lint="no")
    assert code == 0, output
    assert "skip the base is a stream tag" in output
    assert "skip no secret, key or operator file is in the image" in output
    assert "skip the shipped zones are parsed by firewalld at build" in output


def test_edge_ignition_keeps_operator_key_and_adds_warpgate_root_key(repo_root: Path) -> None:
    butane = (repo_root / "units/hosts/edge/state/ignition/edge.bu").read_text(encoding="utf-8")
    assert "ssh_authorized_keys_local:" in butane
    assert "- units/platform/state/ssh/authorized-keys.d/smores" in butane
    assert "- units/platform/state/ssh/authorized-keys.d/warpgate" in butane
    assert butane.index("authorized-keys.d/smores") < butane.index("authorized-keys.d/warpgate")

    rendered_text = (repo_root / "units/hosts/edge/state/ignition/edge.json").read_text(
        encoding="utf-8"
    )
    for forbidden in (
        "PRIVATE KEY",
        "AGE-SECRET-KEY",
        "tskey-",
        "$6$",
        "sops:",
        "passwordHash",
    ):
        assert forbidden not in rendered_text, forbidden
    rendered = json.loads(rendered_text)
    users = rendered["passwd"]["users"]
    assert [user["name"] for user in users] == ["root"]
    assert "passwordHash" not in users[0]
    smores = (
        (repo_root / "units/platform/state/ssh/authorized-keys.d/smores")
        .read_text(encoding="utf-8")
        .strip()
    )
    warpgate = (
        (repo_root / "units/platform/state/ssh/authorized-keys.d/warpgate")
        .read_text(encoding="utf-8")
        .strip()
    )
    assert users[0]["sshAuthorizedKeys"] == [smores, warpgate]
    assert "PRIVATE KEY" not in smores + warpgate

    dropin = (
        repo_root / "units/hosts/edge/state/rootfs/etc/ssh/sshd_config.d/05-edge-hardening.conf"
    ).read_text(encoding="utf-8")
    directive_lines = [
        line.strip()
        for line in dropin.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    for expected in (
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin prohibit-password",
        "PermitEmptyPasswords no",
        "PubkeyAuthentication yes",
        "AllowAgentForwarding no",
    ):
        assert expected in directive_lines, expected
    assert "PermitRootLogin yes" not in directive_lines
    assert "PasswordAuthentication yes" not in directive_lines


def test_checker_cli_parses_help_and_rejects_bad_root() -> None:
    assert check.main(["--help"]) == 0
    assert check.main(["--bogus"]) == 2
    assert check.main(["--root", "/definitely/not/here"]) == 2
