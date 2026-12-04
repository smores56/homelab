#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the GitHub capture (SDLC #1198, #1240).
#
# The tool this drives puts the credential inside the clone URL it hands to git,
# and git writes that URL into .git/config, which is inside a dataset the Restic
# plane ships offsite. Every assertion here is about that path staying closed --
# the shim rewrites the URL git actually persists, askpass is the only thing that
# answers a credential prompt, the journal never carries the token -- and about a
# run that skipped a repository, left a half-made clone or shrank failing instead
# of reporting success.
#
# The tool runs inside the pinned runtime image (SDLC #1240), so the capture is
# driven through the shared podman stub: the fake container answers the version
# read with the image's `cat` and execs the tool stub for everything else, and the
# `-e` flags the driver passes are applied to it the way podman applies them.
load ../helpers

image=example.invalid/smores56/homelab-platform/agent-runtime@sha256:1d3c2b3a4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8
token=ghp_testtoken
shim_src=hosts/server/scripts/github-backup

setup() {
    tmp=$BATS_TEST_TMPDIR
    creds=$tmp/creds
    root=$tmp/archive
    bin=$tmp/bin
    mountinfo=$tmp/mountinfo
    podman_log=$tmp/podman.log
    mkdir -p "$creds" "$root" "$bin"
    printf '%s\n' "$token" >"$creds/github-token"
    printf '1 0 8:1 / %s rw - zfs tank/raw/repo-archive rw\n' "$root" >"$mountinfo"

    # A capture-sized bare repo needs no network: the stub tool makes its mirrors
    # with git itself, the way the real tool does.
    export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
    export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
    export REAL_GIT
    REAL_GIT=$(command -v git)
    export STUB_TOKEN=$token STUB_ARGV=$tmp/argv STUB_PATH=$tmp/path STUB_OUT=$tmp/out
    export STUB_REPOS="alpha beta" STUB_MODE=ok
    export CREDENTIALS_DIRECTORY=$creds
    export REPO_ARCHIVE_ROOT=$root REPO_ARCHIVE_MOUNTINFO=$mountinfo
    # The container's paths are the image's, and the suite points every one of
    # them at a host path: the tool, the version file beside it, the shim dir and
    # the askpass helper are named once, so the whole run is observable.
    export REPO_ARCHIVE_PATH=$bin/github-backup
    export REPO_ARCHIVE_GIT=$REAL_GIT
    export REPO_ARCHIVE_VERSION_FILE=$tmp/version
    export REPO_ARCHIVE_ASKPASS=$repo_root/$shim_src/askpass.sh
    # The image installs git.sh as /usr/libexec/github-backup/git, so the suite
    # gives it the same name in a directory of its own: PATH then resolves a real
    # shim, and the assertion below fails if that name changes.
    export REPO_ARCHIVE_SHIM_DIR=$tmp/shim
    mkdir -p "$tmp/shim"
    ln -s "$repo_root/$shim_src/git.sh" "$tmp/shim/git"

    # The container runs as the account that owns the dataset, which the driver
    # reads from the dataset itself; the suite's root belongs to the user running
    # it, so no number is exported for the driver to trust.

    export REPO_ARCHIVE_IMAGE=$image
    export PODMAN_BIN=$bin/podman PODMAN_LOG=$podman_log
    export PODMAN_STUB_BIN=$bin/container STUB_TOOL=$REPO_ARCHIVE_PATH
    stub_podman "$bin/podman"
    write_container
    write_recorder
    write_tool_stub
    write_stat_stub
    cat >"$bin/setpriv" <<'EOF'
#!/usr/bin/env bash
while (($#)) && [[ $1 == -* ]]; do
    case $1 in --reuid | --regid) shift 2 ;; *) shift ;; esac
done
[[ ${1:-} == -- ]] && shift
exec "$@"
EOF
    chmod 0755 "$bin/setpriv"
    export REPO_ARCHIVE_SETPRIV=$bin/setpriv
}

# The fake container. The driver names two entrypoints -- the image's `cat` for
# the version file, and the tool -- and everything after the image name is the
# argv the container would see, which is what the tool stub asserts.
write_container() {
    cat >"$bin/container" <<'CONTAINER'
#!/usr/bin/env bash
case ${PODMAN_STUB_ENTRYPOINT:-} in
    /bin/cat | */cat) exec cat "$@" ;;
    *) exec "$STUB_TOOL" "$@" ;;
esac
CONTAINER
    chmod 0755 "$bin/container"
}

write_recorder() {
    cat >"$bin/record-git" <<'REC'
#!/usr/bin/env bash
printf '%s\n' "$@" >"$STUB_ARGV"
REC
    chmod 0755 "$bin/record-git"
}

# The stub stands in for python-github-backup: it records its argv and the git it
# resolves, echoes the tokenised URL the real tool logs, and builds the tree the
# real one builds -- repositories/<name>/repository as the mirror, with the API
# surface beside it. STUB_MODE picks the failure the test is about.
write_stat_stub() {
    cat >"$bin/stat" <<'STAT'
#!/usr/bin/env bash
printf '%s\n' "$STUB_STAT"
STAT
    chmod 0755 "$bin/stat"
}

write_tool_stub() {
    cat >"$REPO_ARCHIVE_PATH" <<'TOOL'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$@" >"$STUB_ARGV"
{ printf '%s\n' "$PATH"; command -v git; } >"$STUB_PATH"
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
# --incremental's normal skip, and the three the run must fail on.
[[ $STUB_MODE == incremental ]] && printf "Skipping issue 7 because it wasn't modified\n"
[[ $STUB_MODE == skipresource ]] && printf 'Skipping remaining resources for smores56/alpha\n'
[[ $STUB_MODE == gitfailed ]] && printf 'git returned 128:\n\tfetch --all --force --tags --prune\n'
[[ $STUB_MODE == emptycapture ]] && repos=''
# The tool's own warning when the token belongs to another account: it then reads
# /users/<owner>/repos, which is public-only, and reports success.
[[ $STUB_MODE == wronguser ]] && printf 'Authenticated user is different from user being backed up, thus private repositories cannot be accessed\n'
for name in $repos; do
    dir=$out/repositories/$name
    mkdir -p "$dir/issues"
    if [[ $STUB_MODE == badrepo ]]; then
        mkdir -p "$dir/repository"
        continue
    fi
    work=$STUB_OUT/work-$name
    rm -rf "$work" "$dir/repository"
    git init -q "$work"
    if [[ $STUB_MODE != empty && $name != beta ]]; then
        git -C "$work" commit -q --allow-empty -m capture
    fi
    git clone -q --bare "$work" "$dir/repository" 2>/dev/null
done
TOOL
    chmod 0755 "$REPO_ARCHIVE_PATH"
}

capture() {
    run env REPO_ARCHIVE_PATH="$REPO_ARCHIVE_PATH" REPO_ARCHIVE_GIT="$REPO_ARCHIVE_GIT" \
        REPO_ARCHIVE_VERSION_FILE="$REPO_ARCHIVE_VERSION_FILE" \
        "$repo_root/hosts/server/scripts/repo-archive-capture.sh"
}

@test "the shim strips a classic token from the URL before git sees it" {
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" "$tmp/shim/git" \
        clone --mirror "https://$token:x-oauth-basic@github.com/smores56/alpha.git" "$tmp/mirror"
    assert_success
    assert_equal "$(sed -n 3p "$STUB_ARGV")" "https://github.com/smores56/alpha.git"
    refute grep -qF "$token" "$STUB_ARGV"
}

@test "the shim strips a fine-grained and a token-with-username credential too" {
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" "$tmp/shim/git" \
        remote set-url origin "https://oauth2:$token@github.com/smores56/alpha.git"
    assert_success
    assert_equal "$(sed -n 4p "$STUB_ARGV")" "https://github.com/smores56/alpha.git"
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" "$tmp/shim/git" \
        clone "https://x-access-token:$token@github.com/smores56/alpha.git" "$tmp/m"
    assert_success
    assert_equal "$(sed -n 2p "$STUB_ARGV")" "https://github.com/smores56/alpha.git"
}

@test "the shim leaves a clean URL, an scp-style remote and ordinary arguments alone" {
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" "$tmp/shim/git" \
        --git-dir=/tmp/x rev-parse --git-dir
    assert_success
    assert_equal "$(sed -n 1p "$STUB_ARGV")" "--git-dir=/tmp/x"
    assert_equal "$(sed -n 2p "$STUB_ARGV")" "rev-parse"
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$bin/record-git" "$tmp/shim/git" \
        ls-remote "git@github.com:smores56/alpha.git"
    assert_equal "$(sed -n 2p "$STUB_ARGV")" "git@github.com:smores56/alpha.git"
}

# The tests above prove the argv; this one proves the file. git writes the URL it
# was given into .git/config, so the assertion that matters is on disk.
@test "a tokenised remote added through the shim leaves no token in .git/config" {
    git init -q "$tmp/repo"
    run env PATH="$tmp/shim:$PATH" GIT_REAL="$REAL_GIT" "$tmp/shim/git" -C "$tmp/repo" \
        remote add origin "https://$token:x-oauth-basic@github.com/smores56/alpha.git"
    assert_success
    refute grep -qF "$token" "$tmp/repo/.git/config"
    assert_contains "$(cat "$tmp/repo/.git/config")" "url = https://github.com/smores56/alpha.git"
}

@test "the askpass helper answers a password prompt with the token and a username with the user" {
    run env CREDENTIALS_DIRECTORY="$creds" "$repo_root/$shim_src/askpass.sh" \
        "Password for 'https://github.com': "
    assert_success
    assert_output "$token"
    run env CREDENTIALS_DIRECTORY="$creds" "$repo_root/$shim_src/askpass.sh" \
        "Username for 'https://github.com': "
    assert_output "x-access-token"
}

# The unit names the engine; a capture that fell back to a host binary would run
# the tool the image no longer installs.
@test "the capture refuses to run without the pinned image" {
    REPO_ARCHIVE_IMAGE='' capture
    assert_failure
    assert_contains "$output" "REPO_ARCHIVE_IMAGE is unset"
    [[ ! -s $podman_log ]] || fail "podman ran without an image named"
}

@test "the capture refuses to run when the dataset is not mounted" {
    printf '1 0 8:1 / /elsewhere rw - zfs other rw\n' >"$mountinfo"
    capture
    assert_failure
    assert_contains "$output" "is not a mountpoint"
}

# The boundary of the run is the container, so it is the argv of `podman run`
# that has to hold: a dataset mounted at one path, the credential file at the
# other, and no privilege the capture does not need.
@test "the capture runs its tool in the image, as the dataset's uid, with two mounts" {
    capture
    assert_success
    log=$(grep -F -- "--entrypoint $REPO_ARCHIVE_PATH" "$podman_log")
    assert_contains "$log" "run --rm"
    assert_contains "$log" "--read-only"
    assert_contains "$log" "--security-opt label=disable"
    assert_contains "$log" "--cap-drop=all"
    assert_contains "$log" "--security-opt no-new-privileges"
    assert_contains "$log" "--network host"
    assert_contains "$log" "--user $(id -u):$(id -g)"
    assert_contains "$log" "--tmpfs /tmp:rw,size=1g"
    assert_contains "$log" "--volume $root:$root:rw"
    assert_contains "$log" "--volume $creds/github-token:$creds/github-token:ro"
    # The askpass helper resolves the token inside the container from this
    # directory, which is the token file's own.
    assert_contains "$log" "-e CREDENTIALS_DIRECTORY=$creds"
    assert_contains "$log" "--entrypoint $REPO_ARCHIVE_PATH $image"
    # The credential's path, never its value: the tool reads the file the mount
    # puts at the same path inside.
    refute grep -qF "$token" "$podman_log"
    refute grep -qF "$token" <<<"$output"
}

@test "the image the unit names is the image the tool runs in" {
    REPO_ARCHIVE_IMAGE=example.invalid/other@sha256:deadbeef capture
    assert_success
    assert_contains "$(grep -F -- "--entrypoint $REPO_ARCHIVE_PATH" "$podman_log")" \
        "--entrypoint $REPO_ARCHIVE_PATH example.invalid/other@sha256:deadbeef"
}

# The shim only protects the archive if it is what the tool's git resolves to,
# so the environment the container is given is asserted where it arrives.
@test "the capture makes git resolve to the shim and keeps the token out of its argv" {
    capture
    assert_success
    assert_equal "$(sed -n 2p "$STUB_PATH")" "$tmp/shim/git"
    assert_contains "$(cat "$STUB_PATH")" "$tmp/shim"
    assert_contains "$(cat "$STUB_ARGV")" "file://$creds/github-token"
    refute grep -qF "$token" "$STUB_ARGV"
    refute grep -qF "$token" "$podman_log"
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
    assert_contains "$output" "skipped a resource"
    refute grep -qF "$token" <<<"$output"
}

@test "a skipped wiki does not fail the run" {
    STUB_MODE=skipwiki capture
    assert_success
}

@test "an item --incremental already fetched does not fail the run" {
    STUB_MODE=incremental capture
    assert_success
}

@test "a resource the tool abandoned fails the run" {
    STUB_MODE=skipresource capture
    assert_failure
    assert_contains "$output" "skipped a resource"
}

# The tool prints a failed git command and keeps going, so this line is the only
# trace a fetch that hit the quota leaves.
@test "a git command the tool ignored fails the run" {
    STUB_MODE=gitfailed capture
    assert_failure
    assert_contains "$output" "a git command failed"
}

@test "a capture that found no repositories fails instead of recording an empty archive" {
    STUB_MODE=emptycapture capture
    assert_failure
    assert_contains "$output" "found no repositories"
}

@test "a directory that is not a git repository fails the run" {
    STUB_MODE=badrepo capture
    assert_failure
    assert_contains "$output" "not a git repository"
}

@test "the manifest records a head and a ref count per repository, and none for an empty one" {
    capture
    assert_success
    manifest=$root/github/manifest.json
    [[ -f $manifest ]] || fail "$manifest was not written"
    field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$manifest" "$1"; }
    repo_field() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repos"][sys.argv[2]][sys.argv[3]])' "$manifest" "$1" "$2"; }
    assert_equal "$(field repo_count)" 2
    assert_equal "$(field tool)" "unknown"
    assert_equal "$(repo_field alpha head)" \
        "$(git -C "$root/github/repositories/alpha/repository" rev-parse HEAD)"
    assert_equal "$(repo_field alpha refs)" 1
    assert_equal "$(repo_field beta head)" "None"
    assert_equal "$(repo_field beta refs)" 0
}

# The version file is content of the image, so the manifest asks the image for it
# in a run of its own rather than reading a host copy that no longer exists.
@test "the manifest records the tool version the image writes beside it" {
    printf '0.69.1\n' >"$REPO_ARCHIVE_VERSION_FILE"
    capture
    assert_success
    assert_contains "$(cat "$podman_log")" "--entrypoint /bin/cat $image $REPO_ARCHIVE_VERSION_FILE"
    assert_equal "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["tool"])' "$root/github/manifest.json")" \
        "0.69.1"
}

# The driver runs as root for podman and the mirrors belong to the dataset's
# account, so git refuses them as "dubious ownership" and a real run failed on
# the first mirror it read. The read is the owner's, never an exemption.
@test "the host git reads each mirror as the dataset's account" {
    cat >"$bin/git-logger" <<EOF
#!/usr/bin/env bash
printf '%s %s\\n' "\$(id -u)" "\$*" >>"$tmp/git.log"
exec "$REAL_GIT" "\$@"
EOF
    chmod 0755 "$bin/git-logger"
    export REPO_ARCHIVE_GIT=$bin/git-logger

    capture
    assert_success
    grep -qxF -- "$(id -u) -C $root/github/repositories/alpha/repository rev-parse --git-dir" \
        "$tmp/git.log" || fail "the mirror was not read as the account that owns it"
    assert_contains "$(cat hosts/server/scripts/repo-archive-capture.sh)" \
        '"$setpriv_bin" --reuid="$uid" --regid="$gid" --clear-groups'
}

# The tool cannot tell a broken fetch from an empty repository, so the comparison
# with the last good manifest is the only thing between a silent regression and a
# green unit.
@test "a capture that emptied every repository fails and keeps the previous manifest" {
    capture
    assert_success
    before=$(cat "$root/github/manifest.json")
    STUB_MODE=empty capture
    assert_failure
    assert_contains "$output" "refusing to replace the previous manifest"
    assert_equal "$(cat "$root/github/manifest.json")" "$before"
}

@test "a capture whose repository count fell fails and keeps the previous manifest" {
    capture
    assert_success
    before=$(cat "$root/github/manifest.json")
    # A directory removed between runs is the one way the tree shrinks: the tool
    # never prunes what it captured before.
    rm -rf "$root/github/repositories/beta"
    STUB_REPOS=alpha capture
    assert_failure
    assert_contains "$output" "refusing to replace the previous manifest"
    assert_equal "$(cat "$root/github/manifest.json")" "$before"
}

@test "the first capture has nothing to compare against, succeeds and leaves no partial manifest" {
    capture
    assert_success
    assert_equal "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repo_count"])' "$root/github/manifest.json")" 2
    left=("$root"/github/manifest.json.*)
    [[ ! -e ${left[0]} ]] || fail "a partial manifest survived: ${left[*]}"
}

# The unit is the other half of the contract the script relies on: the credential
# name it reads, the program the extension installs and the image it runs in are
# all names, not paths the script can discover.
@test "the unit runs the installed program and hands it the token as a credential" {
    unit=hosts/server/units/systemd/repo-archive.service
    assert_contains "$(cat "$unit")" "ExecStart=/usr/libexec/repo-archive-capture"
    assert_contains "$(cat "$unit")" "LoadCredential=github-token:/run/homelab/secrets/agent-github-token.yaml"
    assert_contains "$(cat "$unit")" \
        "Environment=REPO_ARCHIVE_IMAGE=ghcr.io/smores56/homelab-platform/agent-runtime:latest"
}

# The capture rides the extension (SDLC #1240): its program and both units are
# payload rows, the image ships neither, and the timer is started by the tmpfiles
# link the image can write for a unit it does not have.
@test "the capture's program and units ride the extension" {
    manifest=hosts/server/sysext/payload.tsv
    assert_contains "$(cat "$manifest")" \
        $'hosts/server/scripts/repo-archive-capture.sh\t/usr/libexec/repo-archive-capture'
    assert_contains "$(cat "$manifest")" \
        $'hosts/server/units/systemd/repo-archive.service\t/usr/lib/systemd/system/repo-archive.service'
    assert_contains "$(cat "$manifest")" \
        $'hosts/server/units/systemd/repo-archive.timer\t/usr/lib/systemd/system/repo-archive.timer'
    assert_contains "$(cat hosts/server/rootfs/etc/tmpfiles.d/homelab.conf)" \
        "L /etc/systemd/system/timers.target.wants/repo-archive.timer - - - - /usr/lib/systemd/system/repo-archive.timer"
    # The boundary check's rule, from this side: a name the image still mentions
    # is a name it still installs, and the extension would then be the copy that
    # wins while /etc points at it. The name is matched as a file: `raw-repo-archive`
    # is the boot contract's dataset, and `zfs-ready@raw-repo-archive.service`
    # names it, not this capture.
    refute grep -qE '(^|[^[:alnum:]_.@-])repo-archive' hosts/server/Containerfile
}

# The failure that reached the host: the mount table lists a dataset whether or
# not this account can reach it, so a unit running as the wrong one got as far as
# the first write. The guard names the cause instead of the symptom.
@test "the capture refuses a dataset its owner cannot write" {
    chmod 0555 "$root"
    capture
    assert_failure
    assert_contains "$output" "is not writable by its owner"
    chmod 0755 "$root"
}

# Running as the dataset's owner means root is never the answer: root owns the
# mount only when something else went wrong, and every write would then leave the
# dataset root-owned.
@test "the capture refuses a dataset owned by root" {
    export REPO_ARCHIVE_STAT=$bin/stat STUB_STAT='0 0 750'
    capture
    assert_failure
    assert_contains "$output" "is owned by root"
}

# Rootful podman cannot start from a user service, so the unit runs as no user at
# all and the container carries the uid instead. That uid is the dataset's owner,
# read from the dataset root: the storage table names it (raw/repo-archive is
# smores:smores) and init-zpool applies that to the mount, so naming it a second
# time is the drift that shipped -- uid 1000 is the base image's `core`, not the
# account Ignition creates.
@test "the capture derives its account from the dataset and names none of its own" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for raw/repo-archive)" "smores:smores"
    unit=hosts/server/units/systemd/repo-archive.service
    script=hosts/server/scripts/repo-archive-capture.sh
    refute grep -qE '^(User|Group)=' "$unit"
    refute grep -qE '1000|--user' "$unit"
    refute grep -qE 'REPO_ARCHIVE_(UID|GID)' "$script"
    assert_contains "$(cat "$unit")" "RuntimeDirectory=repo-archive"
    assert_contains "$(cat "$unit")" \
        "Environment=REPO_ARCHIVE_TOKEN_FILE=%t/repo-archive/github-token"
    # The driver reads the owner out of the dataset and runs the container as it.
    assert_contains "$(cat "$script")" 'root_uid'
}

@test "the capture runs the container as the dataset's owner" {
    export REPO_ARCHIVE_STAT=$bin/stat STUB_STAT='4242 4343 750'
    capture
    assert_success
    assert_contains "$(grep -F -- "--entrypoint $REPO_ARCHIVE_PATH" "$podman_log")" \
        "--user 4242:4343"
}

# The credential handoff is the other half: `/run/credentials/<unit>/` is mounted
# read-only on this host, so `chown` of the copy there failed the unit with
# `Read-only file system` (2026-12-03, extension af338d0a). The driver writes the
# copy the unit names, as the account it derived, before the container mounts it.
@test "the capture writes the unit's credential copy as the dataset's owner" {
    run_dir=$tmp/run
    install -d -m 0711 "$run_dir"
    export REPO_ARCHIVE_TOKEN_FILE=$run_dir/github-token
    capture
    assert_success
    [[ -f $run_dir/github-token ]] || fail "the credential copy was not written"
    assert_equal "$(stat -c '%a' "$run_dir/github-token")" 400
    assert_equal "$(cat "$run_dir/github-token")" "$token"
    assert_contains "$(grep -F -- "--entrypoint $REPO_ARCHIVE_PATH" "$podman_log")" \
        "--volume $run_dir/github-token:$run_dir/github-token:ro"
}

# The token the unit copied out of the read-only credential store is the one that
# has to reach the container, at the path it names, with the credential directory
# the askpass helper resolves it from.
@test "a token the unit copied out of the credential store is the one mounted" {
    local hand=$tmp/hand
    install -d -m 0711 "$hand"
    install -m 0400 "$creds/github-token" "$hand/github-token"
    export REPO_ARCHIVE_TOKEN_FILE=$hand/github-token

    capture
    assert_success
    log=$(grep -F -- "--entrypoint $REPO_ARCHIVE_PATH" "$podman_log")
    assert_contains "$log" "--volume $hand/github-token:$hand/github-token:ro"
    assert_contains "$log" "-e CREDENTIALS_DIRECTORY=$hand"
    assert_contains "$(cat "$STUB_ARGV")" "file://$hand/github-token"
    refute grep -qF "$token" "$podman_log"
}

# A capture of the public half of an account is not a backup, and the tool reports
# it as success after one warning line.
@test "a token that belongs to another account fails the run" {
    STUB_MODE=wronguser capture
    assert_failure
    assert_contains "$output" "private repositories were not captured"
}

# -t is the classic form; a github_pat_ value sent that way is read as somebody
# else's credential, which is how a public-only capture started.
@test "a fine-grained token is passed with its own flag" {
    printf '%s\n' "github_pat_testtoken" >"$creds/github-token"
    capture
    assert_success
    grep -qx -- "--token-fine" "$STUB_ARGV" || fail "a github_pat_ token did not use --token-fine"
    if grep -qx -- "--token" "$STUB_ARGV"; then fail "a github_pat_ token was also passed as --token"; fi
    refute grep -qF "github_pat_testtoken" "$STUB_ARGV"
}

@test "a classic token keeps the classic flag" {
    capture
    assert_success
    grep -qx -- "--token" "$STUB_ARGV" || fail "a classic token did not use --token"
    if grep -qx -- "--token-fine" "$STUB_ARGV"; then fail "a classic token was passed as --token-fine"; fi
}
