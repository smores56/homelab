#!/usr/bin/env bash
# Capture the GitHub account into the `github` dataset (SDLC #1198, #1240).
#
# python-github-backup does the capture, and it runs inside the pinned tiny
# github-capture image rather than here (SDLC #1240): the tool, its wheel,
# git-lfs and the git shim that keeps the token out of .git/config are content
# of that image.
# This script owns what the tool does not: the dataset must be a real mount, the
# PAT must stay out of git's configuration and out of every argv, and a green
# exit is not a capture -- the tool exits 0 when a clone fails and only logs the
# repository it skipped.
#
# The tool's tree under -o is repositories/<name>/ with the bare mirror in
# repository/ and the API surface (issues/, pulls/, releases/, wiki/) beside it.
set -euo pipefail

root=${GITHUB_CAPTURE_ROOT:-/var/srv/github}
# The raw root is the mount after T4; the archive is a directory inside it.
raw_root=${GITHUB_CAPTURE_RAW_ROOT:-/var/srv}
out=$root/github
manifest=$out/manifest.json
mountinfo=${GITHUB_CAPTURE_MOUNTINFO:-/proc/self/mountinfo}
owner=${GITHUB_OWNER:-smores56}

# The engine is the pinned github-capture image, named by the unit. A capture
# with no image fails instead of falling back to a host binary the image no
# longer installs.
image=${GITHUB_CAPTURE_IMAGE:-}
podman_bin=${PODMAN_BIN:-podman}

# The container runs as the account that owns the dataset, read from the dataset
# root below. The unit itself is root -- a rootful podman cannot start from a user
# service, and a rootless one would need a subuid range and a runtime directory
# this image does not ship -- so the account travels with the container, and every
# write under the dataset happens as its owner rather than as root. The storage
# table names that account (raw/github is smores:smores) and init-zpool
# applies it to the mount; a second name here is the copy that drifts.

# Paths inside the container: the image installs the tool, its version file and
# the git shim under /usr/libexec/github-backup. The shim directory is what PATH
# resolves first, so no clone hands a tokenised URL to a git that would persist
# it; every one of these is overridable because the suite drives this code a
# host path at a time.
tool=${GITHUB_CAPTURE_PATH:-/usr/libexec/github-backup/github-backup}
version_file=${GITHUB_CAPTURE_VERSION_FILE:-/usr/libexec/github-backup/version}
shim_dir=${GITHUB_CAPTURE_SHIM_DIR:-/usr/libexec/github-backup}
askpass=${GITHUB_CAPTURE_ASKPASS:-/usr/libexec/github-backup/askpass}
stat_bin=${GITHUB_CAPTURE_STAT:-stat}
container_path=$shim_dir:${GITHUB_CAPTURE_CONTAINER_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}

# The token is a Podman secret Materia installs from the component vault. It is
# read here through `podman secret inspect --showsecret`, whose argv names only
# the secret, never the value; the inner container mounts the same secret at the
# path the askpass helper reads from $CREDENTIALS_DIRECTORY/github-token.
github_token_secret=${GITHUB_CAPTURE_SECRET:-materia-host-jobs-github-token}
token_dir=/run/secrets
token_file=$token_dir/github-token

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
  echo "github-capture: GITHUB_CAPTURE_IMAGE is unset; the unit must name the pinned runtime image the capture runs in" >&2
  exit 1
fi
if ! command -v "$podman_bin" >/dev/null 2>&1; then
  echo "github-capture: $podman_bin is not installed; the capture runs its tool in the pinned image" >&2
  exit 1
fi

# Before T4 the archive is its own dataset mount; after it the group is a
# directory inside the raw root and that root is the mount that keeps the write
# off the root filesystem.
if ! is_mountpoint "$root" &&
  ! { [[ $root == "$raw_root"/* ]] && is_mountpoint "$raw_root"; }; then
  echo "github-capture: $root is not a mountpoint and $raw_root is not a mountpoint; refusing to capture into the root filesystem" >&2
  exit 1
fi
if ! read -r root_uid root_gid root_mode < <("$stat_bin" -c '%u %g %a' -- "$root") ||
  [[ -z ${root_mode:-} ]]; then
  echo "github-capture: cannot read the ownership of $root" >&2
  exit 1
fi
# A mount entry says the kernel has the dataset mounted, not that the capture may
# use it, and the account that may use it is the dataset's owner. Root is refused
# because a root-owned dataset means something upstream went wrong, and running as
# root would leave every write under it root-owned.
if ((root_uid == 0)); then
  echo "github-capture: $root is owned by root; the capture runs as the dataset's owner and nothing under it may be root's" >&2
  exit 1
fi
uid=$root_uid
gid=$root_gid
if ! ((8#$root_mode & 0200)); then
  echo "github-capture: $root is not writable by its owner uid $uid, the account the capture runs as" >&2
  exit 1
fi

# The secret value is read only for redaction and choosing the token flag; it is
# never passed in argv or written to the archive.
if ! token=$("$podman_bin" secret inspect --showsecret --format '{{.SecretData}}' "$github_token_secret" 2>/dev/null); then
  echo "github-capture: Podman secret $github_token_secret is missing or unreadable; Materia did not install it" >&2
  exit 1
fi
if [[ -z ${token:-} ]]; then
  echo "github-capture: Podman secret $github_token_secret is empty" >&2
  exit 1
fi

install -d -m 0700 "$out/repositories"
hand_to_owner "$out/repositories"

# The container, and the boundary the run has: a read-only root, no capabilities,
# no new privileges, and the dataset read-write at the same path, so the tool's -o and every git it
# spawns name one tree, plus the token as a Podman secret mounted at $token_file,
# which is what file://$token_file resolves to inside. `label=disable`
# is deliberate, as in the backup services: the dataset holds every file of every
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
  --tmpfs /run/secrets:rw,nosuid,nodev,mode=0755
  --volume "$root:$root:rw"
  --secret "$github_token_secret,type=mount,target=$token_file,uid=$uid,gid=$gid,mode=0400"
  -e CREDENTIALS_DIRECTORY="$token_dir"
  # The image has no passwd entry for the uid it runs as, and a read-only root
  # leaves /tmp as the only place a cache (git-lfs's, python's) can go.
  -e HOME=/tmp
  -e PATH="$container_path"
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
  echo "github-capture: $tool failed; the archive may be incomplete" >&2
  exit 1
fi

# The tool reads /users/<owner>/repos -- public only -- unless the token's own
# login is the owner, because only /user/repos carries private ones. It says so
# once, in a warning, and then captures a public-only archive that looks complete:
# the repositories with no other copy are exactly the ones it leaves out.
if grep -qF 'Authenticated user is different from user being backed up' "$log"; then
  echo "github-capture: the token is not $owner's, so private repositories were not captured; use a token owned by $owner" >&2
  exit 1
fi

# One skip is normal: a wiki enabled with no content. Any other means something is
# missing from an archive that reports success: a repository it cannot reach, a
# resource set it abandons. Two skips are normal -- a wiki with no content,
# and an item --incremental already fetched -- and every other one means the archive
# is missing something the run reports as captured.
skipped=$(grep -E '^Skipping ' "$log" | grep -vE 'wiki|wasn.t modified' || true)
if [[ -n $skipped ]]; then
  echo "github-capture: the tool skipped a resource; the archive is missing it:" >&2
  printf '%s\n' "$skipped" >&2
  exit 1
fi

# A failed git command is the one failure the tool leaves no other trace of: it
# prints the command and its exit code and keeps going. A fetch that hit the
# dataset's quota or lost the connection leaves a valid repository whose head
# simply stopped moving, so every such line fails the run.
if grep -qE '^git returned [1-9]' "$log"; then
  echo "github-capture: a git command failed during the capture:" >&2
  grep -E '^git returned [1-9]' "$log" >&2
  exit 1
fi

# A failed clone also leaves a directory, and the tool reports that as success
# too, so every mirror is asked whether git agrees it is one. The bootc image no
# longer ships git or a host toolchain: the verification runs inside the same
# pinned runtime image as the capture, as the dataset's owner, with no network
# and the dataset mounted read-only. One container answers for every mirror. The
# script emits name, head and ref count as tab-separated rows; an invalid mirror
# exits non-zero and its message is shown to the operator.
# shellcheck disable=SC2016  # the verification script is passed literally to sh inside the container
verify_script='
set -eu
root=$1
for dir in "$root"/*/repository; do
  [ -d "$dir" ] || continue
  if ! git -C "$dir" rev-parse --git-dir >/dev/null 2>&1; then
    echo "$dir is not a git repository; a clone did not finish" >&2
    exit 1
  fi
  name=${dir%/repository}
  name=${name##*/}
  if head=$(git -C "$dir" rev-parse --verify -q HEAD 2>/dev/null); then
    :
  else
    head=null
  fi
  refs=$(git -C "$dir" for-each-ref 2>/dev/null | wc -l)
  printf "%s\t%s\t%s\n" "$name" "$head" "$refs"
done
'
# shellcheck disable=SC2054  # the comma in --tmpfs is podman's own flag syntax
verify_args=(
  run --rm
  --pull=never
  --read-only
  --security-opt label=disable
  --cap-drop=all
  --security-opt no-new-privileges
  --network none
  --user "$uid:$gid"
  --tmpfs /tmp:rw,size=64m
  --volume "$root:$root:ro"
  -e HOME=/tmp
  -e PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
  -e GIT_CONFIG_GLOBAL=/dev/null
  -e GIT_CONFIG_SYSTEM=/dev/null
  --entrypoint /bin/sh
)
verify_log=$(mktemp)
if ! verified=$("$podman_bin" "${verify_args[@]}" "$image" -c "$verify_script" sh "$out/repositories" 2>"$verify_log"); then
  echo "github-capture: the git mirror verification failed:" >&2
  cat "$verify_log" >&2
  rm -f "$verify_log"
  exit 1
fi
rm -f "$verify_log"

# An empty repository has no head and is not a failure. The ref count is what
# separates it from a fetch that broke, for the drill and for the comparison
# below.
count=0
entries=''
while IFS=$'\t' read -r name head refs; do
  [[ -n $name ]] || continue
  if [[ $head == null ]]; then
    value=null
  else
    value="\"$head\""
  fi
  count=$((count + 1))
  [[ -n $entries ]] && entries+=','
  entries+=$'\n'"    \"$name\": {\"head\": $value, \"refs\": $refs}"
done <<<"$verified"

# A capture that found nothing did not capture: the account always has
# repositories, so a zero count means the token lost its scope or every clone
# failed, and a manifest saying so would be a green record of an empty archive.
if ((count == 0)); then
  echo "github-capture: the capture found no repositories; refusing to record it" >&2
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
  echo "github-capture: refusing to replace the previous manifest; it records the last good capture" >&2
  exit 1
fi

hand_to_owner "$tmp_manifest"
mv -f "$tmp_manifest" "$manifest"
rm -f "$log"
trap - EXIT
echo "github-capture: captured $count repositories into $out"
