# agent-jmap

The secret-free-at-rest REST adapter in front of Thundermail's JMAP mail and
Sieve API (`homelab-agent-jmap`, `homelab.agent_jmap`). The gateway's MCP broker
holds the Thundermail app password and injects it as the private
`x-thundermail-password` request header; the adapter transits that single value
in memory to HTTP Basic against the pinned origin `https://mail.thundermail.com`
for account `smores@thundermail.com`. It mounts no secret, writes no secret or
state file, keeps no state directory and has no audit sink.

## Fixed contract

- The production entrypoint (`python3 -m homelab.agent_jmap`) binds only
  `10.89.77.3:18013` and takes no arguments or environment overrides. Tests bind
  loopback ephemeral ports only. Configuration, credentials and the upstream
  origin/account are constants, not runtime knobs.
- Every non-health request must carry exactly one `x-thundermail-password`
  header: one non-empty, printable-ASCII value with no control characters.
  Missing, duplicate, empty or malformed headers are refused with a generic 4xx
  before any provider call; the value is never logged, echoed, returned or
  persisted.
- The JMAP session is discovered from the fixed origin (`GET /jmap/session`,
  falling back to `GET /.well-known/jmap` for a 404). Redirects are refused so
  Basic auth is never forwarded elsewhere, and session `apiUrl`, `uploadUrl`
  and `downloadUrl` values are validated to stay on the exact fixed origin.
- Only one HTTPS origin is contacted, with a fresh `Authorization: Basic` header
  computed per request. HTTP 4xx provider responses and JMAP method/`SetError`
  failures become 4xx JSON errors with readable text; redirects, transport
  failures, malformed session/API/blob responses and HTTP 5xx become 5xx JSON
  faults without upstream bodies or credentials.

## Routes

| Method and path | Behavior |
| --- | --- |
| `GET /healthz` | The only probe; answers `{"status":"ok"}` without a password |
| `GET /mail/folders` | Lists JMAP mailboxes with stable id, name, role, parentId, isSubscribed, totalEmails and unreadEmails |
| `POST /mail/folders` | Creates a mailbox from `{"name": "...", "parent_id": "..."}` (parent optional); rejects unknown fields and control characters |
| `PATCH /mail/folders/{id}` | Renames a user mailbox from `{"name": "..."}`; refuses role/system mailboxes |
| `DELETE /mail/folders/{id}` | Deletes an empty leaf user mailbox; refuses role/system, child-bearing and non-empty mailboxes and always sends `onDestroyRemoveEmails: false`, never `true` |
| `GET /sieve/scripts` | Lists Sieve scripts as id, name and isActive |
| `GET /sieve/scripts/{name}` | Returns id, name, isActive and the script source from the blob download URL (or RFC 9404 `Blob/get` when no download URL is advertised) |
| `POST /sieve/validate` | Uploads `{"script": "..."}` and calls RFC 9661 `SieveScript/validate` without storing; returns `valid` or the `invalidSieve` description |
| `PUT /sieve/scripts/{name}` | Uploads a non-empty script and creates or updates by unique name through `SieveScript/set`; surfaces `invalidSieve`; refuses `human-rules` and `managed` |
| `POST /sieve/scripts/{name}/activate` | Activates the script with `onSuccessActivateScript`; refuses `human-rules` and `managed` |
| `POST /sieve/scripts/deactivate` | Deactivates the active script with `onSuccessDeactivateScript`; refuses when the active script is `human-rules` or `managed` |
| `DELETE /sieve/scripts/{name}` | Destroys an inactive script and surfaces `sieveIsActive` for the active script; refuses `human-rules` and `managed` |
| `GET /calendars` | Lists the account's calendars with id, name, isDefault, isVisible, isSubscribed and timeZone, gated on the JMAP calendars capability |
| `POST /calendars/{calendar_id}/events` | Creates one structured event through `CalendarEvent/set` create only, gated on the JMAP calendars capability |

`human-rules` and `managed` remain readable through list/get. Deep paths, unknown
methods, query strings and mutation, update/delete, import or raw-iCalendar
routes outside this table are 4xx/404/405 responses; there is no raw JMAP method
or body passthrough.

## Calendar capability and structured fields

Both calendar routes are gated on the session and primary account advertising
`urn:ietf:params:jmap:calendars`. The adapter discovers capabilities while
validating the session, then requires the capability on the session and on the
selected primary calendar account before calling `Calendar/get` or
`CalendarEvent/set`. When it is absent, both routes return a clear 4xx JSON
unsupported error (`... does not advertise the JMAP calendars capability ...`)
and issue no calendar JMAP method. The adapter test fixture advertises the
capability so the enabled path is exercised; the live read-only session probe
below records the real provider result. If the live provider does not advertise
it, the gateway's `thundermail.openapi.json` and `mcpAuthorization` allowlist
omit `calendar_list` and `calendar_event_create`; there is no CalDAV fallback.
The calendar surface remains feature-disabled at the route gate when the
capability is missing.

`POST /calendars/{calendar_id}/events` accepts only these body fields:

- `summary` (required, non-empty string; mapped to JSCalendar `title`)
- `start` and `end` (required RFC 3339 timestamps with an explicit `Z` or
  `±HH:MM` offset; date-only, floating and offset-less values are refused and
  `end` must be after `start`; converted to UTC and mapped to JSCalendar local
  `start`, `timeZone: "Etc/UTC"` and an ISO 8601 `duration` such as `PT1H30M`,
  with UTC `start`/`end` echoed in the response)
- `description` (optional non-empty string, multi-line allowed; mapped to
  JSCalendar `description`)
- `location` (optional non-empty single-line string; mapped to JSCalendar
  `locations: {"1": {"@type": "Location", "name": ...}}`)

The `calendar_id` path segment is required and becomes the JSCalendar
`calendarIds: {calendar_id: true}` map. Unknown fields, `ical`/`ics` fields,
raw iCalendar bodies or `BEGIN:VCALENDAR`/`BEGIN:VEVENT` content, attendee,
participant, recurrence, timezone override and other fields are rejected with
400 JSON before any provider call. Creation issues only `CalendarEvent/set`
with a single `create` entry and `sendSchedulingMessages: false`; there is no
calendar create/rename/delete and no event update/delete/query route. A wrong
or unknown calendar id is mapped from the provider's `notCreated` SetError to a
4xx JSON error. A successful create returns 201 with `id`, `calendarId`,
`summary`, UTC `start`/`end` and any supplied `description`/`location`.

## Image and deployment

`image/Containerfile` derives from `ARG
PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, builds the
stdlib-only wheel in a builder stage, installs it into `/app/venv` with no index
or third-party dependency, and runs as numeric `USER 1000:1000`. It has no
`Secret=` requirement, no secret file path and no state directory. The runtime
container is owned by the `agent` component's `agent-jmap.container`; this unit
provides the tested package, image and catalog/publish plumbing. The broker
`agentgateway` is the only holder of the Thundermail app password and injects
it as `x-thundermail-password` over the internal `agent-jmap.network` bridge;
the adapter mounts no secret, and the assistant-only live proofs are in
`units/hosts/server/runbook.md` §5.5–§5.6.

## Run

```sh
python3 -m homelab.agent_jmap
```

The process refuses arguments and binds only the fixed `10.89.77.3:18013`
listener. For local development, tests construct the real server on a loopback
ephemeral port with a fake provider transport.

## Authenticated read-only session probe before cutover

The live proof must run this read-only probe with the existing Thundermail app
password before the gateway cutover. It checks that the password
authenticates to JMAP, that the session advertises the expected mail and Sieve
capabilities, and that `Mailbox/get` and `SieveScript/get` succeed for the
primary account without printing the secret or any mail/script content. Record
the session URL, capabilities, account id, calendar capability presence and the
method response outcomes (including any error type). If authentication fails or
mail or Sieve JMAP is unavailable, stop before the gateway cutover and
re-plan. Tests use fixtures and never require this credential.

```sh
THUNDERMAIL_APP_PASSWORD_FILE=/path/to/decrypted-agent-thundermail-app-password \
python3 - <<'PY'
import base64
import http.client
import json
import os
import urllib.parse

ORIGIN = "https://mail.thundermail.com"
ACCOUNT = "smores@thundermail.com"
MAIL = "urn:ietf:params:jmap:mail"
SIEVE = "urn:ietf:params:jmap:sieve"
CALENDAR = "urn:ietf:params:jmap:calendars"
password = open(os.environ["THUNDERMAIL_APP_PASSWORD_FILE"], encoding="utf-8").read().strip()
auth = "Basic " + base64.b64encode(f"{ACCOUNT}:{password}".encode()).decode("ascii")

def request(method, path, body=None):
    conn = http.client.HTTPSConnection("mail.thundermail.com", 443, timeout=30)
    headers = {"Authorization": auth, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    payload = response.read()
    status = response.status
    conn.close()
    return status, payload

session_path = "/jmap/session"
status, body = request("GET", session_path)
if status == 404:
    session_path = "/.well-known/jmap"
    status, body = request("GET", session_path)
print("session_http_status", status)
if status != 200:
    raise SystemExit("Thundermail JMAP session failed; stop before the gateway cutover")
session = json.loads(body)
print("session_url", ORIGIN + session_path)
capabilities = session.get("capabilities", {})
primary = session.get("primaryAccounts", {})
accounts = session.get("accounts", {})
print("capabilities", sorted(capabilities))
print("primary_accounts", {
    key: value for key, value in primary.items() if key in (MAIL, SIEVE, CALENDAR)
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
api_candidate = (
    ORIGIN + raw_api_url
    if raw_api_url.startswith("/") and not raw_api_url.startswith("//")
    else raw_api_url
)
api_url = urllib.parse.urlsplit(api_candidate)
if (
    api_url.scheme != "https"
    or api_url.hostname != "mail.thundermail.com"
    or api_url.netloc not in ("mail.thundermail.com", "mail.thundermail.com:443")
):
    raise SystemExit("session apiUrl left the fixed origin; stop before the gateway cutover")
for capability, method in ((MAIL, "Mailbox/get"), (SIEVE, "SieveScript/get")):
    account = account_for(capability)
    if account is None:
        raise SystemExit(f"missing primary/account {capability}; stop before the gateway cutover")
    payload = json.dumps({
        "using": ["urn:ietf:params:jmap:core", capability],
        "methodCalls": [[method, {"accountId": account}, "0"]],
    })
    api_path = urllib.parse.urlunsplit(("", "", api_url.path or "/", api_url.query, ""))
    status, body = request("POST", api_path, body=payload)
    print(method, "http_status", status)
    if status != 200:
        raise SystemExit(f"{method} failed; stop before the gateway cutover")
    response = json.loads(body)
    method_name, arguments, _call_id = response["methodResponses"][0]
    if method_name == "error":
        print(method, "error_type", arguments.get("type"))
        raise SystemExit(f"{method} rejected; stop before the gateway cutover")
    print(method, "response_fields", sorted(arguments.keys()))
calendar_account = account_for(CALENDAR)
print("calendar_capability_present", calendar_account is not None)
if calendar_account is not None:
    payload = json.dumps({
        "using": ["urn:ietf:params:jmap:core", CALENDAR],
        "methodCalls": [["Calendar/get", {"accountId": calendar_account}, "0"]],
    })
    api_path = urllib.parse.urlunsplit(("", "", api_url.path or "/", api_url.query, ""))
    status, body = request("POST", api_path, body=payload)
    print("Calendar/get", "http_status", status)
    if status != 200:
        raise SystemExit("Calendar/get failed; stop or omit calendar tools before the gateway cutover")
    method_name, arguments, _call_id = json.loads(body)["methodResponses"][0]
    if method_name == "error":
        print("Calendar/get", "error_type", arguments.get("type"))
        raise SystemExit("Calendar/get rejected; stop or omit calendar tools before the gateway cutover")
    print("Calendar/get", "response_fields", sorted(arguments.keys()))
PY
```

## Tests

```sh
uv run --locked --all-packages pytest units/agents/agent-jmap/tests -q
```
