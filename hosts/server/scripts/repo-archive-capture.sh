#!/usr/bin/env bash
# Capture the GitHub account into the repo-archive dataset (SDLC #1198, #1240).
#
# python-github-backup does the capture, and it runs inside the pinned runtime
# image rather than here (SDLC #1240): the tool, its wheel, git-lfs and the git
# shim that keeps the token out of .git/config are content of `agent-runtime`.
# This script owns what the tool does not: the dataset must be a real mount, the
# PAT must stay out of git's configuration and out of every argv, and a green
# exit is not a capture -- the tool exits 0 when a clone fails and only logs the
# repository it skipped.
#
# The tool's tree under -o is repositories/<name>/ with the bare mirror in
# repository/ and the API surface (issues/, pulls/, releases/, wiki/) beside it.
set -euo pipefail

root=${REPO_ARCHIVE_ROOT:-/var/srv/repo-archive}
# The raw root is the mount after T4; the archive is a directory inside it.
raw_root=${REPO_ARCHIVE_RAW_ROOT:-/var/srv}
out=$root/github
manifest=$out/manifest.json
mountinfo=${REPO_ARCHIVE_MOUNTINFO:-/proc/self/mountinfo}
owner=${GITHUB_OWNER:-smores56}

# The engine is the pinned runtime image, named by the unit. A capture with no
# image fails instead of falling back to a host binary the image no longer
# installs.
image=${REPO_ARCHIVE_IMAGE:-}
podman_bin=${PODMAN_BIN:-podman}
setpriv_bin=${REPO_ARCHIVE_SETPRIV:-setpriv}

# The container runs as the account that owns the dataset, read from the dataset
# root below. The unit itself is root -- a rootful podman cannot start from a user
# service, and a rootless one would need a subuid range and a runtime directory
# this image does not ship -- so the account travels with the container, and every
# write under the dataset happens as its owner rather than as root. The storage
# table names that account (raw/repo-archive is smores:smores) and init-zpool
# applies it to the mount; a second name here is the copy that drifts.

# Paths inside the container: the image installs the tool, its version file and
# the git shim under /usr/libexec/github-backup. The shim directory is what PATH
# resolves first, so no clone hands a tokenised URL to a git that would persist
# it; every one of these is overridable because the suite drives this code a
# host path at a time.
tool=${REPO_ARCHIVE_PATH:-/usr/libexec/github-backup/github-backup}
version_file=${REPO_ARCHIVE_VERSION_FILE:-/usr/libexec/github-backup/version}
shim_dir=${REPO_ARCHIVE_SHIM_DIR:-/usr/libexec/github-backup}
git_bin=${REPO_ARCHIVE_GIT:-/usr/bin/git}

# The host's git reading a mirror the capture wrote, as the account that owns
# it: this driver is root for podman, and git treats another account's
# repository as dubious ownership and refuses it. Dropping to the owner is the
# answer rather than an exemption -- the mirror is theirs, and an operator who
# runs this program as that account (the drills do) keeps the same path.
git_read() { # <dir> <arguments...>
  local dir=$1
  shift
  if ((EUID == uid)); then
    "$git_bin" -C "$dir" "$@"
  else
    "$setpriv_bin" --reuid="$uid" --regid="$gid" --clear-groups -- "$git_bin" -C "$dir" "$@"
  fi
}
askpass=${REPO_ARCHIVE_ASKPASS:-/usr/libexec/github-backup/askpass}
stat_bin=${REPO_ARCHIVE_STAT:-stat}
container_path=$shim_dir:${REPO_ARCHIVE_CONTAINER_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}

# The credential systemd hands the unit, at the only path the unit can name it:
# that directory is mounted read-only, so the copy inside it cannot be chowned to
# the container's account (2026-12-03, extension af338d0a). A unit that needs the
# other account names a copy in a runtime directory it owns, and this driver
# writes it below, as that account.
cred_file=${CREDENTIALS_DIRECTORY:-}/github-token
token_file=${REPO_ARCHIVE_TOKEN_FILE:-$cred_file}
# The container finds the token as $CREDENTIALS_DIRECTORY/github-token, which is
# how the askpass helper reads it, so the directory it is handed is this file's.
token_dir=$(dirname -- "$token_file")

# A path this root driver creates inside the dataset belongs to the account that
# owns it: a root 0700 directory is one the container's uid cannot enter, and a
# root 0600 manifest is one the owner cannot read. Unprivileged, there is no
# other account to hand it to.
hand_to_owner() { # <path>
  ((EUID != 0)) || chown "$uid:$gid" -- "$1"
}

# Whether that account may write the dataset is the owner's write bit, and the
# answer is read rather than asked: the driver is root, and root's own `test -w`
# passes on any account's dataset.
# Exact field-5 match, like zfs-ready: a directory that merely exists at the
# mountpoint is how the archive would be written into the root filesystem while
# the dataset is unmounted, and Restic would then back up the wrong tree.
is_mountpoint() {
  [[ -r $mountinfo ]] || return 1
  awk -v p="$1" '$5 == p { found = 1 } END { exit !found }' "$mountinfo"
}

if [[ -z $image ]]; then
  echo "repo-archive-capture: REPO_ARCHIVE_IMAGE is unset; the unit must name the pinned runtime image the capture runs in" >&2
  exit 1
fi
if ! command -v "$podman_bin" >/dev/null 2>&1; then
  echo "repo-archive-capture: $podman_bin is not installed; the capture runs its tool in the pinned image" >&2
  exit 1
fi

# Before T4 the archive is its own dataset mount; after it the group is a
# directory inside the raw root and that root is the mount that keeps the write
# off the root filesystem.
if ! is_mountpoint "$root" &&
  ! { [[ $root == "$raw_root"/* ]] && is_mountpoint "$raw_root"; }; then
  echo "repo-archive-capture: $root is not a mountpoint and $raw_root is not a mountpoint; refusing to capture into the root filesystem" >&2
  exit 1
fi
if ! read -r root_uid root_gid root_mode < <("$stat_bin" -c '%u %g %a' -- "$root") ||
  [[ -z ${root_mode:-} ]]; then
  echo "repo-archive-capture: cannot read the ownership of $root" >&2
  exit 1
fi
# A mount entry says the kernel has the dataset mounted, not that the capture may
# use it, and the account that may use it is the dataset's owner. Root is refused
# because a root-owned dataset means something upstream went wrong, and running as
# root would leave every write under it root-owned.
if ((root_uid == 0)); then
  echo "repo-archive-capture: $root is owned by root; the capture runs as the dataset's owner and nothing under it may be root's" >&2
  exit 1
fi
uid=$root_uid
gid=$root_gid
if ! ((8#$root_mode & 0200)); then
  echo "repo-archive-capture: $root is not writable by its owner uid $uid, the account the capture runs as" >&2
  exit 1
fi

# The copy the unit names is written here so it is owned by the account that will
# read it: the credential's own directory is read-only and cannot be chowned.
if [[ $token_file != "$cred_file" ]]; then
  install -m 0400 -o "$uid" -g "$gid" -- "$cred_file" "$token_file"
fi
if [[ ! -r $token_file ]]; then
  echo "repo-archive-capture: $token_file is unreadable; the unit's LoadCredential did not run" >&2
  exit 1
fi
IFS= read -r token <"$token_file" || true
if [[ -z ${token:-} ]]; then
  echo "repo-archive-capture: $token_file is empty" >&2
  exit 1
fi

install -d -m 0700 "$out/repositories"
hand_to_owner "$out/repositories"

# The container, and the boundary the run has: a read-only root, no capabilities,
# no new privileges, and two mounts -- the dataset read-write at the same path,
# so the tool's -o and every git it spawns name one tree, and the credential file
# read-only, which is what file://$token_file resolves to inside. `label=disable`
# is deliberate, as in the Restic plane: the dataset holds every file of every
# repository, and giving the container a label of its own would relabel all of
# them on every run. The network is the host's because github.com is the one
# endpoint and the image cannot write its own resolver under a read-only root.
#
# Nothing here is inherited from the host: PATH puts the image's shim first, no
# global or system git config exists for a helper to come from, askpass is the
# only thing that answers a credential prompt, and the tool's argv never carries
# the token.
# shellcheck disable=SC2054  # the comma in --tmpfs is podman's own flag syntax
container=(
  run --rm
  --pull=always
  --read-only
  --security-opt label=disable
  --cap-drop=all
  --security-opt no-new-privileges
  --network host
  --user "$uid:$gid"
  --tmpfs /tmp:rw,size=1g
  --volume "$root:$root:rw"
  --volume "$token_file:$token_file:ro"
  -e CREDENTIALS_DIRECTORY="$token_dir"
  # The image has no passwd entry for the uid it runs as, and a read-only root
  # leaves /tmp as the only place a cache (git-lfs's, python's) can go.
  -e HOME=/tmp
  -e PATH="$container_path"
  -e GIT_REAL="$git_bin"
  -e GIT_ASKPASS="$askpass"
  -e GIT_TERMINAL_PROMPT=0
  -e GIT_CONFIG_GLOBAL=/dev/null
  -e GIT_CONFIG_SYSTEM=/dev/null
)

# The tool's version is content of the image now, so it is read from inside it:
# one short run of the same pin with no mount and no network. A capture the
# manifest cannot name the tool for is still a capture, so a missing answer is
# recorded as unknown rather than failing the run.
tool_version=unknown
if pinned=$("$podman_bin" run --rm --pull=always --read-only --security-opt label=disable \
  --cap-drop=all --security-opt no-new-privileges --network none \
  --entrypoint /bin/cat "$image" "$version_file" 2>/dev/null) &&
  [[ -n $pinned ]]; then
  tool_version=$pinned
fi

# The tool logs the tokenised clone URL when a git call fails, and the journal is
# not where a PAT belongs. Masked by value rather than trusted not to appear.
redact() {
  local secret=$1 line
  while IFS= read -r line; do
    printf '%s\n' "${line//"$secret"/<redacted>}"
  done
}

log=$(mktemp)
trap 'rm -f "$log"' EXIT

# A fine-grained token has its own flag: the tool sends `-t` as classic basic auth
# and `-f` as a bearer token, and a github_pat_ value sent the wrong way is a
# credential the API reads as somebody else's.
token_flag=--token
[[ $token == github_pat_* ]] && token_flag=--token-fine

# Both flags take a file URI, so the token reaches the tool from the credential
# copy and never from this argv. --bare makes each clone a mirror, which is what a
# restore wants. --incremental narrows only the issue and PR fetch, keeping a
# weekly run inside the API budget. The tool excludes forks unless asked, and this
# asks. -P is what makes the token's identity matter: see the guard below.
if ! "$podman_bin" "${container[@]}" --entrypoint "$tool" "$image" \
  "$owner" \
  -o "$out" "$token_flag" "file://$token_file" -P -F \
  --repositories --bare --lfs \
  --issues --issue-comments --pulls --pull-comments \
  --releases --wikis --gists --discussions \
  --incremental 2>&1 | redact "$token" | tee "$log"; then
  echo "repo-archive-capture: $tool failed; the archive may be incomplete" >&2
  exit 1
fi

# The tool reads /users/<owner>/repos -- public only -- unless the token's own
# login is the owner, because only /user/repos carries private ones. It says so
# once, in a warning, and then captures a public-only archive that looks complete:
# the repositories with no other copy are exactly the ones it leaves out.
if grep -qF 'Authenticated user is different from user being backed up' "$log"; then
  echo "repo-archive-capture: the token is not $owner's, so private repositories were not captured; use a token owned by $owner" >&2
  exit 1
fi

# One skip is normal: a wiki enabled with no content. Any other means something is
# missing from an archive that reports success: a repository it cannot reach, a
# resource set it abandons. Two skips are normal -- a wiki with no content,
# and an item --incremental already fetched -- and every other one means the archive
# is missing something the run reports as captured.
skipped=$(grep -E '^Skipping ' "$log" | grep -vE 'wiki|wasn.t modified' || true)
if [[ -n $skipped ]]; then
  echo "repo-archive-capture: the tool skipped a resource; the archive is missing it:" >&2
  printf '%s\n' "$skipped" >&2
  exit 1
fi

# A failed git command is the one failure the tool leaves no other trace of: it
# prints the command and its exit code and keeps going. A fetch that hit the
# dataset's quota or lost the connection leaves a valid repository whose head
# simply stopped moving, so every such line fails the run.
if grep -qE '^git returned [1-9]' "$log"; then
  echo "repo-archive-capture: a git command failed during the capture:" >&2
  grep -E '^git returned [1-9]' "$log" >&2
  exit 1
fi

# A failed clone also leaves a directory, and the tool reports that as success
# too, so every mirror is asked whether git agrees it is one. This is the host's
# git, not the container's: the check reads the mounted tree after the run and
# writes nothing to it.
for dir in "$out"/repositories/*/repository; do
  [[ -d $dir ]] || continue
  if ! git_read "$dir" rev-parse --git-dir >/dev/null 2>&1; then
    echo "repo-archive-capture: $dir is not a git repository; a clone did not finish" >&2
    exit 1
  fi
done

# An empty repository has no head and is not a failure. The ref count is what
# separates it from a fetch that broke, for the drill and for the comparison
# below.
count=0
entries=''
for dir in "$out"/repositories/*/repository; do
  [[ -d $dir ]] || continue
  name=$(basename -- "$(dirname -- "$dir")")
  if head=$(git_read "$dir" rev-parse --verify -q HEAD 2>/dev/null); then
    value="\"$head\""
  else
    value=null
  fi
  refs=$(git_read "$dir" for-each-ref 2>/dev/null | wc -l)
  count=$((count + 1))
  [[ -n $entries ]] && entries+=','
  entries+=$'\n'"    \"$name\": {\"head\": $value, \"refs\": $refs}"
done

# A capture that found nothing did not capture: the account always has
# repositories, so a zero count means the token lost its scope or every clone
# failed, and a manifest saying so would be a green record of an empty archive.
if ((count == 0)); then
  echo "repo-archive-capture: the capture found no repositories; refusing to record it" >&2
  exit 1
fi

tmp_manifest=$(mktemp "$manifest.XXXXXX")
trap 'rm -f "$log" "$tmp_manifest"' EXIT
{
  printf '{\n'
  printf '  "schema_version": 1,\n'
  printf '  "captured_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '  "tool": "%s",\n' "$tool_version"
  printf '  "repo_count": %d,\n' "$count"
  if [[ -n $entries ]]; then
    printf '  "repos": {%s\n  }\n}\n' "$entries"
  else
    printf '  "repos": {}\n}\n'
  fi
} >"$tmp_manifest"

# The tool cannot tell a broken fetch from an empty repository, and a repository
# deleted upstream simply stops appearing. Both look like a healthy run, so the
# new manifest is compared against the last one before it replaces it: a
# repository that had a head and now has none, or a count that fell, is a
# failure that keeps yesterday's manifest as the record of the last good capture.
if ! python3 - "$manifest" "$tmp_manifest" <<'PY'
import json, sys

previous, current = sys.argv[1], sys.argv[2]
try:
    with open(previous, encoding="utf-8") as handle:
        old = json.load(handle)
except FileNotFoundError:
    sys.exit(0)
except (OSError, ValueError) as error:
    print(f"the previous manifest is unreadable: {error}")
    sys.exit(1)
with open(current, encoding="utf-8") as handle:
    new = json.load(handle)

old_repos, new_repos = old.get("repos", {}), new.get("repos", {})
if len(new_repos) < len(old_repos):
    print(f"the repository count fell from {len(old_repos)} to {len(new_repos)}")
    sys.exit(1)
for name, entry in sorted(old_repos.items()):
    if entry.get("head") and not new_repos.get(name, {}).get("head"):
        print(f"{name} had a head and now has none")
        sys.exit(1)
PY
then
  echo "repo-archive-capture: refusing to replace the previous manifest; it records the last good capture" >&2
  exit 1
fi

hand_to_owner "$tmp_manifest"
mv -f "$tmp_manifest" "$manifest"
rm -f "$log"
trap - EXIT
echo "repo-archive-capture: captured $count repositories into $out"
