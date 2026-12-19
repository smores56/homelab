#!/usr/bin/env bats
# bats file_tags=lint
# tests/tags.tsv decides which suites a change selects; these hold it to the
# tree, so a new suite without a row, a stale pattern, or a row naming nothing
# fails here instead of going unnoticed.
load helpers

tags_file=$repo_root/tests/tags.tsv
tags_sh=$repo_root/tests/tags.sh
tab=$(printf '\t')

setup_file() {
    # Four checks read the same path -> rows mapping, and one pass costs 0.8 s.
    claim_map "$tags_file" >"$BATS_FILE_TMPDIR/claims.tsv"
}


# The shrink acknowledgement is a tracked table, not an environment variable:
# `tag<TAB>pattern[<TAB>reason]`, comments and blanks ignored. `shrink_check`
# writes the base-vs-worktree drops, the drops no ack covers, and the acks that
# match no current drop. A stale ack is a failure, so entries cannot accumulate.
shrink_acks() { # <file> <out>
    awk -F'\t' '$0 !~ /^[[:space:]]*#/ && NF >= 2 && $1 != "" && $2 != "" {
        print $1 FS $2
    }' "$1" >"$2"
}

shrink_check() { # <old.tsv> <current.tsv> <ack-file> <outdir> [prior-ack-file]
    local old=$1 current=$2 ack=$3 out=$4 prior=${5-}
    mkdir -p "$out"
    awk -F'\t' '
        function has(list, p,   n, i, a) {
            n = split(list, a, " ")
            for (i = 1; i <= n; i++) if (a[i] == p) return 1
            return 0
        }
        FILENAME == ARGV[1] { if ($0 == "" || $0 ~ /^#/) next; old[$1] = $2; next }
        { if ($0 == "" || $0 ~ /^#/) next; new[$1] = $2 }
        END {
            for (tag in old) {
                if (tag == "all" || tag == "none") continue
                n = split(old[tag], pats, " ")
                for (i = 1; i <= n; i++)
                    if (!(tag in new) || !has(new[tag], pats[i])) print tag "\t" pats[i]
            }
        }
    ' "$old" "$current" >"$out/drops.tsv"
    shrink_acks "$ack" "$out/ack.tsv"
    if [[ -n $prior && -r $prior ]]; then
        shrink_acks "$prior" "$out/prior.tsv"
    else
        : >"$out/prior.tsv"
    fi
    awk -F'\t' 'FILENAME == ARGV[1] { ok[$1 FS $2] = 1; next } !(($1 FS $2) in ok)' \
        "$out/ack.tsv" "$out/drops.tsv" >"$out/unacked.tsv"
    # Only an ack added by this worktree must name a current drop. An ack
    # inherited from the base is durable: its drop already merged, so it cannot
    # be judged against a delta that no longer contains it.
    awk -F'\t' '
        FILENAME == ARGV[1] { prior[$1 FS $2] = 1; next }
        FILENAME == ARGV[2] { drop[$1 FS $2] = 1; next }
        !(($1 FS $2) in prior) && !(($1 FS $2) in drop)
    ' "$out/prior.tsv" "$out/drops.tsv" "$out/ack.tsv" >"$out/stale.tsv"
}

suites() {  # every machine suite path, one per line
    git -C "$repo_root" ls-files --cached --others --exclude-standard |
        awk '/\.bats$/ && $0 !~ /^user\//' | sort
}

@test "every suite has a row in tags.tsv" {
    missing=$(awk -F'\t' '$1 ~ /\.bats$/ && $2 == "-" { printf " %s", $1 }' \
        "$BATS_FILE_TMPDIR/claims.tsv")
    assert_equal "$missing" ""
}

@test "no tag has two rows" {
    # Two rows for one tag select the same suite twice and hide which claim is
    # stale; a merge that resolves by keeping both is the way it happens.
    dups=$(cut -f1 "$tags_file" | grep -v '^#' | sort | uniq -d | tr '\n' ' ')
    assert_equal "$dups" ""
}

@test "no row names a pattern twice" {
    # A repeated token reads as two claims but is one, and it hides the edit
    # that meant to add a path or thought it had. The duplicate is always a
    # merge that kept both sides of the row.
    dups=$(awk -F'\t' '$0 !~ /^#/ {
        n = split($2, a, " ")
        delete seen
        for (i = 1; i <= n; i++) {
            if (a[i] in seen) printf " %s:%s", $1, a[i]
            seen[a[i]] = 1
        }
    }' "$tags_file")
    assert_equal "$dups" ""
}

@test "every suite's own row claims it" {
    # The first pattern of a row is the suite itself. A tag is a logical name,
    # so a moved suite changes that token, not the suite's identity.
    bad=$(awk -F'\t' '
        FNR == NR {
            n = split($2, pattern, " ")
            for (i = 1; i <= n; i++)
                if (pattern[i] ~ /\.bats$/) own[pattern[i]] = 1
            next
        }
        !($0 in own) { printf " %s", $0 }
    ' "$tags_file" <(suites))
    assert_equal "$bad" ""
}

@test "every tags.tsv row names a suite that exists" {
    bad=''
    while IFS= read -r suite; do
        [ -f "$suite" ] || bad="$bad $suite"
    done < <(awk -F'\t' '
        $1 == "" || $1 ~ /^#/ || $1 == "all" || $1 == "none" || $1 == "user" { next }
        {
            n = split($2, pattern, " ")
            for (i = 1; i <= n; i++) if (pattern[i] ~ /\.bats$/) { print pattern[i]; next }
            print "missing-row:" $1
        }
    ' "$tags_file")
    assert_equal "$bad" ""
}

@test "every tags.tsv pattern names a path in the tree" {
    # One pass over the tree: a `git ls-files` per pattern was 2,000 spawns and
    # a fifth of this suite's wall time.
    stale=$(git -C "$repo_root" ls-files --cached --others --exclude-standard |
        awk -F'\t' '
            function glob(p,   re, i, c) {
                re = "^"
                for (i = 1; i <= length(p); i++) {
                    c = substr(p, i, 1)
                    if (c == "*") re = re ".*"
                    else if (c == "?") re = re "."
                    else if (index("\\^$.[](){}|+", c)) re = re "\\" c
                    else re = re c
                }
                return re "$"
            }
            FNR == NR {
                if ($0 == "" || $0 ~ /^#/) next
                n = split($2, pats, " ")
                for (i = 1; i <= n; i++) { k++; pattern[k] = pats[i]; regex_of[k] = glob(pats[i]) }
                next
            }
            { for (i = 1; i <= k; i++) if ($0 ~ regex_of[i]) seen[i] = 1 }
            END { for (i = 1; i <= k; i++) if (!seen[i]) printf " %s", pattern[i] }
        ' "$tags_file" -)
    assert_equal "$stale" ""
}

@test "no pattern uses syntax the matchers do not share" {
    # `*` and `?` mean the same thing in shell `case`, in the awk this suite
    # matches with, and in the replay's fnmatch. A bracket class or a backslash
    # does not: `case` and fnmatch read `[a-z]` as a class, awk would read it as
    # literal characters and silently match nothing. Keep the table inside the
    # shared subset rather than teaching three readers the same dialect.
    bad=$(awk -F'\t' '$0 !~ /^#/ && $2 ~ /[][\\]/ { printf " %s", $1 }' "$tags_file")
    assert_equal "$bad" ""
}

@test "all holds the files that decide what runs" {
    # The selector, the helper every suite loads, the Pants graph generators
    # and their configuration, the target wrapper and skip budget, the vendored
    # assertion libraries, the Python requirements/locks, and the hook change
    # which suites run, so a change to them has to run everything once. Exact
    # list: `tags.tsv` and `tags.bats` assert the table instead, and the ratchet
    # below covers them, so dropping a harness file is a deliberate edit here.
    all=$(awk -F'\t' '$1 == "all" { print $2 }' "$tags_file")
    assert_equal "$all" "tests/tags.sh tests/helpers.bash .githooks/* pants.toml infra/scripts/pants-build.py infra/scripts/pants-bats-targets.py infra/scripts/check/pants-ownership.py tests/bats-target.sh tests/skips.sh tests/skips.tsv tests/vendor/* 3rdparty/python/BUILD 3rdparty/python/default.lock pyproject.toml uv.lock .python-version infra/lib/python/recovery/requirements.lock"
}

@test "the Pants graph is generated from the table" {
    # Pants cannot discover that a Bats suite reads a config file, so the graph
    # is generated from the same rows tags.sh reads. This holds the generator
    # to the three properties selection depends on: a suite depends on every
    # file its row names, the all row reaches every target, and a path no row
    # claims depends on every target (Pants' half of tags.sh's fail-open).
    fixture=$BATS_TEST_TMPDIR/pants
    mkdir -p "$fixture/demo/tests" "$fixture/apps/demo/tests" "$fixture/tests"
    git -C "$fixture" init -q
    printf '%s\n' \
        'all	tests/harness.sh' \
        'demo	demo/tests/a.bats demo/config.ini' \
        'none	.gitignore CODEOWNERS' \
        >"$fixture/tests/tags.tsv"
    printf '%s\n' '#!/bin/sh' >"$fixture/tests/harness.sh"
    printf '%s\n' '@test "a" { true; }' >"$fixture/demo/tests/a.bats"
    printf '%s\n' 'value' >"$fixture/demo/config.ini"
    printf '%s\n' 'orphan' >"$fixture/orphan.txt"
    printf '%s\n' 'value' >"$fixture/pyproject.toml"
    printf '%s\n' 'x = 1' >"$fixture/apps/demo/main.py"
    printf '%s\n' 'def test_x(): pass' >"$fixture/apps/demo/tests/test_demo.py"
    printf '%s\n' '# ignore' >"$fixture/.gitignore"
    printf '%s\n' '* @smores56' >"$fixture/CODEOWNERS"
    git -C "$fixture" add -A

    target() { printf '%s' "$1" | sha1sum | cut -c1-12; }

    run python3 "$repo_root/infra/scripts/pants-build.py" --root "$fixture"
    assert_success
    assert_output --partial "unowned path selects every suite: orphan.txt"

    build=$fixture/BUILD
    run sed -n '/name="bats-demo"/,/^)/p' "$build"
    assert_success
    assert_output --partial ":f_$(target demo/tests/a.bats)"
    assert_output --partial ":f_$(target demo/config.ini)"
    assert_output --partial ":f_$(target tests/harness.sh)"
    assert_output --partial ":f_$(target orphan.txt)"
    assert_output --partial 'environment="workspace"'

    # Checked-in hermetic targets share the one remote environment; its local
    # fallback must be Pants's local sandbox sentinel, not an undefined name.
    run grep -F 'remote_environment(' "$build"
    assert_success
    run grep -F 'fallback_environment="__local__"' "$build"
    assert_success
    run grep -F 'fallback_environment="local"' "$build"
    assert_failure
    run grep -F 'name="remote"' "$build"
    assert_failure

    # Python files belong to checked-in Python targets, not the generated root
    # BUILD; the generator drops its old monolithic pytest target too.
    run grep -F 'name="pytest"' "$build"
    assert_failure
    run grep -F "apps/demo/main.py" "$build"
    assert_failure
    run grep -F "apps/demo/tests/test_demo.py" "$build"
    assert_failure
    run grep -F "pyproject.toml" "$build"
    assert_success

    # Metadata files are owners in the root graph: a changed .gitignore or
    # CODEOWNERS is owned by a target without becoming a dependency of every
    # suite unless a table row names it.
    run grep -F "files(name=\"f_$(target .gitignore)\", sources=[\".gitignore\"])" "$build"
    assert_success
    run grep -F "files(name=\"f_$(target CODEOWNERS)\", sources=[\"CODEOWNERS\"])" "$build"
    assert_success
    run sed -n '/name="bats-demo"/,/^)/p' "$build"
    assert_success
    refute_output --partial ".gitignore"
    refute_output --partial "CODEOWNERS"

    run grep -F "//:bats-demo	demo/tests/a.bats" "$fixture/.pants-suites.tsv"
    assert_success

    cp "$build" "$BATS_TEST_TMPDIR/BUILD.first"
    run python3 "$repo_root/infra/scripts/pants-build.py" --root "$fixture"
    assert_success
    run cmp "$BATS_TEST_TMPDIR/BUILD.first" "$build"
    assert_success
}

@test "checked-in hermetic targets use the one remote environment" {
    for file in apps/BUILD infra/lib/python/BUILD hosts/server/tests/BUILD; do
        run grep -qF 'environment="remote_hermetic"' "$repo_root/$file"
        assert_success
    done
    run grep -qF 'remote_hermetic = "//:remote_hermetic"' "$repo_root/pants.toml"
    assert_success
    run grep -qF 'remote = "//:remote"' "$repo_root/pants.toml"
    assert_failure
}

@test "a checked-in suite target replaces its generated root target" {
    # The hermetic spike owns hosts/server/tests/state-snapshot.bats in a
    # checked-in BUILD, so the generator must not add a second target or file
    # owner; `.pants-suites.tsv` maps the checked-in target for CI parity, and
    # another row whose pattern matches the suite still depends on its file
    # target as the table says.
    fixture=$BATS_TEST_TMPDIR/pants-checked-in
    mkdir -p "$fixture/hosts/server/tests" "$fixture/tests"
    git -C "$fixture" init -q
    printf '%s\n' \
        'all	tests/harness.sh' \
        'core/state-snapshot	hosts/server/tests/state-snapshot.bats hosts/server/tests/data.txt' \
        'core/other	hosts/server/tests/other.bats hosts/server/*' \
        'none	.gitignore' \
        >"$fixture/tests/tags.tsv"
    printf '%s\n' '#!/bin/sh' >"$fixture/tests/harness.sh"
    printf '%s\n' '@test "a" { true; }' >"$fixture/hosts/server/tests/state-snapshot.bats"
    printf '%s\n' '@test "a" { true; }' >"$fixture/hosts/server/tests/other.bats"
    printf '%s\n' 'value' >"$fixture/hosts/server/tests/data.txt"
    printf '%s\n' \
        'files(name="state-snapshot-suite", sources=["state-snapshot.bats"])' \
        'test_shell_command(name="state-snapshot", command="tests/bats-target.sh hosts/server/tests/state-snapshot.bats")' \
        >"$fixture/hosts/server/tests/BUILD"
    git -C "$fixture" add -A

    run python3 "$repo_root/infra/scripts/pants-build.py" --root "$fixture"
    assert_success
    build=$fixture/BUILD
    run grep -F 'name="bats-core-state-snapshot"' "$build"
    assert_failure
    run grep -F 'sources=["hosts/server/tests/state-snapshot.bats"]' "$build"
    assert_failure
    run grep -F "//:bats-core-state-snapshot" "$fixture/.pants-suites.tsv"
    assert_failure
    run grep -F "hosts/server/tests:state-snapshot	hosts/server/tests/state-snapshot.bats" \
        "$fixture/.pants-suites.tsv"
    assert_success
    run sed -n '/name="bats-core-other"/,/^)/p' "$build"
    assert_success
    assert_output --partial "//hosts/server/tests:state-snapshot-suite"
}

# --- the ratchet -------------------------------------------------------------
# The checks above catch a pattern that names nothing. These catch the table's
# two silent failures: a tracked path no suite row claims -- it selects every
# suite from now on -- and a file a suite loads that no row names -- the change
# selects nothing that reads it. Both read the tree, not the table.
#
# Matching runs in one awk process per check. bats installs a DEBUG trap, so a
# bash loop costs about 300us per command: the same pass written as shell loops
# took minutes here, and this suite is already one of the gate's slowest.

meta_files='.gitignore CODEOWNERS'

claim_map() {  # claim_map <table>: "<tracked path>\t<rows claiming it>", as tags.sh matches
    git -C "$repo_root" ls-files | awk -F'\t' '
        function glob(p,    re, i, c) {
            re = "^"
            for (i = 1; i <= length(p); i++) {
                c = substr(p, i, 1)
                if (c == "*") re = re ".*"
                else if (c == "?") re = re "."
                else if (index("\\^$.[](){}|+", c)) re = re "\\" c
                else re = re c
            }
            return re "$"
        }
        FNR == NR {
            if ($0 == "" || $0 ~ /^#/) next
            m = split($2, pats, " ")
            for (i = 1; i <= m; i++) {
                k++
                row_of[k] = $1
                regex_of[k] = glob(pats[i])
            }
            next
        }
        {
            rows = ""
            for (i = 1; i <= k; i++)
                if ($0 ~ regex_of[i]) rows = rows (rows == "" ? "" : " ") row_of[i]
            print $0 "\t" (rows == "" ? "-" : rows)
        }
    ' "$1" -
}

@test "every tracked path is claimed by a row other than none" {
    # `none` runs nothing, so a path that lands there is a path no suite reads.
    # That is true of the meta files git owns and of nothing else; anything else
    # would select every suite on every change and no check would say so.
    bad=$(awk -F'\t' -v meta="$meta_files" '
        function is_meta(p,   n, i, a) {
            n = split(meta, a, " ")
            for (i = 1; i <= n; i++) if (a[i] == p) return 1
            return 0
        }
        {
            real = 0
            if ($2 != "-") {
                n = split($2, a, " ")
                for (i = 1; i <= n; i++) if (a[i] != "none") real = 1
            }
            if (!real && !is_meta($1)) print $1
        }
    ' "$BATS_FILE_TMPDIR/claims.tsv" | paste -sd' ')
    assert_equal "$bad" ""
}

@test "none holds exactly the files nothing reads" {
    # A token here is a promise that no suite can break. `*.md docs/*` sat in it
    # while docs/tests/docs.bats checked every link and anchor in those files.
    none=$(awk -F'\t' '$1 == "none" { print $2 }' "$tags_file" |
        tr ' ' '\n' | sed '/^$/d' | LC_ALL=C sort | paste -sd' ')
    assert_equal "$none" "$meta_files"
}

@test "every meta file but .gitignore keeps a row that runs" {
    # `none` may list CODEOWNERS because git owns it, but CODEOWNERS is also
    # held to the critical doc, so a real row has to keep claiming it.
    bad=$(awk -F'\t' -v meta="$meta_files" '
        BEGIN { n = split(meta, a, " "); for (i = 1; i <= n; i++) if (a[i] != ".gitignore") want[a[i]] = 1 }
        {
            real = 0
            if ($2 != "-") {
                m = split($2, r, " ")
                for (i = 1; i <= m; i++) if (r[i] != "none") real = 1
            }
            if (($1 in want) && !real) print $1
        }
    ' "$BATS_FILE_TMPDIR/claims.tsv" | paste -sd' ')
    assert_equal "$bad" ""
}

loads() {  # loads <suite>: the literal load/source targets the suite names
    local suite=$1 token
    while read -r _ token; do
        token=${token%\"}
        token=${token#\"}
        token=${token%\'}
        token=${token#\'}
        # A value it read from the tree (`source "$lib"`), an assignment, or an
        # absolute path names no file this table can hold to.
        case $token in '' | *'$'* | *=* | /*) continue ;; esac
        printf '%s\n' "$token"
    done < <(sed -nE 's/^[[:space:]]*(load|source)[[:space:]]+([^[:space:]]+).*/\1 \2/p' "$suite")
}

NORM=''
normalize() {  # normalize <path>: drop . and .. segments without touching the disk
    local part out=''
    local IFS=/
    for part in $1; do
        case $part in
            '' | .) ;;
            ..) out=${out%/*} ;;
            *) out=${out:+$out/}$part ;;
        esac
    done
    NORM=$out
}

@test "every file a suite loads selects that suite" {
    # A suite that loads a lib depends on it as much as on its own file: drop
    # the edge and a change to the lib stops running the suite that reads it.
    edges=$(mktemp)
    while IFS= read -r suite; do
        tag=$(awk -F'\t' -v suite="$suite" '
            { n = split($2, pattern, " ") }
            n && pattern[1] == suite { print $1; exit }
        ' "$tags_file")
        [ -n "$tag" ] || continue
        dir=${suite%/*}
        while IFS= read -r token; do
            normalize "$dir/$token"
            lib=$NORM
            [ -f "$repo_root/$lib" ] ||
                { normalize "$dir/${token%.bash}.bash"; lib=$NORM; }
            [ -f "$repo_root/$lib" ] || continue
            printf '%s\t%s\n' "$lib" "$tag" >>"$edges"
        done < <(loads "$suite")
    done < <(suites)
    bad=$(awk -F'\t' 'NR == FNR { rows[$1] = $2; next }
        {
            hit = 0
            if ($1 in rows && rows[$1] != "-") {
                n = split(rows[$1], a, " ")
                for (i = 1; i <= n; i++) if (a[i] == "all" || a[i] == $2) hit = 1
            }
            if (!hit) print $1 "->" $2
        }' "$BATS_FILE_TMPDIR/claims.tsv" "$edges" | paste -sd' ')
    rm -f "$edges"
    assert_equal "$bad" ""
}

@test "a row token that vanishes never stops selecting its paths" {
    # Narrowing a row is how the gate gets cheap, and how it silently stops
    # covering a file: the edit only has to drop one pattern, and the suite it
    # used to select still passes -- because it no longer runs. Every path the
    # dropped pattern still names must keep selecting that row. A drop that is
    # meant to lose coverage is named in tests/tags-shrink.tsv as `tag<TAB>pattern`,
    # so the acknowledgement is reviewable in the diff; an ack with no current
    # drop fails as stale.
    base=$(git -C "$repo_root" merge-base origin/main HEAD 2>/dev/null ||
        git -C "$repo_root" rev-parse -q --verify HEAD^1 2>/dev/null) || base=''
    [ -n "$base" ] || fail "no base to compare the table with"
    old=$(git -C "$repo_root" show "$base:tests/tags.tsv" 2>/dev/null) || old=''
    [ -n "$old" ] || fail "$base has no tests/tags.tsv to compare with"
    printf '%s\n' "$old" >"$BATS_TEST_TMPDIR/old.tsv"
    ack=${TAGS_SHRINK:-$repo_root/tests/tags-shrink.tsv}
    prior=$BATS_TEST_TMPDIR/prior.tsv
    git -C "$repo_root" show "$base:tests/tags-shrink.tsv" >"$prior" 2>/dev/null || : >"$prior"
    shrink_check "$BATS_TEST_TMPDIR/old.tsv" "$tags_file" "$ack" \
        "$BATS_TEST_TMPDIR/shrink" "$prior"
    assert_equal "$(cat "$BATS_TEST_TMPDIR/shrink/unacked.tsv")" ""
    assert_equal "$(cat "$BATS_TEST_TMPDIR/shrink/stale.tsv")" ""
    bad=$(awk -F'\t' '
        function glob(p,   re, i, c) {
            re = "^"
            for (i = 1; i <= length(p); i++) {
                c = substr(p, i, 1)
                if (c == "*") re = re ".*"
                else if (c == "?") re = re "."
                else if (index("\\^$.[](){}|+", c)) re = re "\\" c
                else re = re c
            }
            return re "$"
        }
        NR == FNR { rows[$1] = $2; next }
        {
            re = glob($2)
            for (path in rows) {
                if (path !~ re) continue
                hit = 0
                if (rows[path] != "-") {
                    n = split(rows[path], a, " ")
                    for (i = 1; i <= n; i++) if (a[i] == "all" || a[i] == $1) hit = 1
                }
                if (!hit) print path "->" $1
            }
        }
    ' "$BATS_FILE_TMPDIR/claims.tsv" "$BATS_TEST_TMPDIR/shrink/unacked.tsv" | paste -sd' ')
    assert_equal "$bad" ""
}

@test "a table drop without an acknowledgement fails" {
    printf 'alpha/tag\tpath/one\n' >"$BATS_TEST_TMPDIR/old.tsv"
    : >"$BATS_TEST_TMPDIR/current.tsv"
    : >"$BATS_TEST_TMPDIR/ack.tsv"
    shrink_check "$BATS_TEST_TMPDIR/old.tsv" "$BATS_TEST_TMPDIR/current.tsv" \
        "$BATS_TEST_TMPDIR/ack.tsv" "$BATS_TEST_TMPDIR/new"
    assert_equal "$(cat "$BATS_TEST_TMPDIR/new/unacked.tsv")" "alpha/tag	path/one"
}

@test "a stale shrink acknowledgement fails" {
    printf 'alpha/tag\tpath/one\n' >"$BATS_TEST_TMPDIR/old.tsv"
    printf 'alpha/tag\tpath/one\n' >"$BATS_TEST_TMPDIR/current.tsv"
    printf 'alpha/tag\tgone\tno longer a drop\n' >"$BATS_TEST_TMPDIR/ack.tsv"
    shrink_check "$BATS_TEST_TMPDIR/old.tsv" "$BATS_TEST_TMPDIR/current.tsv" \
        "$BATS_TEST_TMPDIR/ack.tsv" "$BATS_TEST_TMPDIR/stale"
    assert_equal "$(cat "$BATS_TEST_TMPDIR/stale/stale.tsv")" "alpha/tag	gone"
}

@test "a drop with a matching acknowledgement passes" {
    printf 'alpha/tag\tpath/one\n' >"$BATS_TEST_TMPDIR/old.tsv"
    : >"$BATS_TEST_TMPDIR/current.tsv"
    printf 'alpha/tag\tpath/one\tdeliberate\n' >"$BATS_TEST_TMPDIR/ack.tsv"
    shrink_check "$BATS_TEST_TMPDIR/old.tsv" "$BATS_TEST_TMPDIR/current.tsv" \
        "$BATS_TEST_TMPDIR/ack.tsv" "$BATS_TEST_TMPDIR/ok"
    assert_equal "$(cat "$BATS_TEST_TMPDIR/ok/unacked.tsv")" ""
    assert_equal "$(cat "$BATS_TEST_TMPDIR/ok/stale.tsv")" ""
}

@test "an acknowledgement inherited from the base is not stale" {
    : >"$BATS_TEST_TMPDIR/old.tsv"
    : >"$BATS_TEST_TMPDIR/current.tsv"
    printf 'alpha/tag\tgone\tmerged earlier\n' >"$BATS_TEST_TMPDIR/ack.tsv"
    printf 'alpha/tag\tgone\n' >"$BATS_TEST_TMPDIR/prior.tsv"
    shrink_check "$BATS_TEST_TMPDIR/old.tsv" "$BATS_TEST_TMPDIR/current.tsv" \
        "$BATS_TEST_TMPDIR/ack.tsv" "$BATS_TEST_TMPDIR/inherited" "$BATS_TEST_TMPDIR/prior.tsv"
    assert_equal "$(cat "$BATS_TEST_TMPDIR/inherited/stale.tsv")" ""
}

@test "a path a row claims selects that row's suite" {
    # The table is shared: six suites read it, so the row for one of them must
    # not have to enumerate the others. Membership, not an exact list.
    run sh "$tags_sh" hosts/server/scripts/storage-layout.sh
    assert_output --partial "hosts/server/tests/storage-layout.bats"
    assert_output --regexp "hosts/server/tests/backup-plane-layout\\.bats"
}

@test "a path several rows claim selects all of them" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    printf 'aaa\ttests/aaa.bats README.md\ncore/storage-layout\thosts/server/tests/storage-layout.bats README.md\n' >"$repo/tests/tags.tsv"
    run sh "$repo/tests/tags.sh" README.md
    assert_output "tests/aaa.bats
hosts/server/tests/storage-layout.bats"
}

@test "a path no row claims selects every suite" {
    run sh "$tags_sh" brand/new/thing
    assert_equal "$(printf '%s\n' "$output" | wc -l)" "$(suites | wc -l)"
}

@test "the user domain selects no machine suite" {
    # The user gate is independent: a dotfile change must not pull the machine
    # suites in, and must not fall open to every suite either.
    run sh "$tags_sh" user/common/.config/fish/config.fish
    assert_output ""
}

@test "a user markdown file selects no machine suite" {
    # The docs row's `*.md` is broad enough to match user/README.md; the domain
    # row owns the path outright, so the machine docs suite does not run for it.
    run sh "$tags_sh" user/README.md
    assert_output ""
}

@test "a harness change selects every suite" {
    run sh "$tags_sh" tests/helpers.bash
    assert_equal "$(printf '%s\n' "$output" | wc -l)" "$(suites | wc -l)"
}

@test "a documentation change selects the docs suite" {
    # docs/tests/docs.bats checks every markdown link and anchor, which is all a
    # docs-only commit can break; `none` used to swallow it and run nothing.
    run sh "$tags_sh" docs/datasets.md
    assert_output "docs/tests/docs.bats"
}

@test "a infra/lib/-only change selects every suite that compares the lib" {
    # infra/lib/ is the one copy of what each host shares, so a change under it has to
    # run the drift comparison and each image suite that holds its host's copy to
    # it. A row that lost infra/lib/ would leave the comparison green and unrun.
    repo=$BATS_TEST_TMPDIR/lib
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    cp "$tags_file" "$repo/tests/tags.tsv"
    git -C "$repo" init -q
    git -C "$repo" add tests
    git -C "$repo" -c user.name=t -c user.email=t@t commit -qm base
    mkdir -p "$repo/infra/lib/containers/policy.d" "$repo/infra/lib/greenboot/required.d"
    : >"$repo/infra/lib/containers/policy.d/10-registries.conf"
    : >"$repo/infra/lib/greenboot/required.d/10-health.sh"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_success
    assert_output --partial "infra/lib/tests/lib-drift.bats"
    assert_output --partial "hosts/server/tests/server-image.bats"
    assert_output --partial "hosts/laptop/tests/laptop-image.bats"
    # The greenboot required check is data per host: both health suites hold it.
    assert_output --partial "hosts/server/tests/smortress-health.bats"
    assert_output --partial "hosts/edge/tests/edge-health.bats"
}

@test "--changed reads the diff against the base" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    cp "$tags_file" "$repo/tests/tags.tsv"
    git -C "$repo" init -q
    git -C "$repo" add tests
    git -C "$repo" -c user.name=t -c user.email=t@t commit -qm base
    mkdir -p "$repo/hosts/server/scripts"
    cp "$repo_root/hosts/server/scripts/storage-layout.sh" "$repo/hosts/server/scripts/"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_output --partial "hosts/server/tests/storage-layout.bats"
}

@test "--full prints every suite in the tree and reads no stdin" {
    # A path on stdin is the shape that would win if --full fell through to the
    # stdin branch: it would print one selection, not the tree.
    run bash -c "printf 'infra/tests/lint.bats\n' | sh '$tags_sh' --full"
    assert_success
    assert_equal "$output" "$(suites)"
}

@test "--guarded accepts the selector's own diff, unchanged" {
    repo=$BATS_TEST_TMPDIR/guarded
    diff_repo "$repo"
    changed=$BATS_TEST_TMPDIR/changed
    printf 'hosts/server/scripts/storage-layout.sh\n' >"$changed"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD --guarded '$changed'"
    assert_success
    # The guard is a tripwire, not a filter: the selection it lets through is the
    # one the same call makes without it.
    plain=$(cd "$repo" && sh tests/tags.sh --changed --base HEAD)
    assert_equal "$output" "$plain"
}

@test "--guarded refuses a diff list naming a path the selector does not see" {
    repo=$BATS_TEST_TMPDIR/guarded-caller
    diff_repo "$repo"
    changed=$BATS_TEST_TMPDIR/caller-only
    printf 'hosts/server/scripts/storage-layout.sh\ninfra/lib/pins.env\n' >"$changed"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD --guarded '$changed' 2>&1"
    assert_failure 1
    assert_output --partial "tags: the caller's diff and the selector's diff disagree"
    assert_output --partial "caller-only infra/lib/pins.env"
}

@test "--guarded refuses a diff list missing a path the selector sees" {
    repo=$BATS_TEST_TMPDIR/guarded-selector
    diff_repo "$repo"
    changed=$BATS_TEST_TMPDIR/selector-only
    : >"$changed"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD --guarded '$changed' 2>&1"
    assert_failure 1
    assert_output --partial "tags: the caller's diff and the selector's diff disagree"
    assert_output --partial "selector-only hosts/server/scripts/storage-layout.sh"
}

@test "--guarded without --changed, or naming no file, is a usage error" {
    changed=$BATS_TEST_TMPDIR/changed
    printf 'infra/tests/lint.bats\n' >"$changed"
    run sh "$tags_sh" --guarded "$changed" infra/tests/lint.bats
    assert_failure 2
    run sh "$tags_sh" --changed --guarded "$BATS_TEST_TMPDIR/nosuch"
    assert_failure 2
    assert_output --partial "is not a file"
}

# diff_repo <dir>: a checkout carrying the selector and the real table with one
# untracked file its diff sees. The untracked half is the point: the selector
# reads `ls-files --others` as well as `git diff`, so a caller that computed only
# the latter is exactly the disagreement the guard exists to catch.
diff_repo() {
    local dir=$1
    mkdir -p "$dir/tests" "$dir/hosts/server/scripts"
    cp "$tags_sh" "$dir/tests/tags.sh"
    cp "$tags_file" "$dir/tests/tags.tsv"
    git -C "$dir" init -q
    git -C "$dir" add tests
    git -C "$dir" -c user.name=t -c user.email=t@t commit -qm base
    cp "$repo_root/hosts/server/scripts/storage-layout.sh" "$dir/hosts/server/scripts/"
}

# --- CI wiring ---------------------------------------------------------------
# ci.yml runs one `check` job: it asks tests/tags.sh which suites a diff selects
# and executes exactly those files. The row checks above already hold every
# suite to a row, so this section holds what the job cannot assert about
# itself: a job a pull request triggers has to run on every pull request, and
# every suite keeps exactly one `# bats file_tags=` line.
#
# A `paths:` filter does not skip a required check, it leaves it Pending -- so
# the pull request waits on a report that never comes, and the only way past it
# is a bypass. The job decides inside itself what to run instead, and the suites
# below still say which of them a change selects.

suite_tags() {  # the area each suite declares
    while IFS= read -r suite; do
        sed -nE 's/^# bats file_tags=//p' "$suite" | head -n1
    done < <(suites)
}

@test "the owner guard runs on the code that decides what CI runs" {
    # The guard lives in a script so infra/scripts/tests/ci-guard.bats can hold its answer;
    # this holds the job to invoking it at all, and to passing the diff it read.
    grep -qF -- 'infra/scripts/check/ci-owner-guard.sh' .github/workflows/ci.yml
    grep -qF -- 'infra/scripts/check/ci-owner-guard.sh "$ACTOR" "$OWNER" <"$changed"' .github/workflows/ci.yml
}

@test "the one check job runs the selector, not a list of its own" {
    # The membership above is only real if CI asks the same question: a job that
    # enumerated suites itself would leave a row's claim unread.
    grep -qF -- 'tests/tags.sh --changed' .github/workflows/ci.yml
    run sh "$tags_sh" infra/tofu/dns.tf
    assert_output --partial 'infra/tofu/tests/check.bats'
}

@test "no workflow a pull request triggers filters the paths it runs on" {
    # Read per trigger, not per file, so a `push:` filter staying where it
    # belongs (publish-*, tofu-apply) is not mistaken for the gate: only the
    # pull_request trigger is the one a required check reports through.
    filtered=$(
        for workflow in .github/workflows/*.yml; do
            awk -v file="${workflow##*/}" '
                /^[A-Za-z_]/ { triggers = ($1 == "on:") }
                triggers && /^  [a-z_]+:/ { trigger = $1 }
                triggers && /^    paths(-ignore)?:/ && trigger ~ /^pull_request/ { print file ": " trigger }
            ' "$workflow"
        done
    )
    assert_equal "$filtered" ""
}

@test "every suite declares its area exactly once" {
    bad=''
    while IFS= read -r suite; do
        count=$(grep -cE '^# bats file_tags=' "$suite")
        # Zero would leave the tag-derived helpers with nothing to read; two
        # would let a stray line disagree with the one register() reads.
        [[ $count == 1 ]] || bad="$bad $suite($count)"
    done < <(suites)
    assert_equal "$bad" ""
}

@test "the area scan reads every suite the tree has" {
    # suites() finds and suite_tags() greps: a grep that stopped short of a
    # suite's depth would let its tag escape the checks above. Both read the
    # same tree, so any divergence fails here.
    expected=$(while IFS= read -r suite; do
        sed -nE 's/^# bats file_tags=//p' "$suite" | head -n1
    done < <(suites) | sort)
    assert_equal "$(suite_tags | sort)" "$expected"
}

@test "every test in a suite carries the suite's tag" {
    # register() selects tests by tag, so an untagged test is invisible to every
    # tag-derived helper. A file's `# bats file_tags=` covers its literal @tests
    # but not the ones register() creates, which is why register reads the same
    # line; this counts both.
    #
    # Two `bats --count` spawns per suite ran serially here and were most of
    # this suite's wall time. They do not depend on each other, and a count is
    # the whole answer, so they run side by side and collect failures after.
    # Both counts come from the same spawn pair; a count that could not be read
    # is a failure of this check, not a pass, so the worker prints it as one and
    # the pipeline's status is read instead of dropped.
    out=$BATS_TEST_TMPDIR/counts
    if ! suites | xargs -P "${BATS_JOBS:-$(nproc)}" -n1 sh -c '
        set -e
        suite=$1
        tag=$(sed -nE "s/^# bats file_tags=//p" "$suite" | head -n1)
        [ -n "$tag" ] || { printf "%s(no file_tags)\n" "$suite"; exit 0; }
        all=$(bats --count "$suite")
        case $all in "" | *[!0-9]*) printf "%s(count unreadable)\n" "$suite"; exit 0 ;; esac
        tagged=$(bats --filter-tags "$tag" --count "$suite" 2>/dev/null | tr -dc 0-9)
        [ "$all" = "$tagged" ] || printf "%s(%s/%s)\n" "$suite" "$tagged" "$all"
    ' _ >"$out"; then
        bad="could not count the suites: $out"
    else
        bad=$(paste -sd' ' <"$out")
    fi
    assert_equal "$bad" ""
}
