# agent-jmap

The secret-free-at-rest REST adapter in front of Fastmail's JMAP mail API
(`homelab-agent-jmap`, `homelab.agent_jmap`). The gateway's MCP broker holds
the Fastmail API token and injects it as the private `x-fastmail-api-token`
request header; the adapter transits that single value in memory as
`Authorization: Bearer` to the pinned session origin `https://api.fastmail.com`
and the validated session-selected `api.fastmail.com` API origin (the bare host
or one regional label such as `https://phl.api.fastmail.com`). It mounts no
secret, writes no secret or state file, keeps no state directory and has no
audit sink. There is no account or username constant: the primary mail account
comes from the JMAP session.

## Fixed contract

- The production entrypoint (`python3 -m homelab.agent_jmap`) binds only
  `10.89.77.3:18013` and takes no arguments or environment overrides. Tests bind
  loopback ephemeral ports only. Configuration, credentials and the origin
  policy are constants, not runtime knobs.
- Every non-health request must carry exactly one `x-fastmail-api-token`
  header: one non-empty, printable-ASCII value with no control characters.
  Missing, duplicate, empty or malformed headers are refused with a generic 4xx
  before any provider call; the value is never logged, echoed, returned or
  persisted.
- The JMAP session is discovered from the fixed origin (`GET /jmap/session`,
  falling back to `GET /.well-known/jmap` for a 404). Redirects are refused so
  the Bearer token is never forwarded elsewhere. Session `apiUrl` must be an
  absolute HTTPS URL on `api.fastmail.com` or exactly one regional label
  matching `^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.api\.fastmail\.com$` (live value
  `https://phl.api.fastmail.com/jmap/api/`), with port 443 or omitted and no
  userinfo, fragment, backslash or control/whitespace characters, and its path
  must start `/`. Relative `apiUrl` paths resolve only against the session
  origin. The validated origin is recorded on the session and every later JMAP
  request is pinned to exactly that session-selected origin. The unused
  `uploadUrl`/`downloadUrl` session fields are ignored, so the adapter never
  contacts `fastmailusercontent.com`.
- Only the validated session-selected API origin is contacted, with a fresh
  `Authorization: Bearer` header computed per request. HTTP 4xx provider
  responses and JMAP method/`SetError` failures become 4xx JSON errors with
  readable text; redirects, off-origin or transport failures, malformed
  session/API responses and HTTP 5xx become 5xx JSON faults without upstream
  bodies or credentials.

## Routes

| Method and path | Behavior |
| --- | --- |
| `GET /healthz` | The only probe; answers `{"status":"ok"}` without a token |
| `GET /mail/folders` | Lists JMAP mailboxes with stable id, name, role, parentId, isSubscribed, totalEmails and unreadEmails |
| `POST /mail/folders` | Creates a mailbox from `{"name": "...", "parent_id": "..."}` (parent optional); rejects unknown fields and control characters |
| `PATCH /mail/folders/{id}` | Renames a user mailbox from `{"name": "..."}`; refuses any folder with a non-empty role and system-named folders |
| `DELETE /mail/folders/{id}` | Deletes an empty leaf user mailbox; refuses any non-empty role or system-named folder, child-bearing and non-empty mailboxes and always sends `onDestroyRemoveEmails: false`, never `true` |

Deep paths, unknown methods, query strings and mutation, update/delete or
import routes outside this table are 4xx/404/405 responses; there is no raw
JMAP method or body passthrough. There are no Sieve or calendar routes: Fastmail
offers no supported ManageSieve or JMAP calendar API, filtering lives in its web
UI, and read-only calendar data stays in the CalDAV collector feed. Any
non-empty mailbox role is treated as system/protected for rename and delete,
including unknown or newly advertised roles outside the current provider set.

## Image and deployment

`image/Containerfile` derives from `ARG
PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, builds the
stdlib-only wheel in a builder stage, installs it into `/app/venv` with no index
or third-party dependency, and runs as numeric `USER 1000:1000`. It has no
`Secret=` requirement, no secret file path and no state directory. The runtime
container is owned by the `agent` component's `agent-jmap.container`; this unit
provides the tested package, image and catalog/publish plumbing. The broker
`agentgateway` is the only holder of the Fastmail API token and injects it as
`x-fastmail-api-token` over the internal `agent-jmap.network` bridge; the
adapter mounts no secret, and the assistant-only live proofs are in
`units/hosts/server/runbook.md` §5.5–§5.6.

## Run

```sh
python3 -m homelab.agent_jmap
```

The process refuses arguments and binds only the fixed `10.89.77.3:18013`
listener. For local development, tests construct the real server on a loopback
ephemeral port with a fake provider transport.

## Authenticated read-only session probe before cutover

The live proof must run this read-only probe with the Fastmail JMAP Email-scope
API token before the gateway cutover. It reads the token from the file named by
`FASTMAIL_API_TOKEN_FILE`, sends `Authorization: Bearer` only to the fixed
session origin `https://api.fastmail.com/jmap/session` (falling back to
`/.well-known/jmap` on a 404), validates that the session's `apiUrl` stays on
the bare host or exactly one regional `*.api.fastmail.com` label, and calls
`Mailbox/get` for the primary mail account on the session-selected origin. It
prints no token and no mail content, and checks that the session advertises
the mail capability, that a primary mail account exists with the account
capability, and that `Mailbox/get` succeeds and advertises its mailbox roles.
Record the session URL, capabilities, primary account, `apiUrl` origin/path,
advertised mailbox roles and method response outcomes (including any error
type). If authentication fails or mail JMAP is unavailable, stop before the
gateway cutover and re-plan. Tests use fixtures and never require this credential.

```sh
FASTMAIL_API_TOKEN_FILE=/path/to/decrypted-agent-fastmail-api-token \
python3 - <<'PY'
import http.client
import json
import os
import re
import urllib.parse

SESSION_ORIGIN = "https://api.fastmail.com"
SESSION_HOST = "api.fastmail.com"
REGIONAL_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.api\.fastmail\.com$")
CORE = "urn:ietf:params:jmap:core"
MAIL = "urn:ietf:params:jmap:mail"

with open(os.environ["FASTMAIL_API_TOKEN_FILE"], encoding="utf-8") as handle:
    token = handle.read().strip()
if not token:
    raise SystemExit("FASTMAIL_API_TOKEN_FILE is empty")

def request(host, method, path, body=None):
    conn = http.client.HTTPSConnection(host, 443, timeout=30)
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    payload = response.read()
    status = response.status
    conn.close()
    return status, payload

session_path = "/jmap/session"
status, body = request(SESSION_HOST, "GET", session_path)
if status == 404:
    session_path = "/.well-known/jmap"
    status, body = request(SESSION_HOST, "GET", session_path)
print("session_http_status", status)
if status != 200:
    raise SystemExit("Fastmail JMAP session failed; stop before the gateway cutover")
session = json.loads(body)
print("session_url", SESSION_ORIGIN + session_path)

capabilities = session.get("capabilities", {})
primary = session.get("primaryAccounts", {})
accounts = session.get("accounts", {})
print("capabilities", sorted(capabilities))
print("primary_accounts", {
    key: value for key, value in primary.items() if key in (MAIL,)
})

def account_for(capability):
    if capability not in capabilities:
        return None
    account = primary.get(capability)
    if not isinstance(account, str) or not account:
        return None
    raw_account = accounts.get(account)
    if not isinstance(raw_account, dict):
        return None
    account_capabilities = raw_account.get("accountCapabilities")
    if not isinstance(account_capabilities, dict):
        return None
    if capability not in account_capabilities:
        return None
    return account

raw_api_url = session.get("apiUrl")
if not isinstance(raw_api_url, str) or not raw_api_url:
    raise SystemExit("session apiUrl missing; stop before the gateway cutover")
if raw_api_url.startswith("/") and not raw_api_url.startswith("//"):
    api_candidate = SESSION_ORIGIN + raw_api_url
else:
    api_candidate = raw_api_url
api_url = urllib.parse.urlsplit(api_candidate)
allowed_host = api_url.hostname == SESSION_HOST or (
    isinstance(api_url.hostname, str)
    and REGIONAL_HOST.fullmatch(api_url.hostname) is not None
)
if (
    any(
        ord(char) <= 0x20 or ord(char) == 0x7F or char == "\\"
        for char in api_candidate
    )
    or "#" in api_candidate
    or api_url.scheme != "https"
    or not allowed_host
    or api_url.netloc not in (api_url.hostname, f"{api_url.hostname}:443")
    or api_url.username is not None
    or api_url.password is not None
    or not api_url.path.startswith("/")
):
    raise SystemExit("session apiUrl left the allowed Fastmail API origins; stop before the gateway cutover")
api_host = api_url.hostname
api_path = urllib.parse.urlunsplit(("", "", api_url.path, api_url.query, ""))
print("api_url_origin", f"https://{api_host}", "api_url_path", api_url.path)

account = account_for(MAIL)
if account is None:
    raise SystemExit("missing primary mail account; stop before the gateway cutover")
payload = json.dumps({
    "using": [CORE, MAIL],
    "methodCalls": [["Mailbox/get", {"accountId": account}, "0"]],
})
status, body = request(api_host, "POST", api_path, body=payload)
print("Mailbox/get", "http_status", status)
if status != 200:
    raise SystemExit("Mailbox/get failed; stop before the gateway cutover")
method_name, arguments, _call_id = json.loads(body)["methodResponses"][0]
if method_name == "error":
    print("Mailbox/get", "error_type", arguments.get("type"))
    raise SystemExit("Mailbox/get rejected; stop before the gateway cutover")
print("Mailbox/get", "response_fields", sorted(arguments.keys()))
roles = sorted({
    mailbox["role"]
    for mailbox in arguments.get("list", [])
    if isinstance(mailbox, dict)
    and isinstance(mailbox.get("role"), str)
    and mailbox["role"]
})
print("Mailbox/get", "roles", roles)
PY
```

## Tests

```sh
uv run --locked --all-packages pytest units/agents/agent-jmap/tests -q
```
