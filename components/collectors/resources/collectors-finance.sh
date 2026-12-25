#!/usr/bin/env bash
# Fetch one SimpleFIN AccountSet and write the raw provider JSON, normalized
# JSON/CSV transactions and the hledger journal into the finance dataset.
# This is a single-file stdlib script so the bootc host's Python can run it
# without a custom image; hledger itself checks the journal in finance.service.
set -euo pipefail
umask 077

secret_tmp=
cleanup() {
  if [[ -n $secret_tmp ]]; then
    rm -f -- "$secret_tmp"
  fi
}
trap cleanup EXIT HUP INT TERM

if [[ -z ${FINANCE_ACCOUNTSET:-} && -z ${FINANCE_ACCESS_URL_FILE:-} ]]; then
  secret_tmp=$(mktemp "${TMPDIR:-/tmp}/collectors-finance-secret.XXXXXX")
  default_secret=materia-collectors-simplefin-access-url
  "${PODMAN_BIN:-podman}" secret inspect --showsecret --format '{{.SecretData}}' \
    "${FINANCE_SECRET:-$default_secret}" >"$secret_tmp" || {
    printf 'collectors-finance: Podman secret %s is missing or unreadable\n' \
      "${FINANCE_SECRET:-$default_secret}" >&2
    exit 1
  }
  export FINANCE_ACCESS_URL_FILE=$secret_tmp
fi

"${FINANCE_PYTHON:-python3}" - <<'PY'
from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

EXIT_REFUSED = 3
COUNTER_ACCOUNT = "expenses:unknown"
FALLBACK_ROOT = "assets:unknown"
PENDING = "!"
CLEARED = "*"
USER_AGENT = "homelab-collectors/1.0"
POSTING_INDENT = "    "
AMOUNT_GAP = 2
UNSAFE_ACCOUNT_CHARS = re.compile(r"[^A-Za-z0-9._-]")
SAFE_COMMODITY = re.compile(r"[A-Za-z0-9._-]+")
UNSAFE_LEADING = frozenset("-!;")
ERROR_KEYS = ("errlist", "errors", "error")
MISSING_DATA_KEYS = ("missingdata", "missing_data", "act_missing_data")


class Refused(Exception):
    pass


def refuse(message: str) -> None:
    raise Refused(message)


def safe_component(value: object, label: str) -> str:
    text = str(value)
    if not text or text in {".", ".."} or text.startswith(".") or "/" in text or "\x00" in text:
        refuse(f"the provider returned an unusable {label} id {text!r}")
    return text


def errors(value: Mapping[str, object]) -> list[str]:
    found: list[str] = []
    for key in ERROR_KEYS:
        item = value.get(key)
        if item not in (None, "", (), [], {}):
            found.append(f"{key}={item!r}")
    return found


def missing_data(value: Mapping[str, object]) -> list[str]:
    found: list[str] = []
    for key in MISSING_DATA_KEYS:
        if value.get(key) not in (None, "", (), [], {}):
            found.append(f"{key}={value[key]!r}")
    for container in ("extra", "act"):
        nested = value.get(container)
        if isinstance(nested, Mapping):
            found.extend(missing_data(nested))
    return found


def epoch(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        try:
            parsed = int(float(value.strip()))
        except ValueError:
            return None
        return parsed if parsed > 0 else None
    return None


def posted_epoch(record: Mapping[str, object]) -> int | None:
    for key in ("posted", "transacted_at", "posted_at"):
        value = epoch(record.get(key))
        if value is not None:
            return value
    return None


def iso_date(value: int | None) -> str | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(value, UTC).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def parse_amount(record: Mapping[str, object], transaction_id: str) -> Decimal:
    raw = record.get("amount")
    blank = isinstance(raw, str) and not raw.strip()
    if raw is None or isinstance(raw, bool) or blank:
        refuse(f"transaction {transaction_id} has no amount")
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation:
        refuse(f"transaction {transaction_id} has an amount that is not a number: {raw!r}")
    if not value.is_finite():
        refuse(f"transaction {transaction_id} has a non-finite amount: {raw!r}")
    return value


def currency(
    record: Mapping[str, object], account: Mapping[str, object], transaction_id: str
) -> str:
    for source in (account, record):
        value = source.get("currency")
        if not isinstance(value, str) or not value.strip():
            continue
        name = value.strip()
        if not SAFE_COMMODITY.fullmatch(name):
            refuse(f"transaction {transaction_id} names the currency {name!r}, not one token")
        return name
    refuse(f"transaction {transaction_id} names no currency on its account or itself")


def description(record: Mapping[str, object]) -> str:
    for key in ("description", "payee"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return ""


def format_amount(value: Decimal) -> str:
    text = format(value, "f")
    whole, _, fraction = text.partition(".")
    fraction = fraction.rstrip("0")
    return f"{whole}.{fraction.ljust(2, '0')}"


def validate_account(name: object) -> str:
    if not isinstance(name, str):
        refuse(f"an hledger account name must be a string, not {name!r}")
    trimmed = name.strip()
    if not trimmed:
        refuse("an hledger account name cannot be empty")
    if trimmed[0] in UNSAFE_LEADING:
        refuse(
            f"hledger account name {trimmed!r} starts with {trimmed[0]!r}, "
            "which hledger reads as a directive or comment"
        )
    for character in trimmed:
        if character < " " or character == "\x7f":
            refuse(f"hledger account name {trimmed!r} contains a control character")
    return trimmed


def sanitized_account(account_id: str) -> str:
    cleaned = UNSAFE_ACCOUNT_CHARS.sub("_", str(account_id).strip())
    return f"{FALLBACK_ROOT}:{cleaned or 'unknown'}"


def load_accounts(path: Path, template: Path | None) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if template is not None and template.is_file():
            text = template.read_text(encoding="utf-8")
        else:
            text = "{}\n"
    except OSError as exc:
        refuse(f"{path} is unreadable: {exc.strerror or exc}")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        refuse(f"{path} is not JSON: line {exc.lineno} column {exc.colno}: {exc.msg}")
    if not isinstance(parsed, dict):
        refuse(f"{path} must be a JSON object of SimpleFIN account id to hledger account name")
    mapping: dict[str, str] = {}
    for account_id, name in parsed.items():
        if not isinstance(name, str):
            refuse(f"{path} maps account {account_id!r} to a non-string")
        mapping[str(account_id)] = validate_account(name)
    return mapping


def fetch_accountset(access_file: Path, now: int, window_days: int) -> Mapping[str, object]:
    try:
        raw = access_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        refuse(f"{access_file} is unreadable: {exc.strerror or exc}")
    if not raw:
        refuse("the SimpleFIN access URL is empty")
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme != "https":
        refuse("the SimpleFIN access URL must be https")
    if not parts.hostname:
        refuse("the SimpleFIN access URL has no host")
    if not parts.username or not parts.password:
        refuse("the SimpleFIN access URL carries no credentials")
    host = parts.hostname
    if ":" in host:
        host = f"[{host}]"
    if parts.port:
        host = f"{host}:{parts.port}"
    clean = urllib.parse.urlunsplit(
        (parts.scheme, host, parts.path or "", parts.query, parts.fragment)
    )
    username = urllib.parse.unquote(parts.username)
    password = urllib.parse.unquote(parts.password)
    span = min(window_days + 7, 45)
    query = urllib.parse.urlencode(
        {"start-date": str(now - span * 86400), "end-date": str(now), "pending": "1"}
    )
    url = f"{clean.rstrip('/')}/accounts?{query}"
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    timeout = int(os.environ.get("FINANCE_TIMEOUT", "30"))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            error_body = json.loads(exc.read(4096).decode("utf-8"))
            if isinstance(error_body, Mapping) and isinstance(error_body.get("errors"), list):
                detail = ": " + "; ".join(str(item) for item in error_body["errors"])[:200]
        except (OSError, ValueError, UnicodeDecodeError):
            pass
        refuse(f"SimpleFIN answered {exc.code} for {parts.path or '/'}{detail}")
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        refuse(f"SimpleFIN read from {parts.hostname} failed: {reason}")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        refuse("SimpleFIN did not answer a JSON document")
    if not isinstance(payload, Mapping):
        refuse("the SimpleFIN response is not an object")
    return payload


def normalize(
    accountset: Mapping[str, object], accounts: Mapping[str, str]
) -> list[dict[str, object]]:
    problems = errors(accountset)
    if problems:
        refuse("the AccountSet reports errors: " + "; ".join(problems))
    connections = accountset.get("connections") or []
    if not isinstance(connections, list):
        refuse("the AccountSet connections entry is not a list")
    for connection in connections:
        if not isinstance(connection, Mapping):
            refuse("a connection entry is not an object")
    raw_accounts = accountset.get("accounts")
    if not isinstance(raw_accounts, list) or not raw_accounts:
        refuse("the AccountSet has no accounts")
    entries: list[dict[str, object]] = []
    for account in raw_accounts:
        if not isinstance(account, Mapping):
            refuse("an account entry is not an object")
        raw_id = account.get("id")
        if raw_id in (None, ""):
            refuse("an account has no id")
        account_id = safe_component(raw_id, "account")
        problems = errors(account) + missing_data(account)
        if problems:
            refuse(f"account {account_id} is incomplete: " + "; ".join(problems))
        transactions = account.get("transactions") or []
        if not isinstance(transactions, list):
            refuse(f"account {account_id} transactions entry is not a list")
        for record in transactions:
            if not isinstance(record, Mapping):
                refuse(f"account {account_id} has a transaction that is not an object")
            if record.get("id") in (None, ""):
                refuse(f"account {account_id} has a transaction with no id")
            transaction_id = safe_component(record["id"], "transaction")
            amount = parse_amount(record, transaction_id)
            commodity = currency(record, account, transaction_id)
            pending = bool(record.get("pending"))
            posted = posted_epoch(record)
            entry: dict[str, object] = {
                "account": accounts.get(account_id) or sanitized_account(account_id),
                "account_id": account_id,
                "account_name": str(account.get("name", "")),
                "amount": format_amount(amount),
                "currency": commodity,
                "date": iso_date(posted),
                "description": description(record),
                "id": transaction_id,
                "pending": pending,
                "posted": posted,
                "status": PENDING if pending else CLEARED,
            }
            entries.append(entry)
    entries.sort(key=lambda item: (str(item["date"] or "9999-99-99"), item["account_id"], item["id"]))
    return entries


def render_journal(entries: list[dict[str, object]]) -> tuple[str, int]:
    lines = [
        "; hledger journal generated by collectors-finance from SimpleFIN provider data;",
        "; never authoritative. Provider amounts are written through unchanged onto",
        f"; the mapped account and {COUNTER_ACCOUNT} carries the exact negation.",
        f"; status: {PENDING} is pending at the provider, {CLEARED} is cleared; an",
        ";         undated record is left out rather than dated today.",
    ]
    dated = [entry for entry in entries if entry["date"]]
    skipped = len(entries) - len(dated)
    names = sorted(
        {str(entry["account"]) for entry in dated}
        | ({COUNTER_ACCOUNT} if dated else set())
    )
    lines.extend(f"account {name}" for name in names)
    for entry in dated:
        asset = str(entry["account"])
        amount = Decimal(str(entry["amount"]))
        commodity = str(entry["currency"])
        width = max(len(asset), len(COUNTER_ACCOUNT)) + AMOUNT_GAP
        lines.append("")
        heading = f"{entry['date']} {entry['status']} {entry['description']}".rstrip()
        lines.append(heading)
        for account, value in ((asset, amount), (COUNTER_ACCOUNT, -amount)):
            text = f"{format_amount(value)} {commodity}"
            lines.append(f"{POSTING_INDENT}{account:<{width}}{text}")
    return "\n".join(lines) + "\n", skipped


def render_csv(entries: list[dict[str, object]]) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "date",
            "status",
            "account_id",
            "account",
            "transaction_id",
            "amount",
            "currency",
            "description",
            "pending",
        ]
    )
    for entry in entries:
        writer.writerow(
            [
                entry["date"] or "",
                entry["status"],
                entry["account_id"],
                entry["account"],
                entry["id"],
                entry["amount"],
                entry["currency"],
                entry["description"],
                "true" if entry["pending"] else "false",
            ]
        )
    return output.getvalue()


def write_atomic(destination: Path, payload: bytes, owner: tuple[int, int] | None) -> bool:
    if destination.is_symlink():
        refuse(f"{destination} is a symlink; refusing to write through it")
    if destination.is_file() and destination.read_bytes() == payload:
        return False
    handle, temporary = tempfile.mkstemp(
        dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o644)
        if owner is not None and os.geteuid() == 0:
            os.chown(temporary, owner[0], owner[1])
        os.replace(temporary, destination)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return True


def main() -> int:
    directory = Path(os.environ.get("FINANCE_DIR", "/srv/finance"))
    accounts_path = Path(
        os.environ.get("FINANCE_ACCOUNTS", str(directory / "accounts.json"))
    )
    template_env = os.environ.get("FINANCE_ACCOUNTS_TEMPLATE")
    template = (
        Path(template_env)
        if template_env
        else Path("/var/lib/materia/components/collectors/hledger-accounts.json")
    )
    accounts = load_accounts(accounts_path, template)
    accountset_path = os.environ.get("FINANCE_ACCOUNTSET")
    if accountset_path:
        try:
            source = Path(accountset_path).read_text(encoding="utf-8")
            accountset = json.loads(source)
        except OSError as exc:
            refuse(f"{accountset_path} is unreadable: {exc.strerror or exc}")
        except json.JSONDecodeError as exc:
            refuse(f"{accountset_path} is not JSON: line {exc.lineno} column {exc.colno}")
        if not isinstance(accountset, Mapping):
            refuse(f"{accountset_path} is not a JSON object")
    else:
        access_file = Path(
            os.environ.get("FINANCE_ACCESS_URL_FILE", "/run/secrets/simplefin-access-url")
        )
        now_text = os.environ.get("FINANCE_NOW")
        now = int(now_text) if now_text else int(time.time())
        window_days = int(os.environ.get("FINANCE_WINDOW_DAYS", "37"))
        if window_days < 1:
            refuse("FINANCE_WINDOW_DAYS must be positive")
        accountset = fetch_accountset(access_file, now, window_days)
    entries = normalize(accountset, accounts)
    journal, skipped = render_journal(entries)
    provider = (json.dumps(accountset, sort_keys=True, indent=2) + "\n").encode("utf-8")
    normalized = (
        json.dumps(entries, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    csv_bytes = render_csv(entries).encode("utf-8")
    journal_bytes = journal.encode("utf-8")
    directory.mkdir(parents=True, exist_ok=True)
    stat = directory.stat()
    owner = (stat.st_uid, stat.st_gid) if stat.st_uid != 0 else None
    if not accounts_path.exists():
        seed = json.dumps(accounts, sort_keys=True, indent=2) + "\n"
        write_atomic(accounts_path, seed.encode("utf-8"), owner)
    changed = {
        "provider.json": write_atomic(directory / "provider.json", provider, owner),
        "transactions.json": write_atomic(
            directory / "transactions.json", normalized, owner
        ),
        "transactions.csv": write_atomic(directory / "transactions.csv", csv_bytes, owner),
        "finance.journal": write_atomic(
            directory / "finance.journal", journal_bytes, owner
        ),
    }
    print(
        json.dumps(
            {
                "accounts": len({str(entry["account_id"]) for entry in entries}),
                "journal_changed": changed["finance.journal"],
                "skipped": skipped,
                "transactions": len(entries),
            },
            sort_keys=True,
        )
    )
    return 0


try:
    raise SystemExit(main())
except Refused as error:
    print(f"collectors-finance: {error}", file=sys.stderr)
    raise SystemExit(EXIT_REFUSED)
except (OSError, ValueError) as error:
    print(f"collectors-finance: {error}", file=sys.stderr)
    raise SystemExit(EXIT_REFUSED)
PY
