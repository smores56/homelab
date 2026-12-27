"""Assert that the public edge certificate's CA is admitted by zone CAA."""

from __future__ import annotations

import re
import shutil
import sys
from typing import TextIO

from homelab.control.inventory._common import env_default, run

PROG = "verify-caa"


def _issuer_map(org: str) -> str:
    if org.startswith("Google Trust Services"):
        return "pki.goog"
    if org.startswith("Let's Encrypt") or org.startswith("ISRG"):
        return "letsencrypt.org"
    if org.startswith("DigiCert"):
        return "digicert.com"
    if org.startswith("Sectigo"):
        return "sectigo.com"
    if org.startswith("ZeroSSL"):
        return "zerossl.com"
    return ""


def _parse_records(caa: str) -> list[str]:
    records: list[str] = []
    for line in caa.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[3] != "CAA":
            continue
        row = [fields[index] if index < len(fields) else "" for index in (4, 5, 6)]
        records.append(" ".join(row))
    return records


def run_check(
    argv: list[str] | None = None,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    del argv
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    zone = env_default("CAA_ZONE", "sammohr.dev")
    name = env_default("CAA_NAME", "photos.sammohr.dev")
    need = "issuewild" if env_default("CAA_WILDCARD", "0") == "1" else "issue"
    dig_bin = env_default("DIG_BIN", "dig")
    openssl_bin = env_default("OPENSSL_BIN", "openssl")

    for tool in (dig_bin, openssl_bin):
        if shutil.which(tool) is None:
            print(f"{PROG}: {tool} is not installed (dnsutils, openssl)", file=err)
            return 2

    passed = 0
    failed = 0

    def ok(text: str) -> None:
        nonlocal passed
        passed += 1
        print(f"ok   {text}", file=out)

    def bad(text: str, detail: str = "") -> None:
        nonlocal failed
        failed += 1
        print(f"FAIL {text}", file=out)
        if detail:
            print(f"     {detail}", file=out)

    def notice(text: str) -> None:
        print(f"note {text}", file=out)

    proc = run(
        [openssl_bin, "s_client", "-connect", f"{name}:443", "-servername", name],
        capture=True,
        stdin_text="",
    )
    pem = (proc.stdout or "").rstrip("\n") if proc.returncode == 0 else ""
    proc = run(
        [openssl_bin, "x509", "-noout", "-issuer", "-nameopt", "RFC2253"],
        capture=True,
        stdin_text=pem + "\n",
    )
    issuer = (proc.stdout or "").rstrip("\n") if proc.returncode == 0 else ""

    org = ""
    first_issuer_line = issuer.splitlines()[0] if issuer else ""
    if first_issuer_line.startswith("issuer="):
        first_issuer_line = first_issuer_line[len("issuer=") :]
    for rdn in first_issuer_line.split(","):
        if rdn.startswith(" "):
            rdn = rdn[1:]
        if rdn.startswith("O="):
            org = rdn[len("O=") :]

    ca = _issuer_map(org)

    if not org:
        bad(
            f"{name} serves no certificate whose issuer can be read",
            f"'{openssl_bin} s_client' printed nothing",
        )
    elif not ca:
        bad(
            f"the issuer organization '{org}' has no mapped CA domain",
            "add it to the issuer map here and to packages/control/tests/test_deploy_verify.py",
        )
    else:
        ok(f"{name} is issued by {org}, whose CAA domain is {ca}")

    proc = run(
        [dig_bin, "+noall", "+comments", "+answer", "CAA", zone],
        capture=True,
    )
    caa = (proc.stdout or "") if proc.returncode == 0 else ""
    status_matches = [
        match.group(1)
        for line in caa.splitlines()
        if (match := re.search(r"status: ([A-Z]*),", line)) is not None
    ]
    status = "\n".join(status_matches)
    records = _parse_records(caa)
    records_text = "\n".join(records)

    if status != "NOERROR":
        bad(f"dig could not answer a CAA query for {zone}", f"status '{status or 'none'}'")
    elif not records_text.strip():
        notice(f"no CAA records for {zone} yet, so the issuer {ca} is unasserted")
    else:
        admitted: list[str] = []
        matched = ""
        for record in records:
            parts = record.split(None, 2)
            if len(parts) < 2:
                continue
            _flags, tag = parts[0], parts[1]
            value = parts[2] if len(parts) > 2 else ""
            if tag not in {"issue", "issuewild"}:
                continue
            value = value.replace('"', "")
            value = value.split(";", 1)[0]
            admitted.append(f"{tag}={value}")
            if not matched and tag == need and value == ca:
                matched = tag
        if matched:
            ok(f"{zone}'s CAA {matched} admits {ca}, the CA behind {name}'s certificate")
        else:
            bad(
                f"{zone}'s CAA {need} does not admit {ca}, the CA behind {name}'s certificate",
                f"issue/issuewild: {', '.join(admitted) or 'none'}",
            )

    print(f"\n{passed} passed, {failed} failed", file=out)
    return 0 if failed == 0 else 1


def command(argv: list[str]) -> int:
    return run_check(argv)


COMMANDS = {"verify-caa": command}
