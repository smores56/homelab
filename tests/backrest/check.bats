#!/usr/bin/env bats
# bats file_tags=backrest
# The recovery reader's load-bearing invariants (#707, hosted on smortress by
# SDLC #953; trimmed to the invariants by #1111 T5).
#
# What stays is what no live run can reach without hours of streaming: the
# guard's refusals and rewrites, run for real; the Worker's deployment shape; the
# read-only surface the entrypoint renders; and that no restic or R2 credential
# is committed or shipped to the public edge.
#
# What is not here, because another suite proves it: the Containerfile install
# and the pins are the image's (tests/image/server-image.bats), shellcheck is
# tests/lint.bats, and the edge's route with its credential absence is image
# content (the same suite's "the edge proxies the reader to the tailnet and runs
# none of its own"). The gate's own assertions are not restated from its source:
# `scripts/gate.sh` runs them against the real repository, which is the proof.
#
# The two node checks are skipped together when this host cannot run them, which
# is what the shell suite did: the toolchain is the CI job's to install.
#
#   bats tests/backrest/check.bats
load ../helpers

dir=backrest
index=$dir/src/index.ts
entry=$dir/container/entrypoint.sh
reader=hosts/server/units/systemd/smortress-backrest.service
edge_caddyfile=hosts/edge/rootfs/usr/share/smoresnet/Caddyfile

# has <needle> <file>: the file must carry the literal text.
has() {
    grep -qF -- "$1" "$2" && return 0
    printf '%s not found in %s\n' "$1" "$2" >&2
    return 1
}

# hasnt <needle> <file>: the file must not carry the literal text.
hasnt() {
    grep -qF -- "$1" "$2" || return 0
    printf '%s found in %s\n' "$1" "$2" >&2
    return 1
}

# --- deployment configuration ------------------------------------------------
# The Worker is a container-backed Durable Object on a name the owner gives it:
# no workers.dev, no custom domain of its own, and no repository or credential
# in the committed config, because both come from the deploy wrapper's inputs.

@test "wrangler.json is valid JSON" {
    jq -e . "$dir/wrangler.json" >/dev/null 2>&1
}

@test "isolated worker on a custom domain" {
    jq -e '.name == "smortress-backrest" and .workers_dev == false' "$dir/wrangler.json"
}

@test "durable_object scheduling policy" {
    jq -e '.containers[0].scheduling_policy == "durable_object"' "$dir/wrangler.json"
}

@test "Durable Object export declared" {
    jq -e '.exports.Backrest.type == "durable-object"' "$dir/wrangler.json"
}

# The reader moved to the edge (T2): the Worker must not claim the name, or
# Cloudflare keeps a proxied custom domain in front of the VPS record.
@test "no Worker custom domain claims recovery.sammohr.dev" {
    jq -e '([.routes // [] | .[].pattern] | index("recovery.sammohr.dev")) == null' "$dir/wrangler.json"
}

@test "the edge serves recovery.sammohr.dev" {
    has "recovery.sammohr.dev {" "$edge_caddyfile"
}

# The reader is local to the edge (SDLC #1134): the route is loopback and the
# hand bootstrap no longer derives a tailnet recovery upstream.
@test "the edge serves the reader locally" {
    has 'forward_auth 127.0.0.1:9898' "$edge_caddyfile"
    hasnt 'RECOVERY_UPSTREAM' "$edge_caddyfile"
}

@test "the bootstrap no longer derives a reader Service upstream" {
    hasnt 'RECOVERY_UPSTREAM' scripts/edge-bootstrap.sh
}

# The on-box verify that refused an environment file with no reader upstream went
# with the hand bootstrap. The image refuses the same box earlier, at Caddy's own
# parse: the packaged unit's ExecStartPre validates the image Caddyfile against
# /etc/caddy/edge.env, and an unsets {$RECOVERY_UPSTREAM} is a proxy that does not
# start rather than three names that serve two applications.
@test "the image refuses a box with no reader upstream" {
    has 'ExecStartPre=/usr/bin/caddy validate --config /usr/share/smoresnet/Caddyfile' \
        hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-smoresnet.conf
    has 'EnvironmentFile=/etc/caddy/edge.env' \
        hosts/edge/rootfs/usr/lib/systemd/system/caddy.service.d/10-smoresnet.conf
}

@test "repository location is not a checked-in default" {
    jq -e '(.vars | has("BACKREST_REPO_URI") | not) and (.vars | has("BACKREST_REPO_GUID") | not)' "$dir/wrangler.json"
}

@test "no credential in wrangler.json" {
    hasnt "api_token" "$dir/wrangler.json"
}

# --- the read-only surface ---------------------------------------------------
# The entrypoint renders the reader's config, and these are the rules that keep
# it a reader: a lock and a cache it never takes, an initialisation and an
# unlock it never runs, no schedule it could fire, and authentication it cannot
# switch off. Nothing else renders this config, so they are asserted together.

@test "the rendered config is read-only, unlocked, unscheduled and authenticated" {
    bad=''
    for needle in '"--no-lock"' '"--no-cache"' 'autoInitialize: false' 'autoUnlock: false' \
        'plans: []' 'disabled: false'; do
        grep -qF -- "$needle" "$entry" || bad="$bad $needle"
    done
    assert_equal "$bad" ""
}

# The defaults are the host's: a host that forgets to override them cannot
# publish the port, lose the index, or reach the image's own restic.
@test "the defaults bind loopback, keep the host's restic and the host's state" {
    bad=''
    for needle in ': "${BACKREST_RESTIC:=/usr/bin/restic}"' ': "${BACKREST_BIND:=127.0.0.1:9899}"' \
        ': "${BACKREST_DATA:=/var/lib/backrest/data}"'; do
        grep -qF -- "$needle" "$entry" || bad="$bad $needle"
    done
    assert_equal "$bad" ""
}

# --- where the reader runs: smortress (SDLC #953) ----------------------------
# The corpus-read credential may not live on the public edge, so the reader, its
# guard and its watchdog are a smortress unit: it starts the guard rather than
# Backrest, both ports are loopback, its index lives outside any recovery group,
# and the credential is the operator's file rather than the unit's line.

@test "the reader unit starts the guard on loopback and carries no credential" {
    bad=''
    for needle in \
        'ExecStart=/usr/libexec/smortress-backrest-entrypoint /usr/libexec/backrest-guard' \
        'Environment=BACKREST_BIN=/usr/libexec/smortress-backrest' \
        'Environment=BACKREST_GUARD_ADDR=127.0.0.1:9898' \
        'Environment=BACKREST_UPSTREAM_ADDR=127.0.0.1:9899' \
        'EnvironmentFile=/etc/backrest/env' \
        'Restart=always' \
        'StateDirectory=backrest' \
        'StateDirectoryMode=0700'; do
        grep -qF -- "$needle" "$reader" || bad="$bad $needle"
    done
    for leaked in RESTIC_PASSWORD R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do
        grep -qF -- "$leaked" "$reader" && bad="$bad $leaked-in-the-unit"
    done
    assert_equal "$bad" ""
}

# --- credential absence ------------------------------------------------------
# A credential in the reader's own tree is committed whether or not the deploy
# reads it, and the entrypoint is what refuses the plaintext form.

@test "the entrypoint refuses a plaintext restic password and drops its credentials" {
    has 'RESTIC_PASSWORD is required' "$entry"
    has 'unset RESTIC_PASSWORD R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY' "$entry"
}

@test "no plaintext bcrypt in the worker source" {
    hasnt 'passwordBcrypt: "' "$index"
}

@test "no base64 bcrypt hash is committed" {
    ! grep -rEq 'JDJ[aby]J[A-Za-z0-9+/]{20,}' "$dir" --exclude-dir=node_modules
}

@test "no key material or restic password is committed" {
    ! grep -rEq '(BEGIN [A-Z ]*PRIVATE KEY|RESTIC_PASSWORD=[A-Za-z0-9])' "$dir" --exclude-dir=node_modules
}

# --- pinned image ------------------------------------------------------------
# No other suite reads this Dockerfile, so the base it builds on is asserted
# here: a floating tag would put whatever the registry serves today behind the
# reader's credentials.

@test "base image pinned by tag and digest" {
    grep -Eq '^FROM ghcr\.io/garethgeorge/backrest:v1\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}$' \
        "$dir/container/Dockerfile"
}

# --- the guard ---------------------------------------------------------------
# The guard is the only thing refusing the admin RPCs on a host without the
# Worker, so its refusals and rewrites run here rather than being asserted from
# source shape alone. Its assertion text carries how many checks it made, and a
# description is resolved before a test body runs: setup_file runs the guard once
# per file and the top level reads the count it left behind.
setup_file() {
    rc=0
    bash tests/backrest/guard.sh >"$BATS_FILE_TMPDIR/guard.out" 2>&1 || rc=$?
    printf '%s' "$rc" >"$BATS_FILE_TMPDIR/guard.rc"
}

guard_ok=0
if [[ -s ${BATS_FILE_TMPDIR:-}/guard.out ]]; then
    guard_ok=$(grep -c '^ok' "$BATS_FILE_TMPDIR/guard.out")
fi

@test "guard refusals and rewrites ($guard_ok checks)" {
    run cat "$BATS_FILE_TMPDIR/guard.rc"
    printf '%s\n' "$(cat "$BATS_FILE_TMPDIR/guard.out")"
    assert_equal "$output" 0
}

# --- the wire module ---------------------------------------------------------
# The Worker side of the same redaction is TypeScript, and its unit tests are the
# only place the protobuf rewrite runs. Both are skipped when this host has no
# working node toolchain.

typecheck() { (cd "$dir" && npx --no-install tsc --noEmit >/dev/null 2>&1); }
unit_tests() { (cd "$dir" && npm test >/dev/null 2>&1); }

# A node on PATH is not a toolchain: a mise shim with no version, or a
# half-installed node_modules, answers an error. Ask each tool to version itself
# before registering, and skip with the command that fixes it otherwise.
toolchain() { # <command...>: the command runs and succeeds
    "$@" >/dev/null 2>&1
}

if [[ -d $dir/node_modules ]] && toolchain npx --no-install tsc --version; then
    register "TypeScript typecheck" typecheck
else
    register_skip "TypeScript typecheck" \
        "run 'cd backrest && npm ci && npm run typecheck' (no working node toolchain here)"
fi

if [[ -d $dir/node_modules ]] && toolchain npm --version; then
    register "protobuf wire unit tests" unit_tests
else
    register_skip "protobuf wire unit tests" \
        "run 'cd backrest && npm ci && npm test' (no working node toolchain here)"
fi
