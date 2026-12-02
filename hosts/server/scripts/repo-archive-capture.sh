#!/usr/bin/env bash
# Capture the GitHub account into the repo-archive dataset (SDLC #1198).
#
# python-github-backup does the capture; this script owns the three things it does
# not: it keeps the dataset honest (the archive must be a real mount, never a
# directory on the root filesystem), it keeps the PAT out of git's configuration
# (the shim and askpass helpers do the work, this sets them up), and it decides
# whether the run succeeded -- the tool exits 0 when a clone fails and only logs
# the repository it skipped, so a green exit is not a capture.
#
# The manifest is the record that outlives the journal: one atomic JSON file with
# the capture time, the tool version and every repository's head, which is how a
# restore drill and a human both answer "is this archive advancing?".
set -euo pipefail

root=${REPO_ARCHIVE_ROOT:-/var/srv/repo-archive}
out=$root/github
manifest=$out/manifest.json
mountinfo=${REPO_ARCHIVE_MOUNTINFO:-/proc/self/mountinfo}
owner=${GITHUB_OWNER:-smores56}
tool=${REPO_ARCHIVE_PATH:-/usr/libexec/github-backup/github-backup}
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

install -d -m 0700 "$out/repositories"

# Every git the tool spawns is the shim first, so the tokenised URL it builds is
# rewritten before git writes it anywhere. No global or system config: a helper
# inherited from the host could answer the prompt before askpass does.
export PATH=$shim_dir:$PATH
export GIT_REAL=$git_bin
export GIT_ASKPASS=$askpass
export GIT_TERMINAL_PROMPT=0
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null

# redact <token>: replace the token by value in the tool's output. The tool logs
# the tokenised clone URL when a git call fails, and the journal is not where a
# PAT belongs; it is masked here rather than trusted not to appear.
redact() {
  local secret=$1 line
  while IFS= read -r line; do
    printf '%s\n' "${line//"$secret"/<redacted>}"
  done
}

log=$(mktemp)
trap 'rm -f "$log"' EXIT

# -t takes a file URI, so the token is read by the tool from the credential copy
# and never appears in this argv. --bare makes each clone a mirror, which is the
# artifact a restore wants; --incremental narrows only the issue and PR fetch, so
# a weekly run stays inside the API budget. The tool's own default excludes forks.
if ! "$tool" "$owner" \
  -o "$out" -t "file://$token_file" -P -F \
  --repositories --bare --lfs \
  --issues --issue-comments --pulls --pull-comments \
  --releases --wikis --gists --discussions \
  --incremental 2>&1 | redact "$token" | tee "$log"; then
  echo "repo-archive-capture: $tool failed; the archive may be incomplete" >&2
  exit 1
fi

# A repository the tool could not reach is logged and skipped, and the run still
# exits 0. An empty wiki is the one skip that is normal.
if grep -qE 'Skipping .*repository not accessible' "$log"; then
  echo "repo-archive-capture: the tool skipped a repository; the archive is missing it" >&2
  exit 1
fi

# A failed clone leaves a directory that is not a repository. The tool reports
# success for that too, so every entry is asked whether git agrees with it.
for dir in "$out"/repositories/*/; do
  [[ -d $dir ]] || continue
  if ! "$git_bin" -C "$dir" rev-parse --git-dir >/dev/null 2>&1; then
    echo "repo-archive-capture: $dir is not a git repository; a clone did not finish" >&2
    exit 1
  fi
done

# One rename, so a reader never sees half a manifest. An empty repository has no
# head to record and is not a failure: a new repo with no commits is a repo.
count=0
entries=''
for dir in "$out"/repositories/*/; do
  [[ -d $dir ]] || continue
  name=$(basename -- "$dir")
  if head=$("$git_bin" -C "$dir" rev-parse --verify -q HEAD 2>/dev/null); then
    value="\"$head\""
  else
    value=null
  fi
  count=$((count + 1))
  [[ -n $entries ]] && entries+=','
  entries+=$'\n'"    \"$name\": {\"head\": $value}"
done

tmp_manifest=$manifest.tmp
{
  printf '{\n'
  printf '  "schema_version": 1,\n'
  printf '  "captured_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '  "tool": "%s",\n' "${GITHUB_BACKUP_VERSION:-unknown}"
  printf '  "repo_count": %d,\n' "$count"
  if [[ -n $entries ]]; then
    printf '  "repos": {%s\n  }\n}\n' "$entries"
  else
    printf '  "repos": {}\n}\n'
  fi
} >"$tmp_manifest"
mv -f "$tmp_manifest" "$manifest"
echo "repo-archive-capture: captured $count repositories into $out"
