#!/bin/sh
# Move the OpenCode running tree forward one official release, keeping the tree
# that ran before it as last-good.
#
# The mounted /opt/opencode volume is the whole install and the unit of rollback:
#
#   current/    the tree the server starts: bin/opencode and the plugin cache
#   last-good/  the previous tree, complete with its plugins
#   running     symlink to current or last-good, the entrypoint's selector
#   scratch/    downloads under construction, emptied on every start
#   state/      the updater's own HOME/cache and the last installed version
#
# One update asks the official anomalyco/opencode release API for the newest
# tag, downloads that tag's linux-x64 tarball into scratch, verifies the
# release's own sha256 when GitHub publishes one, extracts it, runs
# `opencode --version` and requires it to name the tag, and carries the current
# plugin cache into the new tree. Only then does it rename current to last-good
# and the scratch tree to current. Every failure before the swap leaves both
# trees untouched; an interrupted swap leaves either current or last-good
# runnable, and the entrypoint falls back across both.
#
# This runs as uid 1000 and writes only below the volume. It is best effort by
# contract: the entrypoint bounds it with timeout(1) and starts the last
# runnable tree when it exits nonzero.
set -eu

volume=${OPENCODE_VOLUME:-/opt/opencode}
[ -n "$volume" ] || {
  printf 'agent-opencode-update: OPENCODE_VOLUME is empty\n' >&2
  exit 1
}
bootstrap=${OPENCODE_BOOTSTRAP:-/usr/lib/opencode/bootstrap}
release_api=${OPENCODE_RELEASE_API:-https://api.github.com/repos/anomalyco/opencode/releases/latest}
release_base=${OPENCODE_RELEASE_BASE:-https://github.com/anomalyco/opencode/releases/download}
asset_name=${OPENCODE_RELEASE_ASSET:-opencode-linux-x64.tar.gz}
disabled=${OPENCODE_UPDATE_DISABLE:-false}

state=$volume/state
scratch=$volume/scratch

log() { printf 'agent-opencode-update: %s\n' "$*" >&2; }
fail() {
  log "$*"
  exit 1
}

# One line of a check must be the tree's answer, not a crash: every invocation
# runs with its cache and home below the updater's own state, never the session
# volume the server owns.
run_version() { # tree
  HOME=$state/home \
    XDG_CACHE_HOME=$state/cache \
    XDG_DATA_HOME=$state/data \
    XDG_STATE_HOME=$state/xdg-state \
    "$1/bin/opencode" --version 2>/dev/null
}

tree_version() { # tree -> bare version without the leading v
  out=$(run_version "$1") || return 1
  printf '%s\n' "$out" | awk '{print $NF}' | sed 's/^v//'
}

tree_ok() { # tree
  [ -x "$1/bin/opencode" ] || return 1
  version=$(tree_version "$1") || return 1
  [ -n "$version" ]
}

# sort -V compares a release tag the way the channel numbers it. A tree that is
# ahead of the API (a rollback, a local test) is not moved backwards.
version_is_newer() { # candidate current
  [ "$1" != "$2" ] || return 1
  [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n 1)" = "$1" ]
}

normalize_version() { # tag
  version=${1#v}
  printf '%s\n' "$version"
}

link_running() { # tree name
  ln -sfn "$1" "$volume/.running.$$" || return 1
  mv -Tf "$volume/.running.$$" "$volume/running" || return 1
}

# make_current: leave a tree at current/ that answers --version. A missing or
# broken current is repaired from last-good before the bootstrap: last-good is
# the newer of the two, and promoting it keeps the rollback copy the updater
# would otherwise replace with a broken tree.
make_current() {
  if tree_ok "$volume/current"; then
    return 0
  fi
  if tree_ok "$volume/last-good"; then
    log "current is not runnable; promoting last-good"
    rm -rf "$volume/current" || return 1
    mv "$volume/last-good" "$volume/current" || return 1
    return 0
  fi
  if tree_ok "$bootstrap"; then
    log "seeding current from the image bootstrap"
    seed=$volume/.seed.$$
    rm -rf "$seed" "$volume/current" || return 1
    # cp -R, not -a: the image's bootstrap is root-owned the way every build
    # artifact is, and the updater is uid 1000. Preserving ownership would fail
    # on the first start; the copy lands owned by the updater, which is what the
    # volume's 0750 dataset expects.
    cp -R "$bootstrap" "$seed" || return 1
    chmod 0755 "$seed/bin/opencode" || return 1
    mv "$seed" "$volume/current" || return 1
    return 0
  fi
  return 1
}

select_current() {
  make_current || fail "no runnable tree in current, last-good or the bootstrap"
  link_running current || fail "cannot make $volume/running point at current"
}

record() { # version
  printf '%s\n' "$1" >"$state/version" 2>/dev/null || true
}

cleanup() {
  rm -rf "$scratch" "$volume"/.seed.* "$volume"/.running.* 2>/dev/null || true
}
trap cleanup EXIT HUP INT TERM

# A volume mount that is missing, read-only or owned by another uid fails here,
# before a tree is touched; the entrypoint then starts the image bootstrap.
mkdir -p "$volume" "$state/home" "$state/cache" "$state/data" "$state/xdg-state" ||
  fail "cannot write the OpenCode volume $volume"
rm -rf "$scratch" "$volume"/.seed.* "$volume"/.running.* 2>/dev/null || true
mkdir -p "$scratch" || fail "cannot create $scratch"

if [ "$disabled" = true ]; then
  select_current
  log "automatic update disabled; running $(tree_version "$volume/current")"
  exit 0
fi

select_current
current_version=$(tree_version "$volume/current") ||
  fail "current tree has no version"

release_json=$scratch/release.json
if ! curl -fsSL --connect-timeout 10 --max-time "${OPENCODE_CHECK_TIMEOUT:-20}" \
  -o "$release_json" "$release_api"; then
  fail "release check failed; keeping $(tree_version "$volume/current")"
fi
tag=$(jq -r '.tag_name // empty' "$release_json") ||
  fail "cannot read the release response; keeping $(tree_version "$volume/current")"
[ -n "$tag" ] || fail "release response has no tag_name; keeping $(tree_version "$volume/current")"
latest=$(normalize_version "$tag")
[ -n "$latest" ] || fail "release tag is empty; keeping $(tree_version "$volume/current")"

if ! version_is_newer "$latest" "$current_version"; then
  log "OpenCode $current_version is current (latest $latest)"
  record "$current_version"
  exit 0
fi

asset=$scratch/$asset_name
url=${release_base%/}/$tag/$asset_name
log "downloading OpenCode $latest from $url"
if ! curl -fsSL --connect-timeout 10 --max-time "${OPENCODE_DOWNLOAD_TIMEOUT:-300}" \
  -o "$asset" "$url"; then
  fail "download failed for $url; keeping $(tree_version "$volume/current")"
fi

# GitHub's release API carries the asset's sha256. A response without one is
# still usable, because the extracted binary must answer with the tag below;
# when the digest exists, a swapped or truncated asset fails before extraction.
digest=$(jq -r --arg name "$asset_name" \
  '(.assets // [])[] | select(.name == $name) | .digest // empty' "$release_json" |
  head -n 1)
digest=${digest#sha256:}
if [ -n "$digest" ]; then
  case $digest in
    *[!0-9a-f]*) fail "release digest is not a sha256: $digest" ;;
  esac
  if ! printf '%s  %s\n' "$digest" "$asset" | sha256sum -c - >/dev/null 2>&1; then
    fail "download checksum mismatch; keeping $(tree_version "$volume/current")"
  fi
else
  log "release publishes no asset digest; the version check is the gate"
fi

tree=$scratch/tree
rm -rf "$tree"
mkdir -p "$tree"
if ! tar -xzf "$asset" -C "$tree"; then
  fail "cannot extract $asset; keeping $(tree_version "$volume/current")"
fi

source=
for candidate in "$tree/bin/opencode" "$tree/opencode" "$tree/package/bin/opencode"; do
  if [ -f "$candidate" ]; then
    source=$candidate
    break
  fi
done
[ -n "$source" ] || fail "release archive has no opencode binary; keeping $(tree_version "$volume/current")"
mkdir -p "$tree/bin"
if [ "$source" != "$tree/bin/opencode" ]; then
  install -m 0755 "$source" "$tree/bin/opencode" ||
    fail "cannot install the extracted binary; keeping $(tree_version "$volume/current")"
fi
chmod 0755 "$tree/bin/opencode"

actual=$(tree_version "$tree") || actual=
if [ "$actual" != "$latest" ]; then
  fail "new binary reports '${actual:-no version}', expected $latest; keeping $(tree_version "$volume/current")"
fi
log "verified opencode --version reports $actual"

# Plugin packages are the other half of a running tree: OpenCode installs them
# into the selected tree's XDG_CACHE_HOME (the entrypoint points that at
# current/cache). Copying the cache forward keeps the configured plugin set
# offline-runnable, and swapping the whole tree gives plugins the same
# last-good rule as the binary.
if [ -d "$volume/current/cache" ]; then
  cp -R "$volume/current/cache" "$tree/cache" ||
    fail "cannot carry the plugin cache into the new tree; keeping $(tree_version "$volume/current")"
fi

rm -rf "$volume/last-good" || fail "cannot clear the previous last-good tree"
mv "$volume/current" "$volume/last-good" || fail "cannot move current to last-good"
if ! mv "$tree" "$volume/current"; then
  fail "cannot move the verified tree to current; last-good remains runnable"
fi
select_current
record "$latest"
log "installed OpenCode $latest; the previous tree is last-good"
