# shellcheck shell=bash
# The shared half of the verifier suite (SDLC #798 T2, #1025; split by #1049):
# the preamble, the fake GitHub API and the registry behind it, the per-test
# fixture, and the drivers more than one section file reads -- one verifier run,
# one bounded drain run, and the world a verdict is read from.
#
# Sourced by tests/deploy/verify*.bats through `load ./verify_lib`; bats sources
# it afresh for every test, so it only defines functions and the paths they read.
# A driver a single section file reads (record_platform, accepted, denied, the
# per-entry drain fixtures) stays in that file, as in platform_lib.bash.
# shellcheck disable=SC2154,SC2034

# The verifier both hosts install (lib/deploy/verify.py). What this suite answers
# is the server's policy: the two-repository allowlist, the 120 s API cache, and
# a commit with no image being not-deployable rather than a failure.
verify=lib/deploy/verify.py
policy=lib/deploy/policy.d/server.json
lib=scripts/deploy-state.sh
drain=scripts/deploy-drain.sh

commit=0123456789abcdef0123456789abcdef01234567
deployed=fedcba9876543210fedcba9876543210fedcba98
tag=sha-${commit:0:12}
index_digest="sha256:$(printf '1%.0s' {1..64})"
manifest_digest="sha256:$(printf '2%.0s' {1..64})"
arm64_digest="sha256:$(printf '3%.0s' {1..64})"
config_digest="sha256:$(printf '4%.0s' {1..64})"

id_a=11111111-1111-4111-8111-111111111111
id_b=22222222-2222-4222-8222-222222222222
id_c=33333333-3333-4333-8333-333333333333
id_d=44444444-4444-4444-8444-444444444444
id_e=55555555-5555-4555-8555-555555555555
id_g=77777777-7777-4777-8777-777777777777

base_doc=$(jq -nc \
    --arg platform "$commit" --arg apps "$commit" \
    --arg name "$tag" --arg index "$index_digest" --arg manifest "$manifest_digest" \
    --arg arm64 "$arm64_digest" --arg config "$config_digest" --arg label "$commit" '
  {tip: {"homelab-platform": $platform, "homelab-apps": $apps},
   compare: "ahead",
   github_status: null,
   stall: false,
   tag: {found: true, name: $name, index: true, index_digest: $index,
         manifest: $manifest, arm64: $arm64, config: $config, label: $label}}')

# --- the fake GitHub API and registry ----------------------------------------
# The scenario file is re-read on every request, so a test changes the world
# between two verifier runs without restarting the server; the request log is
# what proves a cache hit issued no HTTP call at all. The script is the same for
# every test and is written once; each test starts its own instance, so no world
# or request log crosses between them.

verify_setup_file() {
    local dir=$BATS_FILE_TMPDIR

    cat >"$dir/server.py" <<'PY'
"""One loopback server for the GitHub API and the ghcr registry.

The scenario file is re-read on every request so a test changes the world
between two verifier runs without restarting the server; the request log is what
proves a cache hit issued no HTTP call at all.
"""

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCENARIO, REQUESTS, PORT = sys.argv[1], sys.argv[2], int(sys.argv[3])

INDEX_TYPE = "application/vnd.oci.image.index.v1+json"
MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"


STATE = {"mtime": None, "seen": {}}


def scenario():
    """The world, with a per-path request count that restarts when it changes.

    The count is what proves a 401 refreshes the token exactly once: within one
    verifier run the world does not change, so the second attempt sees two.
    """
    stamp = os.stat(SCENARIO).st_mtime_ns
    if stamp != STATE["mtime"]:
        STATE["mtime"] = stamp
        STATE["seen"] = {}
    with open(SCENARIO) as handle:
        return json.load(handle)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _record(self):
        with open(REQUESTS, "a") as handle:
            handle.write(self.path + "\n")

    def _send(self, status, document=None, headers=None):
        body = b"" if document is None else json.dumps(document).encode()
        try:
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            # A client that hit its deadline hung up mid-answer; that is the
            # test's point, not a server failure.
            pass

    def do_GET(self):
        self._record()
        world = scenario()
        path = self.path.split("?", 1)[0]
        if world.get("stall"):
            time.sleep(float(world.get("stall_seconds", 10)))
        if path == "/token":
            self._send(200, {"token": "anonymous-test-token"})
            return
        if path.startswith("/repos/"):
            if world.get("github_status"):
                self._send(world["github_status"], {"message": "no"})
                return
            if path.endswith("/git/ref/heads/main"):
                repo = path.split("/")[3]
                self._send(200, {"ref": "refs/heads/main", "object": {"sha": world["tip"][repo]}})
                return
            if "/compare/" in path:
                self._send(200, {"status": world["compare"], "ahead_by": 1})
                return
        image = world["tag"]
        if "/manifests/" in path:
            ref = path.rsplit("/", 1)[1]
            STATE["seen"][path] = STATE["seen"].get(path, 0) + 1
            if world.get("registry_401") and ref == image["name"] and STATE["seen"][path] == 1:
                self._send(401, {"errors": [{"code": "UNAUTHORIZED"}]})
                return
            digest = image["index_digest"] if image["index"] and ref == image["name"] else image["manifest"]
            if not image["found"] or ref not in (image["name"], image["manifest"], image["index_digest"]):
                self._send(404, {"errors": [{"code": "MANIFEST_UNKNOWN"}]})
                return
            if ref == image["name"]:
                if image["index"]:
                    document = {
                        "schemaVersion": 2,
                        "mediaType": INDEX_TYPE,
                        "manifests": [
                            {
                                "mediaType": MANIFEST_TYPE,
                                "digest": image["arm64"],
                                "platform": {"os": "linux", "architecture": "arm64"},
                            },
                            {
                                "mediaType": MANIFEST_TYPE,
                                "digest": image["manifest"],
                                "platform": {"os": "linux", "architecture": "amd64"},
                            },
                        ],
                    }
                else:
                    document = manifest(image)
            else:
                document = manifest(image)
            self._send(
                200,
                document,
                {
                    "Content-Type": INDEX_TYPE if document.get("manifests") else MANIFEST_TYPE,
                    "Docker-Content-Digest": digest,
                },
            )
            return
        if "/blobs/" in path:
            labels = {} if image.get("label") is None else {"org.opencontainers.image.revision": image["label"]}
            self._send(200, {"architecture": "amd64", "os": "linux", "config": {"Labels": labels}})
            return
        self._send(404, {})


def manifest(image):
    return {
        "schemaVersion": 2,
        "mediaType": MANIFEST_TYPE,
        "config": {"mediaType": "application/vnd.oci.image.config.v1+json", "digest": image["config"], "size": 7},
        "layers": [],
    }


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever(poll_interval=0.1)
PY

    # The platform snapshot gate is T3 and has its own suite
    # (tests/deploy/platform-*.bats); what this suite proves is that a verified
    # platform entry reaches it with the digests the verdict resolved.
    cat >"$dir/fake-platform" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_PLATFORM_LOG"
exit "${FAKE_PLATFORM_EXIT:-0}"
STUB
    # The apps apply is T5 and has its own suite; what this suite proves is that
    # the drain hands a verified apps entry to it and acts on its exit code.
    cat >"$dir/fake-apps" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_APPS_LOG"
exit "${FAKE_APPS_EXIT:-0}"
STUB
    chmod 0755 "$dir/fake-platform" "$dir/fake-apps"
}

verify_setup() {
    local file tool

    work=$BATS_TEST_TMPDIR
    scenario_file=$work/scenario.json
    requests=$work/requests.log
    state_dir=$work/state
    : >"$requests"

    for file in "$verify" "$policy" "$lib" "$drain"; do
        [[ -r $file ]] || fail "$file is missing"
    done
    for tool in jq python3 timeout; do
        command -v "$tool" >/dev/null || fail "$tool is required"
    done

    mkdir -p "$state_dir/queue" "$state_dir/work"
    chmod 0700 "$state_dir" "$state_dir/queue"

    export DEPLOY_STATE_DIR=$state_dir
    export DEPLOY_LOCK_FILE=$work/deploy.lock
    export DEPLOY_JOURNAL_MAX_BYTES=5242880
    export DEPLOY_VERIFY_BIN=$repo_root/$verify
    # The program reads its inputs -- allowlist, images, cache window, what an
    # absent artifact means -- from this host's table, so the drain the tests
    # start verifies by them too.
    export DEPLOY_VERIFY_POLICY=$repo_root/$policy
    export DEPLOY_PLATFORM_BIN=$BATS_FILE_TMPDIR/fake-platform
    export DEPLOY_APPS_BIN=$BATS_FILE_TMPDIR/fake-apps
    export FAKE_PLATFORM_LOG=$work/platform-calls
    export FAKE_APPS_LOG=$work/apps-calls
    : >"$FAKE_PLATFORM_LOG"
    : >"$FAKE_APPS_LOG"
    # shellcheck source=/dev/null
    source "$lib"

    port=$(free_port)
    base=http://127.0.0.1:$port
    start_server
    wait_ready
}

verify_teardown() {
    kill "$server_pid" 2>/dev/null || true
    wait 2>/dev/null || true
}

free_port() {
    python3 -c 'import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()'
}

# Assigns `server_pid`: a command substitution would run in a subshell and the
# teardown would then have no pid to kill.
start_server() {
    python3 "$BATS_FILE_TMPDIR/server.py" "$scenario_file" "$requests" "$port" \
        >"$work/server.log" 2>&1 &
    server_pid=$!
}

# The shell suite reported the server's readiness as a check of its own; a server
# that never answers is a broken fixture, so it fails the file with its log
# instead of hanging or reporting a hole in the verifier.
wait_ready() {
    local _
    for _ in $(seq 1 100); do
        if python3 -c 'import socket, sys
s = socket.socket()
s.settimeout(0.2)
sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)' "$port"; then
            return 0
        fi
        sleep 0.1
    done
    fail "the fake GitHub and registry never answered on $base: $(cat "$work/server.log")"
}

# --- the fixture -------------------------------------------------------------
scenario() { # <jq-filter>; the base world with one thing changed, cache cold
    jq -c "$1" <<<"$base_doc" >"$scenario_file"
    # Keyed by URL, so a new world behind the same URL must not be served from the
    # previous answer.
    cache_clear
}

seed_state() { # <platform-commit> [<apps-commit>]
    state_record_verified homelab-platform "$1" "$index_digest" "$manifest_digest" || return 1
    [[ -n ${2:-} ]] && state_record_verified homelab-apps "$2"
    return 0
}

denylist_clear() { rm -f "$state_dir/denylist.json"; }

queue_seed() { # <id> <repo> <commit>
    jq -nc --arg id "$1" --arg repo "$2" --arg commit "$3" --argjson at "$(date +%s)" \
        '{schema:1,id:$id,repo:$repo,commit:$commit,queued_at:$at,source:"event"}' |
        atomic_write "$state_dir/queue/$1.json"
}

# The event record the appender wrote, read the way the shell suite read it.
journal_field() { # <event> <jq-path>
    jq -r "select(.event==\"$1\") | $2" "$state_dir/journal.jsonl" 2>/dev/null
}

# A file the subject never wrote is zero calls, not a reader error.
count_in() { # <file> <pattern>
    local n
    n=$(grep -c -- "$2" "$1" 2>/dev/null) || n=${n:-0}
    printf '%s\n' "${n:-0}"
}

json_is() { # <doc> <jq-filter> <expected>
    assert_equal "$(jq -r "$2" <<<"$1" 2>/dev/null)" "$3"
}

# One verifier run: its verdict in $out, its exit code in $rc, its stderr in a
# file a usage error can be read from.
run_verify() { # <repo> <commit> [<timeout-seconds>]
    local repo=$1 sha=$2 limit=${3:-30}
    rc=0
    out=$(DEPLOY_STATE_DIR="$state_dir" DEPLOY_GITHUB_API="$base" DEPLOY_REGISTRY="$base" \
        DEPLOY_VERIFY_TIMEOUT="$limit" python3 "$verify" --repo "$repo" --commit "$sha" \
        2>"$work/verify.err") || rc=$?
}

# drain_once [VAR=value ...]: one bounded run of the drain; its exit code in
# $drain_rc, its output in $work/drain.out.
drain_once() {
    drain_rc=0
    env "$@" \
        DEPLOY_STATE_DIR="$state_dir" DEPLOY_LOCK_FILE="$work/deploy.lock" \
        DEPLOY_VERIFY_BIN="$repo_root/$verify" DEPLOY_GITHUB_API="$base" DEPLOY_REGISTRY="$base" \
        DEPLOY_VERIFY_TIMEOUT=30 DEPLOY_DRAIN_RESCAN_PAUSE=0 \
        timeout 60 bash "$drain" >"$work/drain.out" 2>&1 || drain_rc=$?
}

# The old suite's `if drain_run; then ok; else bad "$(cat drain.out)"`: a drain
# that fails prints what it said.
assert_drain_ok() {
    if ((drain_rc != 0)); then fail "$(cat "$work/drain.out")"; fi
}

# A world the verifier must judge: the scenario `$1` over a deployed platform
# commit, then one run against the proposed commit.
gated() { # <jq-filter>
    scenario "$1"
    seed_state "$deployed" >/dev/null
    run_verify homelab-platform "$commit"
}
