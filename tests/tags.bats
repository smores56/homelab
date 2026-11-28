#!/usr/bin/env bats
# bats file_tags=lint
# tests/tags.tsv decides which suites a change selects; these hold it to the
# tree, so a new suite without a row, a stale pattern, or a row naming nothing
# fails here instead of going unnoticed.
load helpers

tags_file=$repo_root/tests/tags.tsv
tags_sh=$repo_root/tests/tags.sh
tab=$(printf '\t')

suites() {  # every suite path under tests/, one per line
    find tests -name '*.bats' -type f | sort
}

@test "every suite has a row in tags.tsv" {
    missing=''
    while IFS= read -r suite; do
        name=${suite#tests/}
        name=${name%.bats}
        grep -qF "$name$tab" "$tags_file" || missing="$missing $name"
    done < <(suites)
    assert_equal "$missing" ""
}

@test "no tag has two rows" {
    # Two rows for one tag select the same suite twice and hide which claim is
    # stale; a merge that resolves by keeping both is the way it happens.
    dups=$(cut -f1 "$tags_file" | grep -v '^#' | sort | uniq -d | tr '\n' ' ')
    assert_equal "$dups" ""
}

@test "every suite's own row claims it" {
    # Read the row, not the selection: an unclaimed path selects every suite, so
    # a row that forgets its own file would still look right through tags.sh.
    bad=''
    while IFS= read -r suite; do
        name=${suite#tests/}
        name=${name%.bats}
        row=$(grep -F "$name$tab" "$tags_file" | head -n1)
        pattern=$(cut -f2 <<<"$row")
        # shellcheck disable=SC2086  # a row lists its patterns space-separated
        for p in $pattern; do
            [[ $p == "$suite" ]] && continue 2
        done
        bad="$bad $suite"
    done < <(suites)
    assert_equal "$bad" ""
}

@test "every tags.tsv row names a suite that exists" {
    bad=''
    while IFS=$tab read -r tag patterns || [ -n "$tag" ]; do
        case $tag in ''|'#'*|all|none) continue ;; esac
        [ -f "tests/$tag.bats" ] || bad="$bad $tag"
    done <"$tags_file"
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
    bad=$(claim_map "$tags_file" | awk -F'\t' -v meta="$meta_files" '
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
    ' | paste -sd' ')
    assert_equal "$bad" ""
}

@test "none holds exactly the files nothing reads" {
    # A token here is a promise that no suite can break. `*.md docs/*` sat in it
    # while tests/docs.bats checked every link and anchor in those files.
    none=$(awk -F'\t' '$1 == "none" { print $2 }' "$tags_file" |
        tr ' ' '\n' | sed '/^$/d' | LC_ALL=C sort | paste -sd' ')
    assert_equal "$none" "$meta_files"
}

@test "every meta file but .gitignore keeps a row that runs" {
    # `none` may list CODEOWNERS because git owns it, but CODEOWNERS is also
    # held to the critical doc, so a real row has to keep claiming it.
    bad=$(claim_map "$tags_file" | awk -F'\t' -v meta="$meta_files" '
        BEGIN { n = split(meta, a, " "); for (i = 1; i <= n; i++) if (a[i] != ".gitignore") want[a[i]] = 1 }
        {
            real = 0
            if ($2 != "-") {
                m = split($2, r, " ")
                for (i = 1; i <= m; i++) if (r[i] != "none") real = 1
            }
            if (($1 in want) && !real) print $1
        }
    ' | paste -sd' ')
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
        tag=${suite#tests/}
        tag=${tag%.bats}
        dir=${suite%/*}
        while IFS= read -r token; do
            normalize "$dir/$token"
            lib=$NORM
            [ -f "$repo_root/$lib" ] ||
                { normalize "$dir/${token%.bash}.bash"; lib=$NORM; }
            [ -f "$repo_root/$lib" ] ||
                { normalize "tests/${token%.bash}.bash"; lib=$NORM; }
            [ -f "$repo_root/$lib" ] || continue
            case $lib in tests/*) ;; *) continue ;; esac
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
        }' <(claim_map "$tags_file") "$edges" | paste -sd' ')
    rm -f "$edges"
    assert_equal "$bad" ""
}

@test "a row token that vanishes never stops selecting its paths" {
    # Narrowing a row is how the gate gets cheap, and how it silently stops
    # covering a file: the edit only has to drop one pattern, and the suite it
    # used to select still passes -- because it no longer runs. Every path the
    # dropped pattern named must still select that row; a drop that is meant to
    # lose coverage has to be named with GATE_TABLE_SHRINK=1.
    if [ "${GATE_TABLE_SHRINK:-0}" = 1 ]; then
        skip "GATE_TABLE_SHRINK=1: the shrunk selection is acknowledged"
    fi
    base=$(git -C "$repo_root" merge-base origin/main HEAD 2>/dev/null) ||
        skip "no origin/main to compare the table with"
    git -C "$repo_root" show "$base:tests/tags.tsv" >"$BATS_TEST_TMPDIR/old.tsv"
    dropped=$(mktemp)
    awk -F'\t' '
        function has(list, p,   n, i, a) {
            n = split(list, a, " ")
            for (i = 1; i <= n; i++) if (a[i] == p) return 1
            return 0
        }
        FNR == NR { if ($0 == "" || $0 ~ /^#/) next; old[$1] = $2; next }
        { if ($0 == "" || $0 ~ /^#/) next; new[$1] = $2 }
        END {
            for (tag in old) {
                if (tag == "all" || tag == "none") continue
                n = split(old[tag], pats, " ")
                for (i = 1; i <= n; i++)
                    if (!(tag in new) || !has(new[tag], pats[i])) print tag "\t" pats[i]
            }
        }
    ' "$BATS_TEST_TMPDIR/old.tsv" "$tags_file" >"$dropped"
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
    ' <(claim_map "$tags_file") "$dropped" | paste -sd' ')
    rm -f "$dropped"
    assert_equal "$bad" ""
}

@test "a path a row claims selects that row's suite" {
    # The table is shared: six suites read it, so the row for one of them must
    # not have to enumerate the others. Membership, not an exact list.
    run sh "$tags_sh" scripts/storage-layout.sh
    assert_output --partial "tests/core/storage-layout.bats"
    assert_output --regexp "tests/core/restic-plane-[a-z0-9]+\.bats"
}

@test "a path several rows claim selects all of them" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    printf 'aaa\tREADME.md\ncore/storage-layout\tREADME.md\n' >"$repo/tests/tags.tsv"
    run sh "$repo/tests/tags.sh" README.md
    assert_output "tests/aaa.bats
tests/core/storage-layout.bats"
}

@test "a path no row claims selects every suite" {
    run sh "$tags_sh" brand/new/thing
    assert_equal "$(printf '%s\n' "$output" | wc -l)" "$(find tests -name '*.bats' | wc -l)"
}

@test "a harness change selects every suite" {
    run sh "$tags_sh" tests/helpers.bash
    assert_equal "$(printf '%s\n' "$output" | wc -l)" "$(find tests -name '*.bats' | wc -l)"
}

@test "a documentation change selects the docs suite" {
    # tests/docs.bats checks every markdown link and anchor, which is all a
    # docs-only commit can break; `none` used to swallow it and run nothing.
    run sh "$tags_sh" docs/core/apps-tenant.md
    assert_output "tests/docs.bats"
}

@test "a lib/-only change selects every suite that compares the lib" {
    # lib/ is the one copy of what each host shares, so a change under it has to
    # run the drift comparison and each image suite that holds its host's copy to
    # it. A row that lost lib/ would leave the comparison green and unrun.
    repo=$BATS_TEST_TMPDIR/lib
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    cp "$tags_file" "$repo/tests/tags.tsv"
    git -C "$repo" init -q
    git -C "$repo" add tests
    git -C "$repo" -c user.name=t -c user.email=t@t commit -qm base
    mkdir -p "$repo/lib/containers/policy.d" "$repo/lib/greenboot/required.d"
    : >"$repo/lib/containers/policy.d/10-registries.conf"
    : >"$repo/lib/greenboot/required.d/10-health.sh"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_success
    assert_output --partial "tests/image/lib-drift.bats"
    assert_output --partial "tests/image/server-image.bats"
    assert_output --partial "tests/image/laptop-image.bats"
    # The greenboot required check is data per host: both health suites hold it.
    assert_output --partial "tests/deploy/smortress-health.bats"
    assert_output --partial "tests/deploy/edge-health.bats"
}

@test "--changed reads the diff against the base" {
    repo=$BATS_TEST_TMPDIR/repo
    mkdir -p "$repo/tests"
    cp "$tags_sh" "$repo/tests/tags.sh"
    cp "$tags_file" "$repo/tests/tags.tsv"
    git -C "$repo" init -q
    git -C "$repo" add tests
    git -C "$repo" -c user.name=t -c user.email=t@t commit -qm base
    mkdir -p "$repo/scripts"
    cp "$repo_root/scripts/storage-layout.sh" "$repo/scripts/"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_output --partial "tests/core/storage-layout.bats"
}

# --- CI areas ----------------------------------------------------------------
# ci.yml runs one job per area. bats selects by tag with a repeated
# `--filter-tags` per alternative: a single `a||b` string is not an expression
# and selects nothing, which is how three suites silently left CI once.
# A suite whose tag no job claims would run nowhere; a claimed tag with no suite
# means a job that can only ever fail on "Found no tests".
#
# The other half is the gate itself: a job a pull request triggers has to run on
# every pull request. A `paths:` filter does not skip a required check, it leaves
# it Pending -- so the pull request waits on a report that never comes, and the
# only way past it is a bypass. The area job decides inside itself what to run
# instead, and the suites below still say which of them a change selects.

local_only='actionlint'

area_tags() {  # the tags the workflow's filter expressions name
    grep -oE -- "--filter-tags '?[a-z-]+'?" "$repo_root/.github/workflows/ci.yml" |
        sed -E "s/--filter-tags '?([a-z-]+)'?/\1/" | sort -u
}

suite_tags() {  # the area each suite declares
    grep -hE '^# bats file_tags=' tests/*.bats tests/*/*.bats | sed -E 's/.*file_tags=//'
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
        # Zero would drop every test from every area job; two would let a stray
        # line disagree with the one register() reads.
        [[ $count == 1 ]] || bad="$bad $suite($count)"
    done < <(suites)
    assert_equal "$bad" ""
}

@test "every suite's tag is claimed by a CI area job or declared local-only" {
    areas=$(area_tags)
    missing=''
    for tag in $(suite_tags | sort -u); do
        [[ $tag == "$local_only" ]] && continue
        grep -qx "$tag" <<<"$areas" || missing="$missing $tag"
    done
    assert_equal "$missing" ""
}

@test "register derives the area each suite declares" {
    # register() maps a path to a tag without a subprocess; this holds that
    # table to the `# bats file_tags=` line it replaced.
    bad=''
    while IFS= read -r suite; do
        declared=$(grep -hE '^# bats file_tags=' "$suite" | head -n1 | sed -E 's/.*file_tags=//')
        case $suite in
            tests/*/*.bats) expected=${suite#tests/}; expected=${expected%%/*} ;;
            tests/lint.bats | tests/tags.bats | tests/ci-gate.bats) expected=lint ;;
            tests/docs.bats) expected=docs ;;
            tests/actionlint.bats) expected=actionlint ;;
            tests/tofu-fmt.bats) expected=tofu ;;
            *) expected=unmapped ;;
        esac
        [[ $declared == "$expected" ]] || bad="$bad $suite($declared, not $expected)"
    done < <(suites)
    assert_equal "$bad" ""
}

@test "every test in a suite carries the suite's tag" {
    # The area jobs select by tag, so an untagged test runs in no job. A file's
    # `# bats file_tags=` covers its literal @tests but not the ones register()
    # creates, which is why register reads the same line; this counts both.
    #
    # Two `bats --count` spawns per suite ran serially here and were most of
    # this suite's wall time. They do not depend on each other, and a count is
    # the whole answer, so they run side by side and collect failures after.
    bad=$(suites | xargs -P "$(nproc)" -n1 sh -c '
        suite=$1
        tag=$(sed -nE "s/^# bats file_tags=//p" "$suite" | head -n1)
        all=$(bats --count "$suite")
        tagged=$(bats --filter-tags "$tag" --count "$suite" 2>/dev/null | tr -dc 0-9)
        [ "$all" = "$tagged" ] || printf "%s(%s/%s)\n" "$suite" "$tagged" "$all"
    ' _ | paste -sd' ')
    assert_equal "$bad" ""
}

@test "every CI area names a tag a suite carries" {
    tags=$(suite_tags | sort -u)
    stale=''
    for area in $(area_tags); do
        grep -qx "$area" <<<"$tags" || stale="$stale $area"
    done
    assert_equal "$stale" ""
}

@test "the local-only list names a suite that exists" {
    grep -qx "$local_only" <<<"$(suite_tags)" || {
        printf '%s names no suite\n' "$local_only" >&2
        return 1
    }
}
