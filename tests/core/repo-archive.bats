#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the GitHub capture (SDLC #1198, T2).
#
# The tool this drives puts the PAT inside the clone URL it hands to git, and git
# writes that URL into .git/config, which is inside a dataset the Restic plane
# ships offsite. Every assertion here is about that path staying closed: the shim
# rewrites the URL, the askpass helper is the only thing that answers a credential
# prompt, the journal never carries the token, and a run that silently skipped a
# repository or left a half-made clone fails instead of reporting success.
load ../helpers

token=ghp_testtoken
shim_dir=hosts/server/scripts/github-backup

setup() {
    tmp=$BATS_TEST_TMPDIR
    creds=$tmp/creds
    root=$tmp/archive
    bin=$tmp/bin
    mountinfo=$tmp/mountinfo
    mkdir -p "$creds" "$root" "$bin"
    printf '%s\n' "$token" >"$creds/github-token"
    printf '1 0 8:1 / %s rw - zfs smortress/raw/repo-archive rw\n' "$root" >"$mountinfo"

    # A capture-sized bare repo needs no network: the stub tool makes its clones
    # with git itself, exactly as the real tool does.
    export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
    export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
    export REAL_GIT
    REAL_GIT=$(command -v git)
    export STUB_TOKEN=$token STUB_ARGV=$tmp/argv STUB_PATH=$tmp/path STUB_OUT=$tmp/out
    export STUB_REPOS="alpha beta" STUB_MODE=ok
    export CREDENTIALS_DIRECTORY=$creds
    export REPO_ARCHIVE_ROOT=$root REPO_ARCHIVE_MOUNTINFO=$mountinfo
    export REPO_ARCHIVE_PATH=$bin/github-backup
    export REPO_ARCHIVE_GIT=$REAL_GIT
    export REPO_ARCHIVE_ASKPASS=$repo_root/$shim_dir/askpass.sh
    # The image installs git.sh as /usr/libexec/github-backup/git; the suite gives
    # it the same name in a directory of its own, so PATH resolves a real shim.
    export REPO_ARCHIVE_SHIM_DIR=$tmp/shim
    mkdir -p "$tmp/shim"
    ln -s "$repo_root/$shim_dir/git.sh" "$tmp/shim/git"
    write_recorder
    write_tool_stub
}

write_recorder() {
    cat >"$bin/record-git" <<'REC'
#!/usr/bin/env bash
printf '%s\n' "$@" >"$STUB_ARGV"
REC
    chmod 0755 "$bin/record-git"
}

# The stub stands in for python-github-backup: it records its argv and PATH, echoes
# the tokenised URL the real tool logs, and builds the tree the real one builds.
# STUB_MODE picks the failure the test is about.
write_tool_stub() {
    cat >"$REPO_ARCHIVE_PATH" <<'TOOL'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$@" >"$STUB_ARGV"
printf '%s\n' "$PATH" >"$STUB_PATH"
out=.
while (($#)); do
    case $1 in -o | --output-directory) out=$2; shift 2 ;; *) shift ;; esac
done
printf 'Updating alpha from https://%s:x-oauth-basic@github.com/smores56/alpha.git\n' "$STUB_TOKEN"
repos=$STUB_REPOS
if [[ $STUB_MODE == skip ]]; then
    repos=alpha
    printf 'Skipping beta (repository not accessible - may be empty, private, or credentials invalid)\n'
fi
[[ $STUB_MODE == skipwiki ]] && printf 'Skipping alpha wiki (wiki is enabled but has no content)\n'
mkdir -p "$out/repositories"
for name in $repos; do
    dir=$out/repositories/$name
    if [[ $STUB_MODE == badrepo ]]; then
        mkdir -p "$dir"
        continue
    fi
    work=$STUB_OUT/work-$name
    git init -q "$work"
    [[ $name == beta ]] || git -C "$work" commit -q --allow-empty -m capture
    git clone -q --bare "$work" "$dir"
done
TOOL
    chmod 0755 "$REPO_ARCHIVE_PATH"
}

capture() {
    run env REPO_ARCHIVE_PATH="$REPO_ARCHIVE_PATH" REPO_ARCHIVE_GIT="$REPO_ARCHIVE_GIT" \
        "$repo_root/hosts/server/scripts/repo-archive-capture.sh"
}

@test "the shim rewrites a tokenised clone URL before git sees it" {
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" \
        "$repo_root/$shim_dir/git.sh" clone --mirror \
        "https://$token:x-oauth-basic@github.com/smores56/alpha.git" "$tmp/mirror"
    assert_success
    assert_equal "$(sed -n 3p "$STUB_ARGV")" "https://github.com/smores56/alpha.git"
    refute grep -qF "$token" "$STUB_ARGV"
}

@test "the shim passes ordinary arguments through unchanged" {
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" \
        "$repo_root/$shim_dir/git.sh" --git-dir=/tmp/x rev-parse --git-dir
    assert_success
    assert_equal "$(sed -n 1p "$STUB_ARGV")" "--git-dir=/tmp/x"
    assert_equal "$(sed -n 2p "$STUB_ARGV")" "rev-parse"
}

@test "the askpass helper answers a password prompt with the token and a username with the user" {
    run env CREDENTIALS_DIRECTORY="$creds" "$repo_root/$shim_dir/askpass.sh" \
        "Password for 'https://github.com': "
    assert_success
    assert_output "$token"
    run env CREDENTIALS_DIRECTORY="$creds" "$repo_root/$shim_dir/askpass.sh" \
        "Username for 'https://github.com': "
    assert_output "x-access-token"
}

@test "the capture refuses to run when the dataset is not mounted" {
    printf '1 0 8:1 / /elsewhere rw - zfs other rw\n' >"$mountinfo"
    capture
    assert_failure
    assert_contains "$output" "is not a mountpoint"
}

@test "the capture puts the shim in the tool's path and the token nowhere in its argv" {
    capture
    assert_success
    assert_contains "$(cat "$STUB_PATH")" "$tmp/shim"
    refute grep -qF "$token" "$STUB_ARGV"
    assert_contains "$(cat "$STUB_ARGV")" "file://$creds/github-token"
}

@test "the capture asks for the full surface as mirrors" {
    capture
    assert_success
    argv=$(cat "$STUB_ARGV")
    for flag in -P -F --repositories --bare --lfs --gists --wikis --issues --issue-comments \
        --pulls --pull-comments --releases --discussions --incremental; do
        assert_contains "$argv" "$flag"
    done
}

@test "the capture redacts the token the tool logs" {
    capture
    assert_success
    assert_contains "$output" "<redacted>"
    refute grep -qF "$token" <<<"$output"
}

@test "a repository the tool skipped fails the run" {
    STUB_MODE=skip capture
    assert_failure
    assert_contains "$output" "skipped a repository"
    refute grep -qF "$token" <<<"$output"
}

@test "a skipped wiki does not fail the run" {
    STUB_MODE=skipwiki capture
    assert_success
}

@test "a directory that is not a git repository fails the run" {
    STUB_MODE=badrepo capture
    assert_failure
    assert_contains "$output" "not a git repository"
}

@test "the manifest records a head per repository and none for an empty one" {
    capture
    assert_success
    manifest=$root/github/manifest.json
    [[ -f $manifest ]] || fail "$manifest was not written"
    field() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d[sys.argv[2]])' "$manifest" "$1"; }
    assert_equal "$(field repo_count)" 2
    assert_equal "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repos"]["alpha"]["head"])' "$manifest")" \
        "$(git -C "$root/github/repositories/alpha" rev-parse HEAD)"
    assert_equal "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repos"]["beta"]["head"])' "$manifest")" \
        "None"
    assert_equal "$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["captured_at"]))' "$manifest")" 20
}

@test "the manifest is written whole, so a reader never sees a partial one" {
    capture
    assert_success
    left=("$root"/github/manifest.json.*)
    [[ ! -e ${left[0]} ]] || fail "a partial manifest survived: ${left[*]}"
}
