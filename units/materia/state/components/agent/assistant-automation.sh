#!/usr/bin/env bash
# Ensure the weekly assistant automation exists in the running OpenCode server.
# The OpenCode experimental automation API owns the schedule and deterministic
# session; Materia owns this convergent setup pass only. The server password is
# read from the rootful Podman secret and never printed or placed on argv.
set -euo pipefail
umask 077

python_bin=/usr/libexec/homelab/venv/bin/python
[[ -x $python_bin ]] || {
  printf 'assistant-automation: the host Python runtime is missing\n' >&2
  exit 1
}

exec "$python_bin" - <<'PY'
import base64
import json
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:49376"
SESSION_ID = "ses_weekly_briefing"
AUTOMATION_NAME = "Weekly assistant briefing"
PROMPT = (
    "Review the local sources mounted in this container (email and calendar "
    "under /opt/data, plus /srv/files, /srv/finance, /srv/history and "
    "/srv/sdlc) for the weekly assistant briefing. Write the briefing as a "
    "dated Markdown note under /srv/files/notes/ and keep it concise and "
    "actionable."
)

try:
    secret = subprocess.check_output(
        [
            "podman",
            "secret",
            "inspect",
            "--showsecret",
            "--format",
            "{{.SecretData}}",
            "materia-agent-assistant-password",
        ],
        text=True,
    ).rstrip("\n")
except (OSError, subprocess.CalledProcessError):
    raise SystemExit("assistant-automation: the assistant password secret is unavailable")
if not secret:
    raise SystemExit("assistant-automation: the assistant password secret is empty")

auth = "Basic " + base64.b64encode(("opencode:" + secret).encode()).decode()


def request(method, path, data=None, attempts=1):
    body = None if data is None else json.dumps(data).encode()
    headers = {
        "Authorization": auth,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    last_error = None
    for attempt in range(attempts):
        req = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read()
            return json.loads(raw) if raw else None
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(2)
    raise SystemExit(f"assistant-automation: OpenCode API unavailable ({last_error})")


request("GET", "/api/info", attempts=30)
session = {"id": SESSION_ID, "title": "Weekly assistant briefing", "location": {"directory": "/opt/data"}}
request("POST", "/api/session", session)
listed = request("GET", "/api/experimental/automation") or {}
existing = [item for item in listed.get("data", []) if item.get("name") == AUTOMATION_NAME]
if existing:
    print("assistant-automation: weekly automation already present")
    raise SystemExit(0)

automation = {
    "name": AUTOMATION_NAME,
    "directory": "/opt/data",
    "trigger": {"type": "cron", "cron": "0 8 * * 1", "tz": "America/New_York"},
    "action": {
        "type": "prompt",
        "prompt": PROMPT,
        "to": {"session": SESSION_ID},
    },
}
request("POST", "/api/experimental/automation", automation)
print("assistant-automation: weekly automation created (Monday 08:00 America/New_York)")
PY
