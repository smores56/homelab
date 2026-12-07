#!/usr/bin/env bats
# bats file_tags=deploy
# The Caddy configuration rides the runtime extension (SDLC #1244).
#
# The Caddyfile and the two units that serve it are payload rows, so a merge
# replaces a file caddy.service is already running: nothing re-reads it until the
# host's apply program runs. Three steps, and each is the reason the next is
# safe: `caddy validate` parses the merged file with the operator's environment,
# the packaged unit is restarted to load it, and the public names are asked for
# the answer each one owns. A file that does not parse stops before the
# running config is touched; a name that does not answer is a counted failure.
#
#   bats tests/deploy/edge-caddy-apply.bats
load ../helpers

apply=hosts/edge/rootfs/usr/libexec/caddy-apply
payload=hosts/edge/sysext/payload.tsv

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
[[ ${url#https://} == "${name%%:*}/" ]] || exit 9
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
    answer sammohr.dev 200
    answer resume.sammohr.dev 302 \
        'Location: https://github.com/smores56/resume/releases/latest/download/samuel-mohr-resume.pdf'
    answer keyboards.sammohr.dev 301 'Location: https://github.com/smores56/keyboards'
    answer www.sammohr.dev 301 'Location: https://sammohr.dev/'
}

@test "the merged config is validated, loaded and only then proved" {
    all_names_answer

    run "$apply"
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
    for name in photos.sammohr.dev opds.sammohr.dev recovery.sammohr.dev bootstrap.sammohr.dev sammohr.dev resume.sammohr.dev keyboards.sammohr.dev www.sammohr.dev; do
        grep -qF -- "--resolve $name:443:127.0.0.1" "$log"
    done
    assert_output --partial '8 public names answered'
}

@test "a config that does not parse never replaces the running one" {
    all_names_answer
    export STUB_VALIDATE_RC=1

    run "$apply"
    assert_failure
    refute grep -q 'systemctl' "$log"
    refute grep -q '^curl ' "$log"
    assert_output --partial 'does not validate'
}

@test "the load is a restart, because the config leaves caddy no reload path" {
    all_names_answer

    run "$apply"
    assert_success
    refute grep -q 'systemctl reload' "$log"
}

@test "a name that answers nothing stops the run and names itself" {
    all_names_answer
    answer photos.sammohr.dev 502

    run "$apply"
    assert_failure
    assert_output --partial 'photos.sammohr.dev'
    # The other names are still asked: one run says everything that is broken.
    grep -qF -- '--resolve opds.sammohr.dev:443:127.0.0.1' "$log"
    grep -qF -- '--resolve recovery.sammohr.dev:443:127.0.0.1' "$log"
    assert_output --partial '1 of 8 public names'
}

# 401 is what any challenge answers, so the recovery name is proved by the
# reader's own realm: another Basic realm on the name is a different gate.
@test "the recovery name is proved by its realm, not its status" {
    all_names_answer
    answer recovery.sammohr.dev 401 'WWW-Authenticate: Basic realm="something else"'

    run "$apply"
    assert_failure
    assert_output --partial 'recovery.sammohr.dev'
}

# The two redirect names are proved by their exact Location as well as their
# status, so a target that drifted is a failure here rather than a reader's
# surprise.
@test "a redirect whose Location drifted fails the run" {
    all_names_answer
    answer resume.sammohr.dev 302 'Location: https://github.com/smores56/other/releases/latest/download/x.pdf'

    run "$apply"
    assert_failure
    assert_output --partial 'resume.sammohr.dev'
    assert_output --partial "got '302' to 'https://github.com/smores56/other/releases/latest/download/x.pdf'"
}

@test "the keyboards redirect is pinned to its exact Location" {
    all_names_answer
    answer keyboards.sammohr.dev 301 'Location: https://github.com/smores56/other'

    run "$apply"
    assert_failure
    assert_output --partial 'keyboards.sammohr.dev'
}

# The www redirect keeps the request path, so the Location is the apex plus the
# path the probe asked for; a target that drifted fails here.
@test "the www redirect is pinned to the apex path" {
    all_names_answer
    answer www.sammohr.dev 301 'Location: https://sammohr.dev/other'

    run "$apply"
    assert_failure
    assert_output --partial 'www.sammohr.dev'
}

@test "a box with no operator environment has nothing to apply" {
    rm -f "$env_file"

    run "$apply"
    assert_success
    refute grep -q 'caddy ' "$log"
    assert_output --partial 'nothing to apply'
}

# The program is the extension's, and the host's facts are how the shared updater
# is told to run it: a row without the fact is a merge that loads nothing.
@test "the extension ships the program and the host names it" {
    run grep -qF "hosts/edge/rootfs/usr/libexec/caddy-apply" "$payload"
    assert_success
    run grep -qxF 'SYSEXT_APPLY=1' lib/hosts.d/edge.env
    assert_success
    run grep -qxF 'SYSEXT_APPLY_HOOK=/usr/libexec/caddy-apply' lib/hosts.d/edge.env
    assert_success
    # The proof is a program the merge installs, so it has to be executable in
    # the tree: a payload row keeps the source's mode.
    run test -x "$apply"
    assert_success
}
