#!/usr/bin/env bash
# Export the operator's declared home state into the pooled state dataset
# (features/home-state).
#
# `/var/home` is a root-filesystem path with no dataset and no quota, so the
# `home_state` class names the heaps nobody can reproduce and the directory each
# one is captured to. This program is the only writer of those directories: it
# reads the class rather than naming either path, copies each source with `rsync
# -a` (the token store stays ciphertext on disk, never decrypted here) and
# deletes only inside the target it owns.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../../../.." && pwd)
# The script may be installed by Materia under /var/lib/materia/scripts while
# the shared table stays image-owned at /usr/libexec/storage-layout, a shim to
# `homelab-boot-helper storage-layout`. STORAGE_LAYOUT overrides the command path.
layout=${STORAGE_LAYOUT:-}
storage_layout() {
  if [[ -n $layout ]]; then
    "$layout" "$@"
  elif [[ -x /usr/libexec/storage-layout ]]; then
    /usr/libexec/storage-layout "$@"
  else
    PYTHONPATH="$repo/units/boot-helper/src" python3 -m homelab.boot_helper.cli storage-layout "$@"
  fi
}

rsync_bin=${RSYNC_BIN:-rsync}
home_root=$(storage_layout home_state_root)

die() {
  printf 'home-state-snapshot: %s\n' "$*" >&2
  exit 1
}

# A host that has not created the operator's home yet has nothing to capture;
# the class's rows are paths under it, so a missing root is an empty run, not a
# failed one.
[[ -d $home_root ]] || exit 0
command -v "$rsync_bin" >/dev/null 2>&1 ||
  die "$rsync_bin is not installed; the capture copies with it"

# The capture belongs to the account that owns the home and the state root, read
# from the home rather than named a second time. A test runs unprivileged and
# already owns its scratch tree, so the chown is the root unit's alone.
owner=$(stat -c '%u:%g' -- "$home_root") || die "cannot read the owner of $home_root"
rsync_args=(-a --delete)
if ((EUID == 0)); then
  rsync_args+=(--chown="$owner")
fi

while IFS= read -r source; do
  [[ -d $source ]] || continue
  target=$(storage_layout home_state_capture_for "$source") ||
    die "no capture directory for $source"
  install -d -m 0700 "$target"
  if ((EUID == 0)); then
    chown "$owner" -- "$target"
  fi
  "$rsync_bin" "${rsync_args[@]}" "$source/" "$target/" ||
    die "cannot capture $source into $target"
done < <(storage_layout home_state_sources)
