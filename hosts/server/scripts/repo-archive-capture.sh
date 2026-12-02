#!/usr/bin/env bash
# Capture the GitHub account into the repo-archive dataset (SDLC #1198).
#
# python-github-backup does the capture; this script owns what it does not: the
# dataset must be a real mount, the PAT must stay out of git's configuration,
# and a green exit is not a capture -- the tool exits 0 when a clone fails and
# only logs the repository it skipped.
#
# The tool's tree under -o is repositories/<name>/ with the bare mirror in
# repository/ and the API surface (issues/, pulls/, releases/, wiki/) beside it.
set -euo pipefail

root=${REPO_ARCHIVE_ROOT:-/var/srv/repo-archive}
out=$root/github
manifest=$out/manifest.json
mountinfo=${REPO_ARCHIVE_MOUNTINFO:-/proc/self/mountinfo}
owner=${GITHUB_OWNER:-smores56}
tool=${REPO_ARCHIVE_PATH:-/usr/libexec/github-backup/github-backup}
version_file=${REPO_ARCHIVE_VERSION_FILE:-/usr/libexec/github-backup/version}
shim_dir=${REPO_ARCHIVE_SHIM_DIR:-/usr/libexec/github-backup}
git_bin=${REPO_ARCHIVE_GIT:-/usr/bin/git}
askpass=${REPO_ARCHIVE_ASKPASS:-/usr/libexec/github-backup/askpass}
token_file=${CREDENTIALS_DIRECTORY:-}/github-token

# Exact field-5 match, like zfs-ready: a directory that merely exists at the
# mountpoint is how the archive would be written into the root filesystem while
# the dataset is unmounted, and Restic would then back up the wrong tree.
is_mountpoint() {
  [[ -r $mountinfo ]] || return 1
  awk -v p="$1" '$5 == p { found = 1 } END { exit !found }' "$mountinfo"
}

if ! is_mountpoint "$root"; then
  echo "repo-archive-capture: $root is not a mountpoint; refusing to capture into the root filesystem" >&2
  exit 1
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

# A mount entry says the kernel has the dataset mounted, not that this user may
# use it: an owner of some other account leaves the path listable and unusable,
# and the first write would fail with a message about the dataset's parent.
if ! [[ -d $root && -w $root && -x $root ]]; then
  echo "repo-archive-capture: $root is not writable by uid $(id -u), so the dataset does not belong to this unit's user" >&2
  exit 1
fi

install -d -m 0700 "$out/repositories"

# Every git the tool spawns resolves to the shim, which removes the token from
# the URL before git can write it into .git/config. No global or system config: a
# helper inherited from the host could answer the prompt before askpass does.
export PATH=$shim_dir:$PATH
export GIT_REAL=$git_bin
export GIT_ASKPASS=$askpass
export GIT_TERMINAL_PROMPT=0
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null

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
if ! "$tool" "$owner" \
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
# too, so every mirror is asked whether git agrees it is one.
for dir in "$out"/repositories/*/repository; do
  [[ -d $dir ]] || continue
  if ! "$git_bin" -C "$dir" rev-parse --git-dir >/dev/null 2>&1; then
    echo "repo-archive-capture: $dir is not a git repository; a clone did not finish" >&2
    exit 1
  fi
done

tool_version=unknown
[[ -r $version_file ]] && tool_version=$(<"$version_file")

# An empty repository has no head and is not a failure. The ref count is what
# separates it from a fetch that broke, for the drill and for the comparison
# below.
count=0
entries=''
for dir in "$out"/repositories/*/repository; do
  [[ -d $dir ]] || continue
  name=$(basename -- "$(dirname -- "$dir")")
  if head=$("$git_bin" -C "$dir" rev-parse --verify -q HEAD 2>/dev/null); then
    value="\"$head\""
  else
    value=null
  fi
  refs=$("$git_bin" -C "$dir" for-each-ref 2>/dev/null | wc -l)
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

mv -f "$tmp_manifest" "$manifest"
rm -f "$log"
trap - EXIT
echo "repo-archive-capture: captured $count repositories into $out"
