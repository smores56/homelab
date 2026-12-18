#!/usr/bin/env bash
# Fetch, verify and merge this host's runtime extension (SDLC #1234, T4).
#
# Only the laptop still carries a runtime extension: its package sysext ships
# files under /usr (and an RPM payload's /opt tree) and nothing else, so there
# is no unit list to start, no Quadlet digest to diff and no apply hook to run.
# One release asset is the runtime plane: the sha256 published beside it decides
# whether the host already has that plane, `systemd-sysext` verifies the verity
# signature inside the image at merge time against the trust store the image
# ships, and the merge is the only thing that puts files under /usr.
#
# A merge either verifies or it fails, and a failure pages: a boot whose
# extension did not land is unprepared, which is the safe failure, while a
# half-swapped one is not. The previous image stays beside the new one so the
# operator has the rollback in hand. A merge that reports success is read back
# once (probe_plane): systemd ignores an extension it cannot match at
# log_debug, so the merged release file is the only signal that /usr moved.
#
#   sysext-update            the timer: fetch, install and merge
#   sysext-update --boot     the boot unit: merge what is on disk
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"

name=${SYSEXT_NAME:?SYSEXT_NAME is unset}
repo=${SYSEXT_REPO:?SYSEXT_REPO is unset}
dir=${SYSEXT_DIR:-/var/lib/extensions}
asset=$name.sysext.raw
installed=$dir/$asset
base=https://github.com/$repo/releases/download/sysext-$name-latest
# What the merged plane's own release file is read as, for the post-merge probe.
# Empty is the host's /usr; the suite points it at a fixture.
plane_root=${SYSEXT_PLANE_ROOT:-}
# The release the fetched image targets, captured by the pre-check so the
# post-merge probe can prove the merge landed the plane this run installed.
release_version=

boot=0
for arg in "$@"; do
  case $arg in
    --boot) boot=1 ;;
    *)
      printf 'usage: %s [--boot]\n' "${0##*/}" >&2
      exit 2
      ;;
  esac
done

# What the run leaves merged, for the one line the operator reads at the end. The
# fetch path learns it from the release it installed; the boot path never fetches,
# so it names the file it refreshed instead.
merged=''

# systemd-sysext searches /etc/extensions, /run/extensions,
# /usr/local/lib/extensions and /usr/lib/extensions before /var/lib/extensions,
# and the first match wins. A leftover copy in one of them is merged instead of
# the file this updater manages, which looks exactly like a merge that took none
# of the published changes -- so refuse rather than fetch, merge and report a
# success the host is not running.
# The list is systemd's, in its order; the knob exists so the suite can point it
# at a fixture instead of the host it runs on.
read -r -a shadow_dirs <<<"${SYSEXT_SHADOW_DIRS:-/etc/extensions /run/extensions /usr/local/lib/extensions /usr/lib/extensions}"
for shadow in "${shadow_dirs[@]}"; do
  if [[ -f $shadow/$asset ]]; then
    warn "$shadow/$asset shadows $installed; remove it and re-run: systemd-sysext merges the earlier directory first"
    exit 1
  fi
done

# host_release <field>: the field this host's /etc/os-release declares.
host_release() {
  (
    # shellcheck source=/dev/null
    . /etc/os-release
    case $1 in
      ID) printf '%s' "${ID:-}" ;;
      VERSION_ID) printf '%s' "${VERSION_ID:-}" ;;
    esac
  )
}
# check_release <ddi>: the release the fetched extension targets. systemd
# ignores an extension whose extension-release does not match /etc/os-release at
# log_debug, so a release built for a different stream merges to nothing while
# the run reports success. Refuse before .prev moves: the previous plane is what
# the host still needs.
check_release() {
  local image=$1 dir release target_id='' target_version=''
  dir=$(mktemp -d "$work/root.XXXXXX") || return 1
  if ! systemd-dissect --mount --read-only -- "$image" "$dir" >/dev/null 2>&1; then
    warn "cannot read the release's extension-release: refusing $image"
    rmdir "$dir" 2>/dev/null || true
    return 1
  fi
  release=$dir/usr/lib/extension-release.d/extension-release.$name
  if [[ -r $release ]]; then
    target_id=$(sed -n 's/^ID=//p' "$release")
    target_version=$(sed -n 's/^VERSION_ID=//p' "$release")
  fi
  umount "$dir" >/dev/null 2>&1 || true
  rmdir "$dir" 2>/dev/null || true
  if [[ -z $target_id || -z $target_version ]]; then
    warn "the release carries no ID/VERSION_ID for $name: refusing $image"
    return 1
  fi
  if [[ $target_id != "$(host_release ID)" || $target_version != "$(host_release VERSION_ID)" ]]; then
    warn "release-moved: the release targets $target_id $target_version and this host runs $(host_release ID) $(host_release VERSION_ID); refusing $image"
    return 1
  fi
  release_version=$target_version
  return 0
}

# probe_plane: a file the release ships, read back from the merged tree. A
# systemd-sysext that ignored the extension leaves the old flatcar version (or
# nothing) here, which is the one signal the merge command cannot report.
probe_plane() {
  local release=${plane_root}/usr/lib/extension-release.d/extension-release.$name
  local merged
  if [[ ! -r $release ]]; then
    warn "the merge did not land $release"
    return 1
  fi
  merged=$(sed -n 's/^VERSION_ID=//p' "$release")
  if [[ -z $merged || $merged != "${release_version:-$merged}" ]]; then
    warn "the merged plane is version '$merged', not '${release_version:-$merged}'"
    return 1
  fi
  return 0
}

# The device backing the merge is bound to the file's inode when it is created.
# Replacing the file under a live merge leaves that device on a deleted inode and
# a later `refresh` can reuse it, so the host keeps serving the previous
# extension while reporting the new digest. Unmerging after the install and
# merging again rebuilds the device from the path.
merge_now() {
  # `refresh` is systemd's own unmerge-and-merge-again, and --always-refresh=yes
  # is what stops it from answering "no change was found" and reusing the device
  # the previous merge is bound to -- the state that kept this host serving the
  # extension it had before the one it had just installed.
  #
  # The default image policy is
  # `root=verity+signed+encrypted+unprotected+absent`, and `unprotected` is the
  # hole: an image whose signature could not be validated is still allowed, so
  # the trust anchor would gate nothing. Naming the policy without `unprotected`
  # makes the merge fail rather than take an image this host cannot vouch for.
  #
  # `verity` was a second hole (SDLC #1344). With it in the policy a dm-verity
  # signature that fails to activate falls back to userspace validation and, if
  # that fails too, the image is activated on its root hash alone -- the
  # 2026-12-05 smortress boot logged `Required key not available` and merged. A
  # policy of `signed` has no verity-only alternative, so an unsigned or
  # foreign-key image is refused and the previous plane stays merged.
  systemd-sysext refresh --always-refresh=yes --image-policy=root=signed
}

if ((boot)); then
  # The boot path fetches nothing: this unit is ordered before timers.target, so a
  # release download here would hold every timer behind the network. The file on
  # disk was checked against the published sha256 when it was installed, and the
  # merge still verifies its signature against the image's trust store -- that is
  # the check this path needs.
  #
  # Nothing merged is not a plane that failed to land: the laptop's normal first
  # state has no file yet, and demanding a release there would page every boot.
  probe=0
  [[ -f $installed ]] && probe=1
  merge_now || exit 1
  if ((probe)); then
    probe_plane || exit 1
  fi
  merged="boot: refreshed $installed"
else
  work=$(mktemp -d "${TMPDIR:-/var/tmp}/sysext.XXXXXX")
  trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

  # The connect timeout is what keeps a boot with no route from spending the
  # first-boot unit's whole bound on a socket that will never open.
  curl -fsSL --retry 3 --connect-timeout 10 --max-time 600 -o "$work/$asset" "$base/$asset"
  curl -fsSL --retry 3 --connect-timeout 10 --max-time 60 -o "$work/$asset.sha256" "$base/$asset.sha256"
  # The digest beside the asset is the host's own check: the release write is a
  # push-path action, and this is the only thing that says the bytes are the ones
  # that were published.
  (cd "$work" && sha256sum --check --status --strict "$asset.sha256")
  want=$(cut -d' ' -f1 -- "$work/$asset.sha256")

  if [[ -f $installed ]] && [[ $(sha256sum "$installed" | cut -d' ' -f1) == "$want" ]]; then
    # The operator's signal that this night published nothing new.
    say "already at $want"
  else
    # Before .prev moves: a refused release must leave the installed plane and
    # its rollback copy exactly as they were.
    check_release "$work/$asset" || exit 1
    install -d -m 0755 "$dir"
    if [[ -f $installed ]]; then
      cp -a -- "$installed" "$installed.prev"
    fi
    # Written beside the live file and renamed over it: an interrupted fetch must
    # not leave a truncated image where the next merge reads it.
    install -m 0644 -- "$work/$asset" "$installed.new"
    mv -f -- "$installed.new" "$installed"
    merge_now || exit 1
    probe_plane || exit 1
  fi
  merged="merged $want"
fi

say "$merged"
