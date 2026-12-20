"""Prove the fleet answers on every name it publishes, in one run and one verdict."""

from __future__ import annotations

import io
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from . import verify_caa
from ._common import env_default, run

PROG = "verify-fleet"
PHOTOS = "photos.sammohr.dev"
OPDS = "opds.sammohr.dev"
RECOVERY = "recovery.sammohr.dev"
WANT_CLASS = {
    "immich": "2",
    "navidrome": "3",
    "assistant": "2",
    "sync": "2",
    "opds": "4",
}
TAILNET_APPS = ("immich", "navidrome", "assistant", "sync", "opds")
TAILNET_RANGE = "100.64.0.0/10"


def _say_ok(message: str) -> None:
    print(f"ok   {message}")


def _say_bad(message: str, detail: str = "") -> None:
    print(f"FAIL {message}")
    if detail:
        print(f"     {detail}")


def _main(argv: list[str]) -> int:
    dry_run = False
    for arg in argv:
        if arg == "--dry-run":
            dry_run = True
        elif arg in {"-h", "--help"}:
            print(f"usage: {PROG} [--dry-run]")
            return 0
        else:
            print(f"{PROG}: unknown argument {arg}", file=sys.stderr)
            return 2

    timeout_s = env_default("FLEET_TIMEOUT", "10")
    min_days = int(env_default("FLEET_CERT_MIN_DAYS", "14"))
    suffix = env_default("FLEET_TAILNET_SUFFIX", "")
    cafile = env_default("FLEET_CAFILE", "/etc/ssl/certs/ca-certificates.crt")
    tailscale_bin = env_default("TAILSCALE_BIN", "tailscale")
    getent_bin = env_default("GETENT_BIN", "getent")
    curl_bin = env_default("CURL_BIN", "curl")
    openssl_bin = env_default("OPENSSL_BIN", "openssl")

    for tool in (getent_bin, curl_bin, openssl_bin):
        if shutil.which(tool) is None:
            print(f"{PROG}: {tool} is not installed", file=sys.stderr)
            return 2

    if not suffix:
        if shutil.which(tailscale_bin) is None:
            print(
                f"{PROG}: {tailscale_bin} is not installed, and FLEET_TAILNET_SUFFIX is unset",
                file=sys.stderr,
            )
            return 2
        status_proc = run([tailscale_bin, "status", "--json"], capture=True)
        dns = ""
        if status_proc.returncode == 0:
            try:
                document = json.loads(status_proc.stdout or "")
                dns = document.get("Self", {}).get("DNSName", "") or ""
            except (json.JSONDecodeError, AttributeError):
                dns = ""
        if not dns:
            print(
                f"{PROG}: {tailscale_bin} status reported no .Self.DNSName; "
                "set FLEET_TAILNET_SUFFIX",
                file=sys.stderr,
            )
            return 2
        suffix = dns.split(".", 1)[1] if "." in dns else dns
    if suffix.endswith("."):
        suffix = suffix[:-1]
    if "." not in suffix:
        print(
            f"{PROG}: '{suffix}' is not a tailnet suffix like <tailnet>.ts.net",
            file=sys.stderr,
        )
        return 2

    hosts = [
        ("edge", PHOTOS, "immich"),
        ("edge", OPDS, "opds"),
        ("edge", RECOVERY, "recovery"),
        ("tailnet", f"immich.{suffix}", "immich"),
        ("tailnet", f"navidrome.{suffix}", "navidrome"),
        ("tailnet", f"assistant.{suffix}", "assistant"),
        ("tailnet", f"sync.{suffix}", "sync"),
        ("tailnet", f"opds.{suffix}", "opds"),
    ]

    if dry_run:
        print("dry run: no name is contacted")
        print(f"  {'class':<8} {'name':<32} {'app':<10} checks")
        for class_, name, app in hosts:
            if class_ == "edge":
                checks = "TLS, chain, expiry, application signature"
            elif class_ == "tailnet":
                checks = "one tailnet VIP, chain, expiry, status class"
            else:
                checks = ""
            print(f"  {class_:<8} {name:<32} {app:<10} {checks}")
        print(f"  {'caa':<8} {PHOTOS:<32} {'-':<10} the zone's CAA admits the served CA")
        return 0

    passed = 0
    failed = 0

    def ok(message: str) -> None:
        nonlocal passed
        passed += 1
        _say_ok(message)

    def bad(message: str, detail: str = "") -> None:
        nonlocal failed
        failed += 1
        _say_bad(message, detail)

    work = Path(tempfile.mkdtemp(prefix="verify-fleet."))
    try:

        def fetch(url: str, body: Path, header: Path) -> str:
            proc = run(
                [
                    curl_bin,
                    "--silent",
                    "--show-error",
                    "--output",
                    str(body),
                    "--dump-header",
                    str(header),
                    "--max-time",
                    timeout_s,
                    "--write-out",
                    "%{http_code}",
                    url,
                ],
                capture=True,
            )
            return (proc.stdout or "").rstrip("\n")

        def check_certificate(name: str) -> None:
            proc = run(
                [
                    openssl_bin,
                    "s_client",
                    "-connect",
                    f"{name}:443",
                    "-servername",
                    name,
                    "-verify_hostname",
                    name,
                    "-CAfile",
                    cafile,
                ],
                capture=True,
                stdin_text="",
            )
            pem = (proc.stdout or "").rstrip("\n")
            if "Verify return code: 0 (ok)" in pem:
                ok(f"{name} presents a certificate that chains to a public root for {name}")
            else:
                bad(
                    f"{name} presents a certificate that chains to a public root for {name}",
                    f"s_client could not verify {name} against {cafile}",
                )
                return
            expiry = run(
                [
                    openssl_bin,
                    "x509",
                    "-noout",
                    "-checkend",
                    str(min_days * 86400),
                ],
                capture=True,
                stdin_text=pem + "\n",
            )
            if expiry.returncode == 0:
                ok(f"{name}'s certificate is valid for {min_days} more days")
            else:
                bad(
                    f"{name}'s certificate is valid for {min_days} more days",
                    f"the certificate expires within {min_days} days",
                )

        def addresses(name: str) -> list[str]:
            proc = run([getent_bin, "ahostsv4", name], capture=True)
            found = {line.split()[0] for line in (proc.stdout or "").splitlines() if line.split()}
            return sorted(found)

        def in_tailnet(address: str) -> bool:
            match = re.match(r"^100\.([0-9]{1,3})\.", address)
            if match is None:
                return False
            return 64 <= int(match.group(1)) <= 127

        def probe_edge(name: str, app: str) -> None:
            body = work / "body"
            header = work / "hdr"
            code = fetch(f"https://{name}/", body, header)
            if re.fullmatch(r"(2|3)[0-9][0-9]", code) or code == "401":
                ok(f"{name} answers over TLS ({code})")
            else:
                bad(f"{name} answers over TLS", f"got '{code}'")
            check_certificate(name)

            if app == "immich":
                path = "/wallpapers/"
                code = fetch(f"https://{name}{path}", body, header)
                body_text = (
                    body.read_text(encoding="utf-8", errors="replace") if body.is_file() else ""
                )
                if code == "200" and "<html" in body_text:
                    ok(f"{path} answers as Immich on {name}")
                else:
                    snippet = body_text[:60].replace("\n", "")
                    bad(f"{path} answers as Immich on {name}", f"got '{code}' and '{snippet}'")
            elif app == "opds":
                path = "/wallpapers/"
                code = fetch(f"https://{name}{path}", body, header)
                header_text = (
                    header.read_text(encoding="utf-8", errors="replace") if header.is_file() else ""
                )
                if code == "401" and re.search(r"(?im)^www-authenticate:", header_text):
                    ok(f"{path} answers as OPDShelf's auth on {name}")
                else:
                    bad(f"{path} answers as OPDShelf's auth on {name}", f"got '{code}'")
            elif app == "recovery":
                header_text = (
                    header.read_text(encoding="utf-8", errors="replace") if header.is_file() else ""
                )
                if code == "401" and re.search(
                    r'(?im)^www-authenticate: *Basic realm="Smores recovery"', header_text
                ):
                    ok(f"{name} answers with the recovery reader's Basic challenge")
                else:
                    auth_lines = [
                        line.replace("\r", "")
                        for line in header_text.splitlines()
                        if line.lower().startswith("www-authenticate:")
                    ]
                    bad(
                        f"{name} answers with the recovery reader's Basic challenge",
                        f"got '{code}' and '{chr(10).join(auth_lines)}'",
                    )

        vip: dict[str, str] = {}

        def probe_tailnet(name: str, app: str) -> None:
            addrs = addresses(name)
            if not addrs:
                bad(f"{name} resolves", f"no A record for {name}")
                return
            if len(addrs) > 1:
                bad(f"{name} resolves to one address", f"got {' '.join(addrs)}")
                return
            vip[name] = addrs[0]
            if in_tailnet(vip[name]):
                ok(f"{name} resolves into the tailnet ({vip[name]})")
            else:
                bad(
                    f"{name} resolves into the tailnet",
                    f"got '{vip[name]}', which is not in {TAILNET_RANGE}",
                )
            check_certificate(name)

            proc = run(
                [
                    curl_bin,
                    "--silent",
                    "--show-error",
                    "--output",
                    "/dev/null",
                    "--max-time",
                    timeout_s,
                    "--write-out",
                    "%{http_code}",
                    f"https://{name}/",
                ],
                capture=True,
            )
            code = (proc.stdout or "").rstrip("\n")
            want = WANT_CLASS[app]
            if re.fullmatch(rf"{want}[0-9][0-9]", code):
                ok(f"{name} answers the {want}xx class ('{code}')")
            else:
                bad(
                    f"{name} answers the {want}xx class",
                    f"got '{code}' (curl exit {proc.returncode}) -- the name did not reach "
                    "the application, or the application did not answer as itself",
                )

        for class_, name, app in hosts:
            if class_ == "edge":
                probe_edge(name, app)
            elif class_ == "tailnet":
                probe_tailnet(name, app)
            else:
                print(f"{PROG}: unknown class {class_}", file=sys.stderr)
                return 2

        if len(vip) != len(TAILNET_APPS):
            bad(
                "all five names resolve to distinct tailnet addresses",
                f"only {len(vip)} of {len(TAILNET_APPS)} names resolved",
            )
        else:
            distinct = len(set(vip.values()))
            if distinct == len(TAILNET_APPS):
                ok("all five names resolve to distinct tailnet addresses")
            else:
                detail = "".join(
                    f"{app}.{suffix}={vip[f'{app}.{suffix}']} " for app in TAILNET_APPS
                )
                bad("all five names resolve to distinct tailnet addresses", detail)

        report = io.StringIO()
        caa_rc = verify_caa.run_check([], out=report, err=report)
        report_text = report.getvalue()
        if caa_rc == 0:
            for line in report_text.splitlines():
                if line.startswith("note "):
                    print(line)
            ok(f"the zone's CAA policy admits the CA behind {PHOTOS}'s certificate")
        else:
            print(report_text, end="" if report_text.endswith("\n") else "\n")
            first_fail = next(
                (
                    line[len("FAIL ") :]
                    for line in report_text.splitlines()
                    if line.startswith("FAIL ")
                ),
                "",
            )
            bad(
                f"the zone's CAA policy admits the CA behind {PHOTOS}'s certificate",
                first_fail,
            )

        print(f"\n{passed} passed, {failed} failed")
        return 1 if failed > 0 else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def command(argv: list[str]) -> int:
    return _main(argv)


COMMANDS = {"verify-fleet": command}
