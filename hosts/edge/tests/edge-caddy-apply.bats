#!/usr/bin/env bats
# bats file_tags=deploy
# The Caddy configuration is native Materia gateway component state.
#
# The Caddyfile and static site are installed by Materia, so a sync replaces a
# file caddy.service is already running: nothing re-reads it until the
# component's caddy-apply program runs. Three steps, and each is the reason the
# next is safe: `caddy validate` parses the installed file with the operator's
# environment, the packaged unit is restarted to load it, and the public names
# are asked for the answer each one owns. A file that does not parse stops
# before the running config is touched; a name that does not answer is a counted
# failure.
#
#   bats hosts/edge/tests/edge-caddy-apply.bats
load ../../../tests/helpers

apply=apps/materia/components/gateway/caddy-apply.sh

setup() {
    stub=$BATS_TEST_TMPDIR/stub
    install -d "$stub"
    log=$BATS_TEST_TMPDIR/calls
    : >"$log"
    answers=$BATS_TEST_TMPDIR/answers
    install -d "$answers"
    config=$BATS_TEST_TMPDIR/Caddyfile
    printf 'photos.sammohr.dev {\n\treverse_proxy {$IMMICH_UPSTREAM}\n}\n' >"$config"
    env_file=$BATS_TEST_TMPDIR/edge.env
    printf 'EDGE_ACME_EMAIL=acme@example.invalid\nIMMICH_UPSTREAM=https://immich.example.invalid\n' \
        >"$env_file"

    # caddy answers `validate` and proves it was handed the merged file with the
    # environment the operator's file supplies -- the two things the step is for.
    cat >"$stub/caddy" <<'EOF'
#!/usr/bin/env bash
printf 'caddy %s\n' "$*" >>"$STUB_LOG"
[[ $1 == validate ]] || exit 9
[[ " $* " == *" --config $STUB_CONFIG "* ]] || exit 9
[[ -n ${IMMICH_UPSTREAM:-} ]] || exit 9
exit "${STUB_VALIDATE_RC:-0}"
EOF
    cat >"$stub/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'systemctl %s\n' "$*" >>"$STUB_LOG"
[[ $1 == restart && $2 == caddy.service ]] || exit 9
exit "${STUB_RESTART_RC:-0}"
EOF
    # curl answers by the name the probe resolved, and fails to connect when the
    # test gave that name no answer.
    cat >"$stub/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl %s\n' "$*" >>"$STUB_LOG"
out='' hdr='' url=''
while (($#)); do
    case $1 in
        --output) out=$2; shift 2 ;;
        --dump-header) hdr=$2; shift 2 ;;
        --write-out | --max-time) shift 2 ;;
        --resolve) name=$2; shift 2 ;;
        -*) shift ;;
        *) url=$1; shift ;;
    esac
done
[[ ${url#https://} == "${name%%:*}"/* ]] || exit 9
# The resolve value is name:port:address; a test keys its answers by name:port.
key=${name%:*}
printf 'body of %s\n' "$url" >"$out"
: >"$hdr"
[[ -r $STUB_ANSWERS/$key ]] || exit 7
read -r code <"$STUB_ANSWERS/$key"
[[ -r $STUB_ANSWERS/$key.headers ]] && cat "$STUB_ANSWERS/$key.headers" >"$hdr"
printf '%s' "$code"
EOF
    chmod +x "$stub"/*
    export STUB_LOG=$log STUB_CONFIG=$config STUB_ANSWERS=$answers
    export PATH=$stub:$PATH
    # Absolute paths by default, as the installed program has them: the suite
    # names the stubs outright rather than relying on the PATH above.
    export CADDY_BIN=$stub/caddy SYSTEMCTL_BIN=$stub/systemctl CURL_BIN=$stub/curl
    export CADDY_CONFIG=$config CADDY_ENV_FILE=$env_file
}

# answer <name> <code> [<header line>...]: what the name answers on 443.
answer() {
    local name=$1 code=$2
    shift 2
    printf '%s\n' "$code" >"$answers/$name:443"
    : >"$answers/$name:443.headers"
    for line; do printf '%s\n' "$line" >>"$answers/$name:443.headers"; done
}

# all_names_answer: the signature each public name owns.
all_names_answer() {
    answer photos.sammohr.dev 200
    answer opds.sammohr.dev 401 'WWW-Authenticate: Basic realm="OPDShelf"'
    answer recovery.sammohr.dev 401 'WWW-Authenticate: Basic realm="Smores recovery", charset="UTF-8"'
    answer bootstrap.sammohr.dev 302
    answer mta-sts.sammohr.dev 200
    answer cache.sammohr.dev 200
    answer sammohr.dev 200
    answer resume.sammohr.dev 302 \
        'Location: https://github.com/smores56/resume/releases/latest/download/samuel-mohr-resume.pdf'
    answer keyboards.sammohr.dev 301 'Location: https://github.com/smores56/keyboards'
    answer www.sammohr.dev 301 'Location: https://sammohr.dev/'
}

@test "the merged config is validated, loaded and only then proved" {
    all_names_answer

    run bash "$apply"
    assert_success
    grep -qxF "caddy validate --config $config --adapter caddyfile" "$log"
    grep -qxF 'systemctl restart caddy.service' "$log"
    # Each step before the next: the file parses, caddy is serving it, and the
    # names the file declares are what answers.
    assert [ "$(grep -nxF "caddy validate --config $config --adapter caddyfile" "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl restart caddy.service' "$log" | cut -d: -f1)" ]
    assert [ "$(grep -nxF 'systemctl restart caddy.service' "$log" | cut -d: -f1)" \
        -lt "$(grep -n '^curl ' "$log" | head -n1 | cut -d: -f1)" ]
    # Every probe is the box's own 443, so the answer is the handler a stranger
    # reaches and not a DNS or hairpin detour.
    for name in sammohr.dev resume.sammohr.dev keyboards.sammohr.dev www.sammohr.dev bootstrap.sammohr.dev mta-sts.sammohr.dev cache.sammohr.dev photos.sammohr.dev opds.sammohr.dev recovery.sammohr.dev; do
        grep -qF -- "--resolve $name:443:127.0.0.1" "$log"
    done
    # The policy is the one endpoint the name answers; its root is a 404.
    grep -qF 'https://mta-sts.sammohr.dev/.well-known/mta-sts.txt' "$log"
    # The cache is owned through mbx-cache's unauthenticated readiness endpoint.
    grep -qF 'https://cache.sammohr.dev/v1/status' "$log"
    assert_output --partial '7 owned names answered'
    assert_output --partial 'photos.sammohr.dev 200'
    assert_output --partial 'cache.sammohr.dev answers the cache health probe (200)'
}

@test "a config that does not parse never replaces the running one" {
    all_names_answer
    export STUB_VALIDATE_RC=1

    run bash "$apply"
    assert_failure
    refute grep -q 'systemctl' "$log"
    refute grep -q '^curl ' "$log"
    assert_output --partial 'does not validate'
}

@test "the load is a restart, because the config leaves caddy no reload path" {
    all_names_answer

    run bash "$apply"
    assert_success
    refute grep -q 'systemctl reload' "$log"
}

@test "an owned name that answers wrong stops the run and names itself" {
    all_names_answer
    answer sammohr.dev 502

    run bash "$apply"
    assert_failure
    assert_output --partial 'sammohr.dev'
    # The other owned names are still asked: one run says everything that is
    # broken.
    grep -qF -- '--resolve resume.sammohr.dev:443:127.0.0.1' "$log"
    grep -qF -- '--resolve mta-sts.sammohr.dev:443:127.0.0.1' "$log"
    assert_output --partial '1 of 7 owned names'
}

# The application names Caddy proxies to smortress are advisory: their status is
# the upstream's, so one request each is reported and never fails the apply.
@test "the smortress upstreams are advisory: 502 is reported, never fatal" {
    all_names_answer
    answer photos.sammohr.dev 502
    answer opds.sammohr.dev 502
    answer recovery.sammohr.dev 502

    run bash "$apply"
    assert_success
    assert_output --partial 'photos.sammohr.dev 502'
    assert_output --partial 'opds.sammohr.dev 502'
    assert_output --partial 'recovery.sammohr.dev 502'
    for name in photos opds recovery; do
        assert_equal "$(grep -cF -- "--resolve $name.sammohr.dev:443:127.0.0.1" "$log")" 1
    done
}

# The advisory names answer a diagnostic only, so their timeout is short: three
# unresponsive upstreams must not add an owned name's timeout to a green apply.
@test "the advisory probes use a short timeout" {
    all_names_answer

    run bash "$apply"
    assert_success
    for name in photos opds recovery; do
        grep -qF -- "--max-time 3 --resolve $name.sammohr.dev:443:127.0.0.1" "$log"
    done
}

# A name whose certificate is still being issued answers 000 for a few seconds
# after the restart; the probe retries that rather than failing a correct config.
@test "a certificate still being issued is retried, not failed" {
    all_names_answer
    cat >"$stub/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl %s\n' "$*" >>"$STUB_LOG"
out='' hdr='' url='' name=''
while (($#)); do
    case $1 in
        --output) out=$2; shift 2 ;;
        --dump-header) hdr=$2; shift 2 ;;
        --write-out | --max-time) shift 2 ;;
        --resolve) name=$2; shift 2 ;;
        -*) shift ;;
        *) url=$1; shift ;;
    esac
done
printf 'body of %s\n' "$url" >"$out"
: >"$hdr"
key=${name%:*}
if [[ $key == www.sammohr.dev ]]; then
    attempts=$(cat "$STUB_ANSWERS/www.attempt" 2>/dev/null || printf 0)
    if ((attempts < 2)); then
        printf '%s\n' "$((attempts + 1))" >"$STUB_ANSWERS/www.attempt"
        exit 7
    fi
fi
read -r code <"$STUB_ANSWERS/$key"
[[ -r $STUB_ANSWERS/$key.headers ]] && cat "$STUB_ANSWERS/$key.headers" >"$hdr"
printf '%s' "$code"
EOF
    chmod +x "$stub/curl"
    export CADDY_PROBE_RETRY_SECONDS=3

    run bash "$apply"
    assert_success
    assert_output --partial 'ok www.sammohr.dev answers the apex redirect (301)'
    assert_output --partial '7 owned names answered'
}

# The two redirect names are proved by their exact Location as well as their
# status, so a target that drifted is a failure here rather than a reader's
# surprise.
@test "a redirect whose Location drifted fails the run" {
    all_names_answer
    answer resume.sammohr.dev 302 'Location: https://github.com/smores56/other/releases/latest/download/x.pdf'

    run bash "$apply"
    assert_failure
    assert_output --partial 'resume.sammohr.dev'
    assert_output --partial "got '302' to 'https://github.com/smores56/other/releases/latest/download/x.pdf'"
}

@test "the keyboards redirect is pinned to its exact Location" {
    all_names_answer
    answer keyboards.sammohr.dev 301 'Location: https://github.com/smores56/other'

    run bash "$apply"
    assert_failure
    assert_output --partial 'keyboards.sammohr.dev'
}

# The www redirect keeps the request path, so the Location is the apex plus the
# path the probe asked for; a target that drifted fails here.
@test "the www redirect is pinned to the apex path" {
    all_names_answer
    answer www.sammohr.dev 301 'Location: https://sammohr.dev/other'

    run bash "$apply"
    assert_failure
    assert_output --partial 'www.sammohr.dev'
}

@test "the owned set contains no advisory smortress-proxied name" {
    # photos, opds and recovery proxy to smortress and stay advisory: an owned
    # probe of one would put an upstream's status back into the apply verdict.
    # cache.sammohr.dev is the deliberate exception, owned through mbx-cache's
    # unauthenticated /v1/status readiness probe.
    for name in photos opds recovery; do
        refute grep -qE "^[[:space:]]*(expect_status|expect_redirect) $name\.sammohr\.dev " "$apply"
        assert grep -qF "probe_advisory $name.sammohr.dev" "$apply"
    done
    for name in sammohr.dev resume.sammohr.dev keyboards.sammohr.dev www.sammohr.dev bootstrap.sammohr.dev mta-sts.sammohr.dev cache.sammohr.dev; do
        assert grep -qE "^[[:space:]]*expect_(status|redirect) $name " "$apply"
    done
}

@test "a cache health probe answer other than 200 fails the run" {
    all_names_answer
    answer cache.sammohr.dev 503

    run bash "$apply"
    assert_failure
    assert_output --partial 'cache.sammohr.dev'
    assert_output --partial "got '503', expected 200"
}

@test "a box with no operator environment has nothing to apply" {
    rm -f "$env_file"

    run bash "$apply"
    assert_success
    refute grep -q 'caddy ' "$log"
    assert_output --partial 'nothing to apply'
}

# The program belongs to the native Materia gateway component: its manifest
# installs the script under /var/lib/materia/scripts and wires the lazy
# oneshot service that runs it when a resource changes. No host fact or
# sysext payload names it any more, and the source has to be executable in the
# tree because the component script is installed as a program.
@test "the Materia gateway component ships the program and wires its service" {
    grep -qF 'Scripts = ["caddy-apply.sh"]' apps/materia/components/gateway/MANIFEST.toml
    grep -qF 'Service = "caddy-apply.service"' apps/materia/components/gateway/MANIFEST.toml
    grep -qF 'ExecStart=/var/lib/materia/scripts/caddy-apply.sh' \
        apps/materia/components/gateway/caddy-apply.service
    run test -x apps/materia/components/gateway/caddy-apply.sh
    assert_success
    refute grep -qE '^SYSEXT_' units/platform/state/hosts.d/edge.env
    refute test -e hosts/edge/sysext/payload.tsv
}
