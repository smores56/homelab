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

suites() {  # every suite path under tests/, one per line
    find tests -name '*.bats' -type f | sort
}

@test "every suite has a row in tags.tsv" {
    missing=''
    while IFS= read -r suite; do
        name=${suite#tests/}
        name=${name%.bats}
        awk -F'\t' -v name="$name" '$1 == name { found = 1 } END { exit(found ? 0 : 1) }' \
            "$tags_file" || missing="$missing $name"
    done < <(suites)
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
    # Read the row, not the selection: an unclaimed path selects every suite, so
    # a row that forgets its own file would still look right through tags.sh.
    bad=''
    while IFS= read -r suite; do
        name=${suite#tests/}
        name=${name%.bats}
        row=$(awk -F'\t' -v name="$name" '$1 == name { print; exit }' "$tags_file")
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
        case $tag in
            ''|'#'*|all|none) continue ;;
            # The independent user domain has a gate of its own, not a machine
            # suite; the row exists so its paths are claimed rather than falling
            # open to every machine suite.
            user) continue ;;
        esac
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
    # The selector, the helper every suite loads, and the hook change which
    # suites run, so a change to them has to run everything once. Exact list:
    # `tags.tsv` and `tags.bats` assert the table instead, and the ratchet below
    # covers them, so dropping a harness file is a deliberate edit here.
    all=$(awk -F'\t' '$1 == "all" { print $2 }' "$tags_file")
    assert_equal "$all" "tests/tags.sh tests/helpers.bash .githooks/*"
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
    # while tests/docs.bats checked every link and anchor in those files.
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

@test "the user domain selects no machine suite" {
    # The user gate is independent: a dotfile change must not pull the machine
    # suites in, and must not fall open to every suite either.
    run sh "$tags_sh" user/common/.config/fish/config.fish
    assert_output ""
}

@test "a harness change selects every suite" {
    run sh "$tags_sh" tests/helpers.bash
    assert_equal "$(printf '%s\n' "$output" | wc -l)" "$(find tests -name '*.bats' | wc -l)"
}

@test "a documentation change selects the docs suite" {
    # tests/docs.bats checks every markdown link and anchor, which is all a
    # docs-only commit can break; `none` used to swallow it and run nothing.
    run sh "$tags_sh" docs/backup-runs.md
    assert_output "tests/docs.bats"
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
    mkdir -p "$repo/hosts/server/scripts"
    cp "$repo_root/hosts/server/scripts/storage-layout.sh" "$repo/hosts/server/scripts/"
    run sh -c "cd '$repo' && sh tests/tags.sh --changed --base HEAD"
    assert_output --partial "tests/core/storage-layout.bats"
}

@test "--full prints every suite in the tree and reads no stdin" {
    # A path on stdin is the shape that would win if --full fell through to the
    # stdin branch: it would print one selection, not the tree.
    run bash -c "printf 'tests/lint.bats\n' | sh '$tags_sh' --full"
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
    printf 'tests/lint.bats\n' >"$changed"
    run sh "$tags_sh" --guarded "$changed" tests/lint.bats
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

suite_tags() {  # the area each suite declares, at any depth under tests/
    grep -rhE '^# bats file_tags=' --include='*.bats' tests | sed -E 's/.*file_tags=//'
}

@test "the owner guard runs on the code that decides what CI runs" {
    # The guard lives in a script so tests/ci-guard.bats can hold its answer;
    # this holds the job to invoking it at all, and to passing the diff it read.
    grep -qF -- 'infra/scripts/check/ci-owner-guard.sh' .github/workflows/ci.yml
    grep -qF -- 'infra/scripts/check/ci-owner-guard.sh "$ACTOR" "$OWNER" <"$changed"' .github/workflows/ci.yml
}

@test "the one check job runs the selector, not a list of its own" {
    # The membership above is only real if CI asks the same question: a job that
    # enumerated suites itself would leave a row's claim unread.
    grep -qF -- 'tests/tags.sh --changed' .github/workflows/ci.yml
    run sh "$tags_sh" infra/tofu/dns.tf
    assert_output --partial 'tests/tofu/check.bats'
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

area_of_path() {  # area_of_path <suite>: the file_tags area its path derives
    local rel=${1#tests/}
    if [[ $rel == */* ]]; then
        # A nested suite's area is its first directory at any depth, so a suite
        # three directories down still lands in the area of its top directory.
        printf '%s\n' "${rel%%/*}"
        return
    fi
    case $rel in
        ci-guard.bats | lint.bats | tags.bats | gate.bats | skips.bats) printf 'lint\n' ;;
        docs.bats) printf 'docs\n' ;;
        actionlint.bats) printf 'actionlint\n' ;;
        tofu-fmt.bats) printf 'tofu\n' ;;
        *) printf 'unmapped\n' ;;
    esac
}

@test "register derives the area each suite declares" {
    # register() maps a path to a tag without a subprocess; this holds that
    # table to the `# bats file_tags=` line it replaced.
    bad=''
    while IFS= read -r suite; do
        declared=$(grep -hE '^# bats file_tags=' "$suite" | head -n1 | sed -E 's/.*file_tags=//')
        expected=$(area_of_path "$suite")
        [[ $declared == "$expected" ]] || bad="$bad $suite($declared, not $expected)"
    done < <(suites)
    assert_equal "$bad" ""
}

@test "a suite at any depth maps to its first directory's area" {
    # area_of_path derives a suite's area from its path, so a suite three
    # directories deep must still derive to the tag its `# bats file_tags=`
    # declares. Without this the depth the scan reads is the only thing keeping
    # a deeper suite's tag out of the checks below.
    assert_equal "$(area_of_path tests/core/sub/deeper/deep.bats)" "core"
    assert_equal "$(area_of_path tests/lint.bats)" "lint"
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
