#!/usr/bin/env bash
# Move the personal assistant's OpenCode binary to the latest release, verified,
# with the previous tree kept as last-good.
#
# The container's entrypoint tries current, then last-good, then the image's
# pinned bootstrap, so this updater never has to be the only path that works: a
# failed download, a checksum mismatch or a candidate that cannot answer
# --version inside the container leaves the running tree in place. The image pin
# remains the fallback if the updater itself proves unstable and the timer is
# disabled.
#
# The updater runs as root to write the dataset and restart the unit, but it
# never executes a binary out of the assistant-writable dataset as root: the
# swap is a rename, and the version probe runs through `podman exec` as the
# container's own uid. The scratch tree and the lock live in a root-owned
# directory, not in the dataset, so a symlink planted under /opt/data cannot
# redirect a root write.
set -euo pipefail

state=${SMORTRESS_ASSISTANT_STATE:-/var/lib/state/agent/local/opencode}
bin=$state/bin
current=$bin/current
last_good=$bin/last-good
work=/var/lib/homelab/assistant-update
lock=$work/update.lock
repo=anomalyco/opencode
asset=opencode-linux-x64.tar.gz

die() {
  echo "assistant-opencode-update: $*" >&2
  exit 1
}

[[ -d $state && ! -L $state ]] || die "$state is missing or not a real directory"
[[ -d $bin && ! -L $bin ]] || die "$bin is missing or not a real directory"
install -d -m 0700 -o root -g root "$work"

# One updater at a time; a manual run and the timer must not swap under each
# other. The lock is outside the dataset, so the assistant cannot replace it
# with a symlink into the host's filesystem.
exec 9>"$lock"
flock -n 9 || exit 0

scratch=$(mktemp -d "$work/download.XXXXXX")
trap 'rm -rf "$scratch"' EXIT

# The last release this updater proved. The marker is root-owned, so the
# assistant cannot make the updater skip a release.
if [[ -s $work/version ]]; then
  installed=$(cat "$work/version")
else
  installed=''
fi

release=$(curl -fsSL --max-time 60 "https://api.github.com/repos/$repo/releases/latest") ||
  die "the latest release did not answer"

read -r tag url digest < <(
  python3 -c '
import json
import sys

asset = sys.argv[1]
release = json.load(sys.stdin)
for item in release["assets"]:
    if item["name"] == asset:
        print(release["tag_name"], item["browser_download_url"], item.get("digest") or "")
        break
else:
    raise SystemExit("no " + asset + " asset")
' "$asset" <<<"$release"
)

[[ -n ${tag:-} && -n ${url:-} ]] || die "the latest release has no $asset"
[[ $digest == sha256:* ]] || die "the $tag asset has no sha256 digest"
[[ $tag != "$installed" ]] || exit 0
want=${digest#sha256:}

archive=$scratch/$asset
curl -fsSL --max-time 600 -o "$archive" "$url" || die "the $tag asset did not download"
echo "$want  $archive" | sha256sum -c - || die "the $tag asset failed its sha256"

install -d -m 0755 "$scratch/tree"
tar --no-same-owner --no-same-permissions -xzf "$archive" \
  -C "$scratch/tree" opencode || die "the $tag asset has no opencode binary"
[[ -f $scratch/tree/opencode && ! -L $scratch/tree/opencode ]] ||
  die "the $tag asset's opencode member is not a regular file"

# The swap: the old current becomes last-good, the verified tree becomes
# current. Nothing from the dataset is executed here; the container validates
# the candidate as its own uid below. The entrypoint falls back to the image
# bootstrap if this is interrupted between the two moves.
rm -rf "$last_good"
if [[ -d $current ]]; then
  mv "$current" "$last_good"
fi
mv "$scratch/tree" "$current"
chown -R 1000:1000 "$current"
if [[ -d $last_good ]]; then
  chown -R 1000:1000 "$last_good"
fi
systemctl restart agent-local.service

# The candidate is only proven by running it inside the sealed container as uid
# 1000, never on the host as root. The unit restarts asynchronously, so poll
# before judging it. A tree that cannot answer --version is rolled back to
# last-good and the container restarted again.
proven=''
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if podman exec agent-local /bin/sh -c \
    'exec /opt/data/opencode/bin/current/opencode --version' >/dev/null 2>&1; then
    proven=1
    break
  fi
  sleep 2
done
if [[ -z $proven ]]; then
  rm -rf "$current"
  if [[ -d $last_good ]]; then
    mv "$last_good" "$current"
    systemctl restart agent-local.service
  fi
  die "$tag did not run in the container; rolled back to last-good"
fi

# A release that answers --version but cannot serve is still a bad candidate:
# probe the published port as the operator's own proof does, and roll back when
# it never answers. The entrypoint cannot catch this after exec, so the updater
# is the only automatic path back to last-good.
served=''
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if curl -fsS -o /dev/null --max-time 5 http://127.0.0.1:49376/; then
    served=1
    break
  fi
  sleep 2
done
if [[ -z $served ]]; then
  rm -rf "$current"
  if [[ -d $last_good ]]; then
    mv "$last_good" "$current"
    systemctl restart agent-local.service
  fi
  die "$tag did not serve; rolled back to last-good"
fi

printf '%s\n' "$tag" >"$work/version"
echo "assistant-opencode-update: moved the assistant to $tag"
