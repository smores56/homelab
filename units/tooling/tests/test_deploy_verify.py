"""The fleet and CAA probes assert every published name and fail on each leg."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SUFFIX = "tail1234.ts.net"
APPS = ("immich", "navidrome", "assistant", "sync", "opds")
PHOTOS = "photos.sammohr.dev"
OPDS = "opds.sammohr.dev"
RECOVERY = "recovery.sammohr.dev"
GTS_ISSUER = "CN=WE1,O=Google Trust Services,C=US"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.work = tmp_path / "work"
        self.stubs = tmp_path / "stubs"
        self.work.mkdir()
        self.stubs.mkdir()
        for name in ("getent", "curl", "openssl", "dig", "tailscale"):
            (self.work / f"{name}.log").write_text("", encoding="utf-8")
        self._install_stubs()
        self.caa = self.caa_fixture("caa-gts", '0 issue "pki.goog"')

    def _install_stubs(self) -> None:
        write_executable(
            self.stubs / "getent",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_GETENT_LOG"
name=${!#}
vipof() {
    case ${1%%.*} in
        immich) printf '100.122.108.221' ;;
        navidrome) printf '100.122.108.222' ;;
        assistant) printf '100.122.108.223' ;;
        sync) printf '100.122.108.225' ;;
        opds) printf '100.122.108.226' ;;
    esac
}
addr=$(vipof "$name")
case ${STUB_MODE:-} in
    noresolve) exit 2 ;;
    shared) [[ $name == opds.* ]] && addr=$(vipof immich) ;;
    public) addr=203.0.113.7 ;;
esac
printf '%s\n%s\n' "$addr" "$addr"
""",
        )
        write_executable(
            self.stubs / "curl",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_CURL_LOG"
url= body=/dev/null hdr=/dev/null
while (($#)); do
    case $1 in
        --output) body=$2; shift ;;
        --dump-header) hdr=$2; shift ;;
        --*) ;;
        *) url=$1 ;;
    esac
    shift
done
host=${url#https://}
host=${host%%/*}
code=200
printf '%s' '<!doctype html><html class="dark"></html>' >"$body"
printf 'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n' >"$hdr"
case $host in
    immich.*) code=200 ;;
    navidrome.*) code=302 ;;
    assistant.*) code=200 ;;
    sync.*) code=200 ;;
    opds.*) code=401 ;;
esac
tailnet=false
case $host in
    photos.sammohr.dev | opds.sammohr.dev | recovery.sammohr.dev) ;;
    *) tailnet=true ;;
esac
case ${STUB_MODE:-} in
    down)
        if $tailnet; then code=502; else
            case $host in photos.* | recovery.*) code=502 ;; esac
        fi
        ;;
    drained)
        if $tailnet; then
            printf '000'
            exit 28
        fi
        ;;
    redirect303)
        if $tailnet; then
            case $host in immich.* | sync.* | assistant.* | opds.*) ;; *) code=303 ;; esac
        fi
        ;;
    swap)
        if $tailnet; then case $host in opds.*) code=200 ;; esac; fi
        ;;
    leak)
        if [[ $url == "https://photos.sammohr.dev/wallpapers/" ]]; then
            printf '%s' '<!doctype html><pre><a href="Reddit-Wallpapers/">x</a></pre>' >"$body"
        fi
        ;;
esac
case $host in
    opds.sammohr.dev)
        if [[ ${STUB_MODE:-} == noauth ]]; then
            printf '%s' '<!doctype html><html></html>' >"$body"
            printf 'HTTP/1.1 200 OK\r\n\r\n' >"$hdr"
        else
            code=401
            : >"$body"
            printf 'HTTP/1.1 401 Unauthorized\r\nWWW-Authenticate: Basic realm="opdshelf"\r\n\r\n' >"$hdr"
        fi
        ;;
    recovery.sammohr.dev)
        case ${STUB_MODE:-} in
            nogate)
                printf '%s' '<!doctype html><html><body>listing</body></html>' >"$body"
                printf 'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n' >"$hdr"
                ;;
            wrongrealm)
                : >"$body"
                printf 'HTTP/1.1 401 Unauthorized\r\nWWW-Authenticate: Basic realm="opdshelf"\r\n\r\n' >"$hdr"
                ;;
            *)
                code=401
                : >"$body"
                printf 'HTTP/1.1 401 Unauthorized\r\nWWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"\r\n\r\n' >"$hdr"
                ;;
        esac
        ;;
esac
printf '%s' "$code"
""",
        )
        write_executable(
            self.stubs / "openssl",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_OSSL_LOG"
case $1 in
    s_client)
        if [[ ${STUB_CHAIN_FAIL:-0} == 1 ]]; then
            printf 'Verify return code: 20 (unable to get local issuer certificate)\n'
        else
            printf 'Verify return code: 0 (ok)\n-----BEGIN CERTIFICATE-----\nstub\n-----END CERTIFICATE-----\n'
        fi
        ;;
    x509)
        window= checkend=false issuer=false
        while (($#)); do
            case $1 in
                -checkend) checkend=true; shift; window=$1 ;;
                -issuer) issuer=true ;;
            esac
            shift
        done
        if $issuer; then
            printf 'issuer=%s\n' "$STUB_ISSUER"
        elif $checkend; then
            ((window < ${STUB_REMAINING_DAYS:-120} * 86400))
        fi
        ;;
esac
""",
        )
        write_executable(
            self.stubs / "dig",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_DIG_LOG"
cat "$STUB_CAA_FILE"
""",
        )
        write_executable(
            self.stubs / "tailscale",
            r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_TS_LOG"
printf '{"Peer":{"laptop":{"DNSName":"laptop.tail9999.ts.net."}},"Self":{"DNSName":"smortress.tail1234.ts.net."}}\n'
""",
        )

    def caa_fixture(self, name: str, *records: str, status: str = "NOERROR") -> Path:
        path = self.work / name
        lines = [f";; ->>HEADER<<- opcode: QUERY, status: {status}, id: 1\n"]
        for record in records:
            lines.append(f"sammohr.dev.\t300\tIN\tCAA\t{record}\n")
        path.write_text("".join(lines), encoding="utf-8")
        return path

    def _base_env(self) -> dict[str, str]:
        return {
            "PYTHONPATH": str(REPO / "units/tooling/src"),
            "STUB_GETENT_LOG": str(self.work / "getent.log"),
            "STUB_CURL_LOG": str(self.work / "curl.log"),
            "STUB_OSSL_LOG": str(self.work / "openssl.log"),
            "STUB_DIG_LOG": str(self.work / "dig.log"),
            "STUB_TS_LOG": str(self.work / "tailscale.log"),
            "STUB_CAA_FILE": str(self.caa),
            "STUB_ISSUER": GTS_ISSUER,
            "STUB_MODE": "",
            "STUB_CHAIN_FAIL": "0",
            "STUB_REMAINING_DAYS": "120",
            "CAA_ZONE": "sammohr.dev",
            "CAA_NAME": PHOTOS,
            "CAA_WILDCARD": "0",
            "FLEET_CERT_MIN_DAYS": "14",
            "FLEET_TAILNET_SUFFIX": SUFFIX,
            "GETENT_BIN": str(self.stubs / "getent"),
            "CURL_BIN": str(self.stubs / "curl"),
            "OPENSSL_BIN": str(self.stubs / "openssl"),
            "DIG_BIN": str(self.stubs / "dig"),
            "TAILSCALE_BIN": str(self.stubs / "tailscale"),
            "PATH": os.environ["PATH"],
        }

    def _clear_logs(self) -> None:
        for name in ("getent", "curl", "openssl", "dig", "tailscale"):
            log = self.work / f"{name}.log"
            if log.exists():
                log.write_text("", encoding="utf-8")

    def run_fleet(self, **overrides: str) -> subprocess.CompletedProcess[str]:
        self._clear_logs()
        env = self._base_env()
        env.update(overrides)
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "verify-fleet"],
            cwd=REPO,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def run_fleet_args(self, *args: str, **overrides: str) -> subprocess.CompletedProcess[str]:
        self._clear_logs()
        env = self._base_env()
        env.update(overrides)
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "verify-fleet", *args],
            cwd=REPO,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def run_caa(
        self,
        fixture: Path,
        issuer: str,
        wildcard: str = "0",
        **overrides: str,
    ) -> subprocess.CompletedProcess[str]:
        self._clear_logs()
        env = self._base_env()
        env.update(
            {
                "STUB_CAA_FILE": str(fixture),
                "STUB_ISSUER": issuer,
                "CAA_WILDCARD": wildcard,
                "DIG_BIN": str(self.stubs / "dig"),
                "OPENSSL_BIN": str(self.stubs / "openssl"),
            }
        )
        env.update(overrides)
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "verify-caa"],
            cwd=REPO,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def log(self, name: str) -> str:
        return (self.work / f"{name}.log").read_text(encoding="utf-8")


@pytest.fixture
def h(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_healthy_fleet_exits_zero_and_reports_every_leg(h: Harness) -> None:
    proc = h.run_fleet()
    assert proc.returncode == 0, combined(proc)
    lines = proc.stdout.splitlines()
    assert sum(line.startswith("ok") for line in lines) == 34
    assert sum(line.startswith("FAIL") for line in lines) == 0
    assert sum(" passed, " in line and line.endswith(" failed") for line in lines) == 1
    text = proc.stdout
    assert f"ok   {PHOTOS} answers over TLS (200)" in text
    assert f"ok   {RECOVERY} answers over TLS (401)" in text
    assert f"ok   immich.{SUFFIX} resolves into the tailnet" in text
    assert f"ok   the zone's CAA policy admits the CA behind {PHOTOS}'s certificate" in text
    assert "ok   all five names resolve to distinct tailnet addresses" in text
    assert f"ok   {PHOTOS} answers over TLS" in text
    assert "ok   /wallpapers/ answers as Immich on" in text
    assert "ok   /wallpapers/ answers as OPDShelf's auth" in text
    assert f"ok   {RECOVERY} answers with the recovery reader's Basic challenge" in text


def test_certificate_verification_and_expiry_windows(h: Harness) -> None:
    proc = h.run_fleet()
    assert proc.returncode == 0, combined(proc)
    ossl = h.log("openssl")
    assert f"-verify_hostname opds.{SUFFIX}" in ossl
    assert f"-verify_hostname {PHOTOS}" in ossl
    assert "-checkend 1209600" in ossl
    s_client_lines = [line for line in ossl.splitlines() if "s_client" in line]
    assert all("-checkend" not in line for line in s_client_lines)
    curl = h.log("curl")
    assert f"https://{PHOTOS}/" in curl
    assert f"https://opds.{SUFFIX}/" in curl
    assert ":80" not in curl
    getent = h.log("getent")
    for app in APPS:
        assert f"ahostsv4 {app}.{SUFFIX}" in getent.splitlines()


def test_fleet_failure_modes(h: Harness) -> None:
    cases = {
        "down": [
            f"FAIL {PHOTOS} answers over TLS",
            f"FAIL navidrome.{SUFFIX} answers the 3xx class",
        ],
        "leak": [f"FAIL /wallpapers/ answers as Immich on {PHOTOS}"],
        "noauth": ["FAIL /wallpapers/ answers as OPDShelf's auth"],
        "nogate": [
            f"FAIL {RECOVERY} answers with the recovery reader's Basic challenge",
            "got '200'",
        ],
        "wrongrealm": [f"FAIL {RECOVERY} answers with the recovery reader's Basic challenge"],
    }
    for mode, fragments in cases.items():
        proc = h.run_fleet(STUB_MODE=mode)
        assert proc.returncode == 1, mode
        for fragment in fragments:
            assert fragment in proc.stdout, (mode, fragment)


def test_chain_and_expiry_failures_and_configurable_window(h: Harness) -> None:
    chain = h.run_fleet(STUB_CHAIN_FAIL="1")
    assert chain.returncode == 1
    assert f"FAIL {PHOTOS} presents a certificate" in chain.stdout
    assert f"FAIL immich.{SUFFIX} presents a certificate" in chain.stdout

    expiry = h.run_fleet(STUB_REMAINING_DAYS="13")
    assert expiry.returncode == 1
    assert f"FAIL {PHOTOS}'s certificate is valid for 14 more days" in expiry.stdout
    assert f"FAIL immich.{SUFFIX}'s certificate is valid for 14 more days" in expiry.stdout

    shorter = h.run_fleet(FLEET_CERT_MIN_DAYS="3", STUB_REMAINING_DAYS="13")
    assert shorter.returncode == 0
    assert "-checkend 259200" in h.log("openssl")


def test_suffix_derivation_uses_self_fqdn_and_strips_trailing_dot(h: Harness) -> None:
    proc = h.run_fleet(FLEET_TAILNET_SUFFIX="")
    assert proc.returncode == 0, combined(proc)
    getent = h.log("getent")
    assert f"ahostsv4 immich.{SUFFIX}" in getent.splitlines()
    assert "tail9999" not in getent
    dotted = h.run_fleet(FLEET_TAILNET_SUFFIX=f"{SUFFIX}.")
    assert dotted.returncode == 0, combined(dotted)
    assert f"ahostsv4 sync.{SUFFIX}" in h.log("getent").splitlines()


def test_missing_tailscale_or_tool_is_a_setup_error(h: Harness) -> None:
    proc = h.run_fleet(
        FLEET_TAILNET_SUFFIX="",
        TAILSCALE_BIN="/nonexistent/tailscale",
    )
    assert proc.returncode == 2
    assert "FLEET_TAILNET_SUFFIX is unset" in proc.stderr
    missing = h.run_fleet(CURL_BIN="/nonexistent/curl")
    assert missing.returncode == 2
    assert "/nonexistent/curl is not installed" in missing.stderr


def test_tailnet_resolution_and_distinct_vip_failures(h: Harness) -> None:
    noresolve = h.run_fleet(STUB_MODE="noresolve")
    assert noresolve.returncode == 1
    assert f"FAIL immich.{SUFFIX} resolves" in noresolve.stdout

    public = h.run_fleet(STUB_MODE="public")
    assert public.returncode == 1
    assert f"FAIL immich.{SUFFIX} resolves into the tailnet" in public.stdout

    shared = h.run_fleet(STUB_MODE="shared")
    assert shared.returncode == 1
    assert "FAIL all five names resolve to distinct tailnet addresses" in shared.stdout
    assert sum(" resolves into the tailnet" in line for line in shared.stdout.splitlines()) == 5


def test_status_classes_and_drained_service(h: Harness) -> None:
    redirect = h.run_fleet(STUB_MODE="redirect303")
    assert redirect.returncode == 0, combined(redirect)
    assert sum(line.startswith("ok") for line in redirect.stdout.splitlines()) == 34

    drained = h.run_fleet(STUB_MODE="drained")
    assert drained.returncode == 1
    assert "(curl exit 28)" in drained.stdout

    swap = h.run_fleet(STUB_MODE="swap")
    assert swap.returncode == 1
    assert f"FAIL opds.{SUFFIX} answers the 4xx class" in swap.stdout
    assert f"FAIL immich.{SUFFIX} answers" not in swap.stdout

    leak = h.run_fleet(STUB_MODE="leak")
    assert leak.returncode == 1
    assert f"ok   immich.{SUFFIX} answers the 2xx class" in leak.stdout
    assert "ok   all five names resolve to distinct tailnet addresses" in leak.stdout
    assert f"ok   {PHOTOS} answers over TLS (200)" in swap.stdout


def test_failing_caa_folds_into_verdict_and_empty_caa_is_notice(h: Harness) -> None:
    le = h.caa_fixture("caa-le", '0 issue "letsencrypt.org"')
    failed = h.run_fleet(STUB_CAA_FILE=str(le))
    assert failed.returncode == 1
    assert (
        f"FAIL the zone's CAA policy admits the CA behind {PHOTOS}'s certificate" in failed.stdout
    )
    assert "does not admit pki.goog" in failed.stdout

    empty = h.caa_fixture("caa-empty")
    notice = h.run_fleet(STUB_CAA_FILE=str(empty))
    assert notice.returncode == 0, combined(notice)
    assert "note no CAA records for sammohr.dev" in notice.stdout


def test_dry_run_plan_and_errors(h: Harness) -> None:
    proc = h.run_fleet_args("--dry-run")
    assert proc.returncode == 0, combined(proc)
    assert "dry run: no name is contacted" in proc.stdout
    for name in (PHOTOS, OPDS, RECOVERY, *(f"{app}.{SUFFIX}" for app in APPS)):
        assert name in proc.stdout
    assert "the zone's CAA admits the served CA" in proc.stdout
    assert h.log("curl") == ""

    missing_tool = h.run_fleet_args("--dry-run", CURL_BIN="/nonexistent/curl")
    assert missing_tool.returncode == 2
    assert "/nonexistent/curl is not installed" in missing_tool.stderr

    unknown = h.run_fleet_args("--nonsense")
    assert unknown.returncode == 2
    assert "unknown argument --nonsense" in unknown.stderr


def test_empty_caa_set_passes_with_notice(h: Harness) -> None:
    empty = h.caa_fixture("caa-empty")
    proc = h.run_caa(empty, GTS_ISSUER)
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout.count("FAIL") == 0
    assert "note no CAA records for sammohr.dev" in proc.stdout
    assert proc.stdout.count("ok") == 1


def test_caa_issue_and_wildcard_matching(h: Harness) -> None:
    gts = h.caa_fixture("caa-gts2", '0 issue "pki.goog"', '0 issuewild "pki.goog"')
    passed = h.run_caa(gts, GTS_ISSUER)
    assert passed.returncode == 0, combined(passed)
    assert "ok   sammohr.dev's CAA issue admits pki.goog" in passed.stdout

    le = h.caa_fixture("caa-le", '0 issue "letsencrypt.org"')
    failed = h.run_caa(le, GTS_ISSUER)
    assert failed.returncode == 1
    assert "FAIL sammohr.dev's CAA issue does not admit pki.goog" in failed.stdout
    assert "issue=letsencrypt.org" in failed.stdout

    onlywild = h.caa_fixture("caa-onlywild", '0 issuewild "pki.goog"')
    ordinary = h.run_caa(onlywild, GTS_ISSUER)
    assert ordinary.returncode == 1
    assert "issuewild=pki.goog" in ordinary.stdout
    wildcard = h.run_caa(onlywild, GTS_ISSUER, "1")
    assert wildcard.returncode == 0, combined(wildcard)
    assert "ok   sammohr.dev's CAA issuewild admits pki.goog" in wildcard.stdout

    onlyissue = h.caa_fixture("caa-onlyissue", '0 issue "pki.goog"')
    wildcard_issue = h.run_caa(onlyissue, GTS_ISSUER, "1")
    assert wildcard_issue.returncode == 1


def test_caa_parameters_and_lookalike_domain(h: Harness) -> None:
    params = h.caa_fixture(
        "caa-params",
        '0 issue "pki.goog; accounturi=https://acme.example/acct/1"',
    )
    assert h.run_caa(params, GTS_ISSUER).returncode == 0
    lookalike = h.caa_fixture("caa-lookalike", '0 issue "notpki.goog"')
    assert h.run_caa(lookalike, GTS_ISSUER).returncode == 1


@pytest.mark.parametrize(
    ("org", "domain"),
    [
        ("Google Trust Services", "pki.goog"),
        ("Google Trust Services LLC", "pki.goog"),
        ("Let's Encrypt", "letsencrypt.org"),
        ("DigiCert Inc", "digicert.com"),
        ("Sectigo Limited", "sectigo.com"),
        ("ZeroSSL", "zerossl.com"),
    ],
)
def test_every_mapped_issuer_organization_matches_its_ca(h: Harness, org: str, domain: str) -> None:
    fixture = h.caa_fixture("caa-map", f'0 issue "{domain}"')
    proc = h.run_caa(fixture, f"CN=X,O={org},C=US")
    assert proc.returncode == 0, combined(proc)


def test_unmapped_issuer_and_missing_certificate_fail(h: Harness) -> None:
    fixture = h.caa_fixture("caa-gts2", '0 issue "pki.goog"', '0 issuewild "pki.goog"')
    unmapped = h.run_caa(fixture, "CN=X,O=Some Other CA,C=US")
    assert unmapped.returncode == 1
    assert "no mapped CA domain" in unmapped.stdout
    no_cert = h.run_caa(fixture, "")
    assert no_cert.returncode == 1
    assert "serves no certificate whose issuer can be read" in no_cert.stdout


def test_caa_servfail_and_missing_dig(h: Harness) -> None:
    servfail = h.caa_fixture("caa-servfail", status="SERVFAIL")
    proc = h.run_caa(servfail, GTS_ISSUER)
    assert proc.returncode == 1
    assert "FAIL dig could not answer a CAA query for sammohr.dev" in proc.stdout

    fixture = h.caa_fixture("caa-gts2", '0 issue "pki.goog"')
    no_dig = h.run_caa(fixture, GTS_ISSUER, DIG_BIN=str(h.work / "no-such-dig"))
    assert no_dig.returncode == 2
    assert "verify-caa: " in no_dig.stderr
