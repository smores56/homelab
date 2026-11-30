#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the deploy CLI and the runbook that drives it (SDLC #703).
#
# The privileged half -- restoring from a real repository, reading the host's own
# state -- needs smortress and root. This checks the half that does not: the verbs
# the CLI dispatches and documents, the secret manifest behind them, and the runbook
# steps the state tree depends on.
#
# The harnesses the shell suite chained inline -- restic-plane, the progress
# command, agent-recovery, the Quadlet suites and the agent shell dispatcher --
# are separate suites the runner runs on their own; operator-access was the one
# this task converted. This file keeps only the static assertions.
#
#   bats tests/core/check.bats
load ../helpers

cli=scripts/deploy-cli.sh
runbook=hosts/server/runbook.md

# ------------------------------------------------------------- the operator CLI

# The verbs the dispatch implements: the labels of the top-level `case ... in`
# block, which is the command switch. The previous derivation matched any indented
# `word)` line, so a function-local `case` arm or a reformatted block changed the
# answer silently -- and reading only the usage text would accept a CLI whose
# usage lists a verb the dispatch no longer has.
cli_dispatch_verbs() { # <file>
    awk '
    /^case .* in$/ { inside = 1; next }
    inside && /^esac/ { inside = 0; next }
    inside {
      line = $0
      sub(/^[[:space:]]+/, "", line)
      if (line ~ /^[a-z][a-z0-9-]*\)$/) { sub(/\)$/, "", line); print line }
    }
  ' "$1" | sort -u
}

# The verbs the usage block promises: a line whose first word is the program,
# optionally after `usage: `. Prose does not start with the program name, so a
# sentence like "the smortress-deploy path" is not a verb.
cli_usage_verbs() { # <file>
    sed -nE 's/^[[:space:]]*(usage:[[:space:]]+)?smortress-deploy[[:space:]]+([a-z][a-z0-9-]*).*/\2/p' "$1" |
        sort -u
}

# The usage block must name every verb the dispatch implements, or the CLI has a
# command nobody can find. Fewer documented verbs than dispatched ones is the
# failure this names instead of quietly checking nothing.
cli_usage_complete() { # <file>
    local -a dispatched=() usage=()
    local verb
    mapfile -t dispatched < <(cli_dispatch_verbs "$1")
    mapfile -t usage < <(cli_usage_verbs "$1")
    ((${#dispatched[@]})) || return 1
    for verb in "${dispatched[@]}"; do
        printf '%s\n' "${usage[@]}" | grep -qx -- "$verb" || return 1
    done
}

# A verb a document runs, as opposed to one it mentions: the program is spelled
# as the installed path, at the start of the line (after a prompt, a code fence
# or `sudo`). This is what stops "the smortress-deploy path" being read as a verb
# named `path` and failing the check that every documented verb exists.
cli_documented_verbs() { # <files...>
    grep -rhoE '^[[:space:]]*(```[a-z]*[[:space:]]*)?(\$[[:space:]]+)?(sudo[[:space:]]+)?/usr/libexec/smortress-deploy[[:space:]]+[a-z][a-z0-9-]*' "$@" |
        awk '{ print $NF }' | sort -u
}

runbook_starts_verb() { # <verb>
    grep -qE "smortress-deploy $1([[:space:]]|\`|\\||$)" "$runbook"
}

@test "the operator CLI implements the verbs the design names and documents them all" {
    mapfile -t cli_verbs < <(cli_dispatch_verbs "$cli")
    cli_usage_complete "$cli"
    printf '%s\n' "${cli_verbs[@]}" | grep -qx bootstrap
}

for cli_verb in $(cli_dispatch_verbs "$cli"); do
    register "the runbook starts smortress-deploy $cli_verb" runbook_starts_verb "$cli_verb"
done

# The other direction, over every document an operator reads.
@test "every documented smortress-deploy verb exists" {
    mapfile -t cli_verbs < <(cli_dispatch_verbs "$cli")
    undocumented=''
    while IFS= read -r verb; do
        [[ -n $verb ]] || continue
        printf '%s\n' "${cli_verbs[@]}" | grep -qx -- "$verb" || undocumented+="$verb "
    done < <(cli_documented_verbs docs README.md)
    if [[ -n $undocumented ]]; then
        printf 'the docs run %sbut the CLI does not implement it\n' "$undocumented" >&2
        return 1
    fi
}

# ------------------------------------------------------------ the status verb
# `status` is what an operator reads on a wedged host: it takes no lock (a reader
# must not queue behind the wedge it is inspecting) and a host mid-bootstrap with
# no bootc answers nulls rather than failing.
status_fixture() { # <dir>: a throwaway state tree, lock path and bootc stub
    fixture=$1
    mkdir -p "$fixture/bin" "$fixture/state"
    cat >"$fixture/bin/bootc" <<'EOF'
#!/usr/bin/env bash
[[ $* == 'status --json' ]] || exit 2
printf '%s\n' '{"status":{"booted":{"version":"v1","image":{"image":{"image":"ghcr.io/example/server@sha256:1111"}}},"staged":{"version":"v2","image":{"image":{"image":"ghcr.io/example/server@sha256:2222"}}}}}'
EOF
    chmod 0755 "$fixture/bin/bootc"
}

@test "status reports the booted and staged deployments and the apply record" {
    status_fixture "$BATS_TEST_TMPDIR/status"
    jq -nc '{schema:1,phase:"installing",commit:"0123456789abcdef0123456789abcdef01234567"}' \
        >"$BATS_TEST_TMPDIR/status/state/apply.json"
    run env DEPLOY_STATE_DIR="$BATS_TEST_TMPDIR/status/state" \
        DEPLOY_LOCK_FILE="$BATS_TEST_TMPDIR/status/deploy.lock" \
        BOOTC_BIN="$BATS_TEST_TMPDIR/status/bin/bootc" bash "$cli" status
    assert_success
    assert_equal "$(jq -r '.booted.version' <<<"$output")" v1
    assert_equal "$(jq -r '.staged.version' <<<"$output")" v2
    assert_equal "$(jq -r '.apps.phase' <<<"$output")" installing
}

@test "status takes no deploy lock" {
    status_fixture "$BATS_TEST_TMPDIR/status"
    run env DEPLOY_STATE_DIR="$BATS_TEST_TMPDIR/status/state" \
        DEPLOY_LOCK_FILE="$BATS_TEST_TMPDIR/status/deploy.lock" \
        BOOTC_BIN="$BATS_TEST_TMPDIR/status/bin/bootc" bash "$cli" status
    assert_success
    assert [ ! -e "$BATS_TEST_TMPDIR/status/deploy.lock" ]
}

@test "status on a host with no bootc reports nulls" {
    status_fixture "$BATS_TEST_TMPDIR/status"
    run env DEPLOY_STATE_DIR="$BATS_TEST_TMPDIR/status/state" \
        DEPLOY_LOCK_FILE="$BATS_TEST_TMPDIR/status/deploy.lock" \
        BOOTC_BIN="$BATS_TEST_TMPDIR/status/no-such-bootc" bash "$cli" status
    assert_success
    assert_equal "$(jq -r '.booted' <<<"$output")" null
    assert_equal "$(jq -r '.staged' <<<"$output")" null
    assert_equal "$(jq -r '.apps' <<<"$output")" null
}

# ----------------------------------------------------------- the runbook steps

runbook_names() { # <step>
    grep -qF -- "$1" "$runbook"
}

# Every human step this feature needs, by the name the code or the console uses.
# The notify Environment and its `tag:deploy` client went with the receiver, and
# the boot counter is re-armed at rest by smortress-boot-counter-arm.service in
# greenboot 0.16, so this is what the runbook still has to name.
for step in deploy-notify bootupctl /boot/grub2/custom.cfg journal.jsonl \
    greenboot-set-rollback-trigger deploy-ping-url.yaml; do
    register "the runbook names $step" runbook_names "$step"
done

# The secrets the deploy programs read are the secrets the runbook seeds: the
# names come from the readers, not from a list here, so a second file cannot ship
# without a step that fills it.
@test "every secret the deploy path reads has a manifest line and a runbook step" {
    seeded=0
    while IFS= read -r secret; do
        grep -qE "^${secret//./\\.}[[:space:]]" hosts/server/rootfs/usr/share/smortress/secrets.manifest || {
            printf '%s is read by the deploy path but is not in the decrypt manifest\n' "$secret" >&2
            seeded=1
        }
        grep -qF -- "$secret" "$runbook" || {
            printf '%s is read by the deploy path but the runbook never seeds it\n' "$secret" >&2
            seeded=1
        }
    done < <(grep -rhoE '(deploy-ping-url)\.yaml' \
        scripts hosts/server/rootfs/usr/libexec | sort -u)
    # The webhook pair's operator step went with the receiver it authenticated;
    # what is left to seed is the dead-man URL the poll reads.
    grep -qF -- deploy-ping-url.yaml "$runbook" || {
        printf 'deploy-ping-url.yaml is read by the deploy path but the runbook never seeds it\n' >&2
        seeded=1
    }
    [[ $seeded -eq 0 ]]
}

# The state paths the runbook tells an operator to read are the library's own
# defaults, not a path someone remembered once.
@test "the runbook reads the state tree the deploy library writes" {
    state_dir=$(sed -nE 's/^deploy_state_dir=\$\{DEPLOY_STATE_DIR:-([^}]+)\}$/\1/p' scripts/deploy-state.sh)
    [[ -n $state_dir ]]
    grep -qF -- "$state_dir" "$runbook"
    grep -qF 'journal.jsonl' "$runbook"
}

# The daily update timer is the only deploy trigger (#1010), and a host's /etc can
# outlive the image with a disabled override on it (the drift #1014 exists to
# clear): the build is where enablement has to be stated, so a fresh image boots
# with a trigger whatever the last window left in /etc. The vendor bootc timer is
# masked beside it.
deploy_triggers_enabled_at_build() {
    grep -qE "^[[:space:]]+smortress-platform-update\\.timer \\\\$" hosts/server/Containerfile
}
register "the image enables the daily platform update timer" deploy_triggers_enabled_at_build

# Enablement in the enable list is not the same as enablement on the box: the build
# reads the symlink systemctl wrote, which is what a boot follows.
deploy_triggers_verified_at_build() {
    grep -qF 'test -e /etc/systemd/system/timers.target.wants/smortress-platform-update.timer' \
        hosts/server/Containerfile
}
register "the build fails when the platform update timer is not enabled" deploy_triggers_verified_at_build
