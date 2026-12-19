#!/usr/bin/env bats
# bats file_tags=lint
# tests/gate.sh asks Pants which targets a diff selects, runs them through
# Pants, holds each target's wrapper to the skip budget, and keeps a local
# ledger of what each target cost (with cache hits recorded distinctly).
load helpers

setup() {
    unset GATE_FULL GATE_PYTEST_PYTHON GATE_PYTEST_VENV SKIPS_TSV PANTS_DISTDIR
    unset FAKE_PANTS_FAIL FAKE_PANTS_MEMOIZED FAKE_PANTS_MISSING_ARTIFACT
    unset FAKE_PANTS_RESTORE_CACHED FAKE_PANTS_SKIPPED FAKE_PANTS_SECONDS
    unset FAKE_PANTS_LIST_FILE FAKE_PANTS_OMIT_GENERATED
    export GATE_CACHE="$BATS_TEST_TMPDIR/cache"
    export GATE_LOCK_DIR="$BATS_FILE_TMPDIR/locks"
    export GATE_SLOTS=2
    export GATE_LOCK_TIMEOUT=2
    export GATE_ADMIT_TIMEOUT=4
    mkdir -p "$GATE_CACHE"

    fixture=$BATS_TEST_TMPDIR/repo
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fixture/tests" "$fixture/infra/scripts/check" "$fixture/infra/tests" \
        "$fixture/hosts/server/tests" "$bin"
    cp "$repo_root/tests/gate.sh" "$fixture/tests/gate.sh"
    cp "$repo_root/infra/scripts/check/pants-ownership.py" \
        "$fixture/infra/scripts/check/pants-ownership.py"
    cat >"$fixture/infra/BUILD" <<'BUILD'
test_shell_command(
    name="bats-demo",
    command="tests/bats-target.sh infra/tests/demo.bats",
)
BUILD
    cat >"$fixture/hosts/server/tests/BUILD" <<'BUILD'
test_shell_command(
    name="state-snapshot",
    command="tests/bats-target.sh hosts/server/tests/state-snapshot.bats",
)
BUILD
    printf '@test "demo" { true; }\n' >"$fixture/infra/tests/demo.bats"
    printf '@test "snapshot" { true; }\n' >"$fixture/hosts/server/tests/state-snapshot.bats"
    printf 'helpers\n' >"$fixture/tests/helpers.bash"
    printf '# ignore\n' >"$fixture/.gitignore"
    cat >>"$fixture/.gitignore" <<'IGNORE'
/.pants.d/
IGNORE
    git -C "$fixture" init -q
    git -C "$fixture" config user.email test@example.invalid
    git -C "$fixture" config user.name test
    git -C "$fixture" add -A
    git -C "$fixture" commit -qm base

    export FAKE_PANTS_OWNERS=$BATS_TEST_TMPDIR/owners.tsv
    export FAKE_PANTS_DEPENDENTS_FILE=$BATS_TEST_TMPDIR/dependents.tsv
    export FAKE_PANTS_DEFAULT_LIST=$BATS_TEST_TMPDIR/default-list
    export FAKE_PANTS_LOG=$BATS_TEST_TMPDIR/pants.log
    export FAKE_PANTS_HERMETIC=hosts/server/tests:state-snapshot
    : >"$FAKE_PANTS_OWNERS"
    : >"$FAKE_PANTS_DEPENDENTS_FILE"
    : >"$FAKE_PANTS_LOG"
    printf '%s\n' infra:bats-demo hosts/server/tests:state-snapshot apps:fake-tests \
        >"$FAKE_PANTS_DEFAULT_LIST"

    own infra/tests/demo.bats infra:bats-demo
    own hosts/server/tests/state-snapshot.bats hosts/server/tests:state-snapshot
    own tests/helpers.bash '//tests:f_helpers'
    own .gitignore '//:meta-gitignore'
    printf 'infra/tests/demo.bats\tinfra:bats-demo\n' >>"$FAKE_PANTS_DEPENDENTS_FILE"
    printf 'hosts/server/tests/state-snapshot.bats\thosts/server/tests:state-snapshot\n' \
        >>"$FAKE_PANTS_DEPENDENTS_FILE"
    printf 'tests/helpers.bash\tinfra:bats-demo hosts/server/tests:state-snapshot apps:fake-tests\n' \
        >>"$FAKE_PANTS_DEPENDENTS_FILE"

    cat >"$bin/pants" <<'EOF'
#!/usr/bin/env bash
printf 'pants %s\n' "$*" >>"$FAKE_PANTS_LOG"
goal=''
args=()
for arg in "$@"; do
    if [[ -z $goal ]]; then
        case $arg in
            peek | list | dependents | test) goal=$arg ;;
        esac
        continue
    fi
    args+=("$arg")
done
case $goal in
peek)
    printf '['
    first=1
    emit() {
        [[ $first == 1 ]] || printf ','
        first=0
        printf '%s' "$1"
    }
    for path in "${args[@]}"; do
        case $path in -*) continue ;; esac
        case $path in
        apps:fake-tests)
            emit '{"address":"apps:fake-tests","target_type":"python_tests","sources":["apps/fake/tests/test_a.py","apps/fake/tests/test_b.py"]}'
            continue
            ;;
        apps/fake/tests/test_a.py)
            emit '{"address":"apps/fake/tests/test_a.py:../../fake-tests","target_type":"python_test","sources":["apps/fake/tests/test_a.py"]}'
            continue
            ;;
        apps/fake/tests/test_b.py)
            emit '{"address":"apps/fake/tests/test_b.py:../../fake-tests","target_type":"python_test","sources":["apps/fake/tests/test_b.py"]}'
            continue
            ;;
        esac
        case $path in
        infra:bats-demo)
            emit '{"address":"infra:bats-demo","target_type":"test_shell_command","command":"tests/bats-target.sh infra/tests/demo.bats","sources":["infra/tests/demo.bats"]}'
            continue
            ;;
        hosts/server/tests:state-snapshot)
            emit '{"address":"hosts/server/tests:state-snapshot","target_type":"test_shell_command","command":"tests/bats-target.sh hosts/server/tests/state-snapshot.bats","sources":["hosts/server/tests/state-snapshot.bats"]}'
            continue
            ;;
        esac
        while IFS=$'\t' read -r owned address; do
            [[ -n $owned && $owned == "$path" ]] || continue
            emit "{\"address\":\"$address\",\"sources\":[\"$owned\"]}"
        done <"$FAKE_PANTS_OWNERS"
    done
    printf ']\n'
    ;;
list)
    if [[ ${FAKE_PANTS_LIST_FAIL:-0} == 1 ]]; then
        printf 'fake pants list failed\n' >&2
        exit 1
    fi
    if [[ -n ${FAKE_PANTS_LIST_FILE:-} && -s $FAKE_PANTS_LIST_FILE ]]; then
        cat "$FAKE_PANTS_LIST_FILE"
    else
        cat "$FAKE_PANTS_DEFAULT_LIST"
    fi
    ;;
dependents)
    for path in "${args[@]}"; do
        case $path in -*) continue ;; esac
        awk -F'\t' -v p="$path" '$1 == p { print $2 }' "$FAKE_PANTS_DEPENDENTS_FILE" 2>/dev/null
    done | tr ' ' '\n' | sed '/^$/d' | sort -u
    ;;
test)
    rc=0
    sec=${FAKE_PANTS_SECONDS:-0.5}
    skipped=${FAKE_PANTS_SKIPPED:-0}
    emit_result() { # <result address> <selected target> <seconds>
        local fail=0 memo=0
        case ",${FAKE_PANTS_FAIL:-}," in
            *",$2,"* | *",$1,"*) fail=1 ;;
        esac
        case ",${FAKE_PANTS_MEMOIZED:-}," in
            *",$2,"* | *",$1,"*) memo=1 ;;
        esac
        if [[ $fail == 1 ]]; then
            printf '✕ %s failed in %ss.\n' "$1" "$3"
            rc=1
        elif [[ $memo == 1 ]]; then
            printf '✓ %s succeeded in %ss (memoized).\n' "$1" "$3"
        else
            printf '✓ %s succeeded in %ss.\n' "$1" "$3"
        fi
    }
    for target in "${args[@]}"; do
        case $target in -*) continue ;; esac
        if [[ $target == apps:fake-tests ]]; then
            py_sec=$(awk -v s="$sec" 'BEGIN { printf "%.3f", s / 2 }')
            for gen in \
                apps/fake/tests/test_a.py:../../fake-tests \
                apps/fake/tests/test_b.py:../../fake-tests; do
                [[ $gen == "${FAKE_PANTS_OMIT_GENERATED:-}" ]] && continue
                emit_result "$gen" "$target" "$py_sec"
            done
            continue
        fi
        suite=''
        case $target in
            infra:bats-demo) suite=infra/tests/demo.bats ;;
            hosts/server/tests:state-snapshot) suite=hosts/server/tests/state-snapshot.bats ;;
        esac
        fail=0
        case ",${FAKE_PANTS_FAIL:-}," in *",$target,"*) fail=1 ;; esac
        memo=0
        case ",${FAKE_PANTS_MEMOIZED:-}," in *",$target,"*) memo=1 ;; esac
        missing=0
        case ",${FAKE_PANTS_MISSING_ARTIFACT:-}," in *",$target,"*) missing=1 ;; esac
        herm=0
        case ",${FAKE_PANTS_HERMETIC:-}," in *",$target,"*) herm=1 ;; esac
        restore=0
        case ",${FAKE_PANTS_RESTORE_CACHED:-}," in *",$target,"*) restore=1 ;; esac
        if [[ -n $suite && $missing == 0 && ($memo == 0 || $restore == 1) ]]; then
            if [[ $memo == 1 ]]; then
                art_sec=99
                art_skip=9
                art_exit=0
            else
                art_sec=$sec
                art_skip=$skipped
                art_exit=$fail
            fi
            if [[ $herm == 1 ]]; then
                dir=${PANTS_DISTDIR:-.pants.d/gate-dist}/test/$target
                mkdir -p "$PWD/$dir"
                printf '{"version":1,"suite":"%s","seconds":%s,"skipped":%s,"exit":%s}\n' \
                    "$suite" "$art_sec" "$art_skip" "$art_exit" >"$PWD/$dir/gate-artifact.json"
            else
                dir=$PWD/.pants.d/gate-artifacts
                mkdir -p "$dir"
                id=$(printf '%s' "$suite" | cksum | cut -d' ' -f1)
                printf '{"version":1,"suite":"%s","seconds":%s,"skipped":%s,"exit":%s}\n' \
                    "$suite" "$art_sec" "$art_skip" "$art_exit" >"$dir/$id.json"
            fi
        fi
        emit_result "$target" "$target" "$sec"
    done
    exit "$rc"
    ;;
*)
    exit 0
    ;;
esac
EOF
    chmod 0755 "$bin/pants"
    export PATH="$bin:$PATH"
}

own() { # own <path> <address>
    printf '%s\t%s\n' "$1" "$2" >>"$FAKE_PANTS_OWNERS"
}

gate_run() {
    run sh "$fixture/tests/gate.sh" "$@"
}

planned() { # planned: the targets a plan printed, in order
    printf '%s\n' "$output" | awk 'seen { print } /^suites: / { seen = 1 }'
}

# --- plan and selection -------------------------------------------------------

@test "plan prints the affected plan and where it came from" {
    gate_run plan infra/tests/demo.bats
    assert_success
    assert_line "source: affected"
    assert_line "targets: 1"
    assert_line "suites: 1"
    assert_line "infra:bats-demo"
    grep -qF "dependents" "$FAKE_PANTS_LOG"
    grep -qF "infra/tests/demo.bats" "$FAKE_PANTS_LOG"
}

@test "plan --full names every machine test target" {
    gate_run plan --full
    assert_success
    assert_line "source: full"
    assert_line "targets: 3"
    assert_equal "$(planned | wc -l)" 3
    assert_output --partial "infra:bats-demo"
    assert_output --partial "apps:fake-tests"
    grep -qF "hosts:: apps:: infra:: tests:: docs::" "$FAKE_PANTS_LOG"
    run grep -qF -- "--changed-since" "$FAKE_PANTS_LOG"
    assert_failure
}

@test "plan --base selects targets through Pants changed-since" {
    printf 'changed\n' >>"$fixture/infra/tests/demo.bats"
    printf '%s\n' infra:bats-demo >"$BATS_TEST_TMPDIR/selected"
    export FAKE_PANTS_LIST_FILE="$BATS_TEST_TMPDIR/selected"
    gate_run plan --base HEAD
    assert_success
    assert_line "source: affected"
    assert_line "infra:bats-demo"
    sha=$(git -C "$fixture" rev-parse HEAD)
    grep -qF -- "--changed-since=$sha --changed-dependents=transitive list" "$FAKE_PANTS_LOG"
    grep -qF -- "--filter-target-type=python_test,test_shell_command" "$FAKE_PANTS_LOG"
    grep -qF -- "--filter-address-regex=^(hosts|apps|infra|tests|docs)(/|:)" "$FAKE_PANTS_LOG"
}

@test "an unowned existing path fails closed naming the path" {
    printf 'unowned\n' >"$fixture/infra/unowned.txt"
    gate_run plan infra/unowned.txt
    assert_failure 1
    assert_output --partial "unowned path: infra/unowned.txt"
}

@test "a deleted path falls back to the full plan with a recorded reason" {
    rm "$fixture/tests/helpers.bash"
    gate_run plan --base HEAD
    assert_success
    assert_line "source: fallback"
    assert_output --partial "reason: deleted path: tests/helpers.bash"
    assert_line "targets: 3"
}

@test "a missing positional path is reported as a fallback" {
    gate_run plan deleted/missing.txt
    assert_success
    assert_line "source: fallback"
    assert_output --partial "reason: deleted path: deleted/missing.txt"
    assert_line "targets: 3"
}

@test "a Pants-invisible path falls back instead of running zero tests" {
    mkdir -p "$fixture/hosts/laptop/rootfs/etc/umbriel"
    ln -s /nonexistent/umbriel/config.toml \
        "$fixture/hosts/laptop/rootfs/etc/umbriel/config.toml"
    git -C "$fixture" add -A
    gate_run plan --base HEAD
    assert_success
    assert_line "source: fallback"
    assert_output --partial "pants-invisible path: hosts/laptop/rootfs/etc/umbriel/config.toml"
    assert_line "targets: 3"
}

@test "a metadata-only path is owned but selects no tests" {
    printf '# touched\n' >>"$fixture/.gitignore"
    gate_run plan .gitignore
    assert_success
    assert_line "source: affected"
    assert_line "targets: 0"
    assert_line "suites: 0"
}

@test "metadata paired with a harness path stays an affected plan" {
    printf '# touched\n' >>"$fixture/.gitignore"
    gate_run plan .gitignore tests/helpers.bash
    assert_success
    assert_line "source: affected"
    assert_line "targets: 3"
    refute_line "source: fallback"
}

@test "machine scope ignores a user-only positional path" {
    mkdir -p "$fixture/user"
    printf 'user\n' >"$fixture/user/thing.txt"
    gate_run plan user/thing.txt
    assert_success
    assert_line "source: affected"
    assert_line "targets: 0"
}

@test "plan --suite maps a suite path and accepts a target address" {
    gate_run plan --suite infra/tests/demo.bats
    assert_success
    assert_line "source: explicit"
    assert_line "targets: 1"
    assert_line "infra:bats-demo"
    grep -qF "peek" "$FAKE_PANTS_LOG"

    : >"$FAKE_PANTS_LOG"
    gate_run plan --suite apps:fake-tests
    assert_success
    assert_line "apps:fake-tests"
    run grep -qF "peek" "$FAKE_PANTS_LOG"
    assert_failure
}

@test "plan works from a subdirectory of the checkout" {
    run bash -c "cd '$fixture/tests' && sh '$fixture/tests/gate.sh' plan infra/tests/demo.bats"
    assert_success
    assert_line "source: affected"
    assert_line "infra:bats-demo"
}

# --- run, artifacts, ledger and status ---------------------------------------

@test "run executes the selected target and records cold timing and skips" {
    run env FAKE_PANTS_SECONDS=1.25 FAKE_PANTS_SKIPPED=2 \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    assert_output --partial "gate: explicit plan, 1 targets"
    assert_output --partial "exit 0"
    jq -e '.suites["infra:bats-demo"].seconds == 1.25' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].skipped == 2' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].cached == false' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].failed == false' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].kind == "shell"' "$GATE_CACHE/timings.json"
    jq -e '.last.exit == 0 and .last.skipped == 2 and .last.cached == 0' \
        "$GATE_CACHE/timings.json"
}

@test "run records a Python target's cold timing from the Pants result" {
    run env FAKE_PANTS_SECONDS=0.4 \
        sh "$fixture/tests/gate.sh" run --suite apps:fake-tests
    assert_success
    jq -e '.suites["apps:fake-tests"].seconds == 0.4' "$GATE_CACHE/timings.json"
    jq -e '.suites["apps:fake-tests"].kind == "python"' "$GATE_CACHE/timings.json"
    jq -e '.suites["apps:fake-tests"].cached == false' "$GATE_CACHE/timings.json"
    jq -e '.suites["apps:fake-tests"].failed == false' "$GATE_CACHE/timings.json"
}

@test "a cached Python target keeps prior timing and skip accounting" {
    printf '{"version":1,"suites":{"apps:fake-tests":{"seconds":6.5,"failed":false,"skipped":1,"kind":"python"}}}\n' \
        >"$GATE_CACHE/timings.json"
    run env FAKE_PANTS_MEMOIZED=apps:fake-tests \
        sh "$fixture/tests/gate.sh" run --suite apps:fake-tests
    assert_success
    jq -e '.suites["apps:fake-tests"].cached == true' "$GATE_CACHE/timings.json"
    jq -e '.suites["apps:fake-tests"].seconds == 6.5' "$GATE_CACHE/timings.json"
    jq -e '.suites["apps:fake-tests"].skipped == 1' "$GATE_CACHE/timings.json"
    jq -e '.last.cached == 1 and .last.skipped == 1' "$GATE_CACHE/timings.json"
}

@test "a Python target missing one generated Pants result fails the gate" {
    run env FAKE_PANTS_OMIT_GENERATED=apps/fake/tests/test_b.py:../../fake-tests \
        sh "$fixture/tests/gate.sh" run --suite apps:fake-tests
    assert_failure
    jq -e '.suites["apps:fake-tests"].failed == true' "$GATE_CACHE/timings.json"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "run reads a hermetic target artifact from the Pants dist directory" {
    run env FAKE_PANTS_SECONDS=2.5 FAKE_PANTS_SKIPPED=1 \
        sh "$fixture/tests/gate.sh" run --suite hosts/server/tests:state-snapshot
    assert_success
    jq -e '.suites["hosts/server/tests:state-snapshot"].seconds == 2.5' \
        "$GATE_CACHE/timings.json"
    jq -e '.suites["hosts/server/tests:state-snapshot"].skipped == 1' \
        "$GATE_CACHE/timings.json"
}

@test "cached hits keep prior timing and skip accounting and are marked cached" {
    run env FAKE_PANTS_SECONDS=1.5 FAKE_PANTS_SKIPPED=3 \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    run env FAKE_PANTS_MEMOIZED=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    jq -e '.suites["infra:bats-demo"].cached == true' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].seconds == 1.5' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].skipped == 3' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].failed == false' "$GATE_CACHE/timings.json"
    jq -e '.last.cached == 1 and .last.skipped == 3 and .last.exit == 0' \
        "$GATE_CACHE/timings.json"
    assert_output --partial "(memoized)"
}

@test "a restored cached artifact does not replace the ledger accounting" {
    printf '{"version":1,"suites":{"hosts/server/tests:state-snapshot":{"seconds":7.5,"failed":false,"skipped":2,"kind":"shell"}}}\n' \
        >"$GATE_CACHE/timings.json"
    run env FAKE_PANTS_MEMOIZED=hosts/server/tests:state-snapshot \
        FAKE_PANTS_RESTORE_CACHED=hosts/server/tests:state-snapshot \
        sh "$fixture/tests/gate.sh" run --suite hosts/server/tests:state-snapshot
    assert_success
    jq -e '.suites["hosts/server/tests:state-snapshot"].cached == true' \
        "$GATE_CACHE/timings.json"
    jq -e '.suites["hosts/server/tests:state-snapshot"].seconds == 7.5' \
        "$GATE_CACHE/timings.json"
    jq -e '.suites["hosts/server/tests:state-snapshot"].skipped == 2' \
        "$GATE_CACHE/timings.json"
    jq -e '.last.cached == 1 and .last.skipped == 2' "$GATE_CACHE/timings.json"
}

@test "a cached hit without prior timing is recorded as a cached 0s result" {
    run env FAKE_PANTS_MEMOIZED=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    jq -e '.suites["infra:bats-demo"].cached == true and
        .suites["infra:bats-demo"].seconds == 0' "$GATE_CACHE/timings.json"
}

@test "a missing timing artifact on a cold successful target fails the gate" {
    run env FAKE_PANTS_MISSING_ARTIFACT=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_failure
    assert_output --partial "missing timing artifact for infra:bats-demo"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].failed == true' "$GATE_CACHE/timings.json"
}

@test "a failing target is recorded with its prior cost and skipped count" {
    printf '{"version":1,"suites":{"infra:bats-demo":{"seconds":42,"failed":false,"skipped":0,"kind":"shell"}}}\n' \
        >"$GATE_CACHE/timings.json"
    run env FAKE_PANTS_FAIL=infra:bats-demo FAKE_PANTS_SKIPPED=1 \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_failure
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].seconds == 42' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].failed' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].skipped == 1' "$GATE_CACHE/timings.json"
    jq -e '.last.skipped == 1' "$GATE_CACHE/timings.json"
}

@test "a target that has never passed is still recorded when it fails" {
    run env FAKE_PANTS_FAIL=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_failure
    jq -e --arg t infra:bats-demo \
        '(.suites[$t].seconds | type) == "number" and .suites[$t].failed and
         .last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "a failing target does not stop the others in the same run" {
    run env FAKE_PANTS_FAIL=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo \
        --suite hosts/server/tests:state-snapshot
    assert_failure
    jq -e '.suites["infra:bats-demo"].failed == true' "$GATE_CACHE/timings.json"
    jq -e '.suites["hosts/server/tests:state-snapshot"].failed == false' \
        "$GATE_CACHE/timings.json"
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
}

@test "targets in different directories are recorded under their own keys" {
    run sh "$fixture/tests/gate.sh" run --suite infra:bats-demo \
        --suite hosts/server/tests:state-snapshot
    assert_success
    jq -e '.suites | has("infra:bats-demo") and
        has("hosts/server/tests:state-snapshot")' "$GATE_CACHE/timings.json"
}

@test "a one-job pool runs instead of failing" {
    run env BATS_JOBS=1 sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    assert_output --partial "exit 0"
    grep -qF -- "--process-execution-local-parallelism=1" "$FAKE_PANTS_LOG"
}

@test "each run writes to its own directory" {
    run sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    run sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    assert_equal "$(find "$GATE_CACHE/runs" -mindepth 1 -maxdepth 1 -type d | wc -l)" 2
}

@test "a stale ledger target is dropped while live entries stay" {
    printf '{"version":1,"suites":{"infra:bats-gone":{"seconds":9,"kind":"shell"},"infra:bats-demo":{"seconds":1,"kind":"shell"},"hosts/server/tests:state-snapshot":{"seconds":4,"kind":"shell"},"tests/core/gone.bats":{"seconds":2},"tests/helpers.bash":{"seconds":3}}}\n' \
        >"$GATE_CACHE/timings.json"
    run sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    jq -e '.suites | has("infra:bats-gone") | not' "$GATE_CACHE/timings.json"
    jq -e '.suites | has("tests/core/gone.bats") | not' "$GATE_CACHE/timings.json"
    jq -e '.suites | has("infra:bats-demo")' "$GATE_CACHE/timings.json"
    jq -e '.suites | has("hosts/server/tests:state-snapshot")' \
        "$GATE_CACHE/timings.json"
    jq -e '.suites | has("tests/helpers.bash")' "$GATE_CACHE/timings.json"
}

@test "a wrapper skip-budget failure fails the run and folds its skipped count" {
    run env FAKE_PANTS_FAIL=infra:bats-demo FAKE_PANTS_SKIPPED=1 \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_failure
    jq -e '.last.exit != 0' "$GATE_CACHE/timings.json"
    jq -e '.last.skipped == 1' "$GATE_CACHE/timings.json"
    jq -e '.suites["infra:bats-demo"].skipped == 1 and
        .suites["infra:bats-demo"].failed' "$GATE_CACHE/timings.json"
}

@test "a fallback run records its reason and runs every target" {
    rm "$fixture/tests/helpers.bash"
    run sh "$fixture/tests/gate.sh" run --base HEAD
    assert_success
    assert_output --partial "FALLBACK plan -- deleted path: tests/helpers.bash"
    jq -e '.last.source == "fallback"' "$GATE_CACHE/timings.json"
    jq -e '.last.fallback_reason == "deleted path: tests/helpers.bash"' \
        "$GATE_CACHE/timings.json"
    jq -e '.suites | has("infra:bats-demo") and has("apps:fake-tests")' \
        "$GATE_CACHE/timings.json"
    run sh "$fixture/tests/gate.sh" status
    assert_success
    assert_output --partial "fallback reason: deleted path: tests/helpers.bash"
}

@test "two plans at once never hand each other their target list" {
    # The cache is shared by every worktree, so anything a plan writes under a
    # fixed name in it can be swapped for another gate's plan.
    for _ in 1 2 3 4 5; do
        sh "$fixture/tests/gate.sh" plan --full >"$BATS_TEST_TMPDIR/full.out" &
        one=$!
        sh "$fixture/tests/gate.sh" plan --suite infra:bats-demo \
            >"$BATS_TEST_TMPDIR/one.out" &
        two=$!
        wait "$one" "$two"
        grep -qx "infra:bats-demo" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "targets: 1" "$BATS_TEST_TMPDIR/one.out" || return 1
        grep -qx "source: full" "$BATS_TEST_TMPDIR/full.out" || return 1
    done
}

@test "status reports the last run, cached hits and the slowest suites" {
    gate_run status
    assert_success
    assert_output --partial "no run recorded yet"

    run sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    run env FAKE_PANTS_MEMOIZED=infra:bats-demo \
        sh "$fixture/tests/gate.sh" run --suite infra:bats-demo
    assert_success
    run sh "$fixture/tests/gate.sh" status
    assert_success
    assert_output --partial "last run"
    assert_output --partial "explicit plan"
    assert_output --partial "cached 1"
    assert_output --partial "slowest suites recorded"
    assert_output --partial "infra:bats-demo"
    assert_output --partial "(last run cached)"
    assert_output --partial "same tree as the last green run"
    assert_equal "$(find "$GATE_CACHE/runs" -mindepth 1 -maxdepth 1 -type d | wc -l)" 2
}

@test "the shared helper resolves the checkout from a sandbox root" {
    # A hermetic Pants target sets CHROOT={chroot}; the helper must take that
    # root and its declared vendored libraries instead of $HOME.
    sandbox=$BATS_TEST_TMPDIR/sandbox
    mkdir -p "$sandbox"
    run env -u BATS_LIB_DEST CHROOT="$sandbox" BATS_TEST_DIRNAME="$sandbox/tests" bash -c '
        bats_load_library() { :; }
        source "$1"
        printf "%s\n%s\n" "$repo_root" "$BATS_LIB_PATH"
    ' _ "$repo_root/tests/helpers.bash"
    assert_success
    assert_line "$sandbox"
    assert_line "$sandbox/tests/vendor/bats"
}

# --- the hook -----------------------------------------------------------------
# git gives a pre-push hook the refs it is about to update on stdin. Which ref
# decides the plan: a push to main runs everything, a feature branch runs what
# its diff selects, and a delete runs nothing.

hook=$repo_root/.githooks/pre-push

hook_repo() {  # hook_repo: a checkout whose only gate is the hook and a stub runner
    hrepo=$BATS_TEST_TMPDIR/hookrepo
    calls=$BATS_TEST_TMPDIR/hook.calls
    mkdir -p "$hrepo/.githooks" "$hrepo/tests"
    cp "$hook" "$hrepo/.githooks/pre-push"
    cat >"$hrepo/tests/gate.sh" <<SH
#!/bin/sh
printf '%s\\n' "\$*" >>"$calls"
exit "\${STUB_EXIT:-0}"
SH
    chmod +x "$hrepo/tests/gate.sh"
    : >"$calls"
}

hook_push() {  # hook_push <stdin line>: run the hook as git would
    printf '%s\n' "$1" | sh "$hrepo/.githooks/pre-push"
}

zero=0000000000000000000000000000000000000000

@test "a feature branch push runs the affected plan" {
    hook_repo
    run hook_push "refs/heads/topic aaaa refs/heads/topic bbbb"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main"
}

@test "a push that updates main runs everything" {
    hook_repo
    run hook_push "refs/heads/main aaaa refs/heads/main bbbb"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "a push to main among several refs still runs everything" {
    hook_repo
    printf '%s\n' "refs/heads/topic aaaa refs/heads/topic bbbb" | sh "$hrepo/.githooks/pre-push"
    : >"$calls"
    printf '%s\n' \
        "refs/heads/topic aaaa refs/heads/topic bbbb" \
        "refs/heads/main cccc refs/heads/main dddd" | sh "$hrepo/.githooks/pre-push"
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "GATE_FULL=1 forces the full plan on a feature branch" {
    hook_repo
    run env GATE_FULL=1 sh -c "printf '%s\\n' 'refs/heads/topic aaaa refs/heads/topic bbbb' | sh '$hrepo/.githooks/pre-push'"
    assert_success
    assert_equal "$(cat "$calls")" "run --base origin/main --full"
}

@test "a push that only deletes a ref runs nothing" {
    hook_repo
    run hook_push "refs/heads/main $zero refs/heads/gone bbbb"
    assert_success
    assert_equal "$(cat "$calls")" ""
}

@test "the hook hands the runner's verdict to git" {
    hook_repo
    run env STUB_EXIT=3 sh -c "printf '%s\\n' 'refs/heads/topic aaaa refs/heads/topic bbbb' | sh '$hrepo/.githooks/pre-push'"
    assert_failure 3
}
