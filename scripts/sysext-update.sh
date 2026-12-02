#!/usr/bin/env bash
# Fetch, verify and merge this host's runtime extension (SDLC #1234, T4).
#
# The bootc image carries the boot contract; this is the other half. One release
# asset is the runtime plane: the sha256 published beside it decides whether the
# host already has that plane, `systemd-sysext` verifies the verity signature
# inside the image at merge time against the trust store the image ships, and the
# merge is the only thing that puts files under /usr.
#
# Nothing probes the plane afterwards. A merge either verifies or it fails, and a
# failure pages: a boot whose extension did not land is unprepared, which is the
# safe failure, while a half-swapped one is not. The previous image stays beside
# the new one so the operator has the rollback in hand.
#
#   sysext-update            the timer and the first-boot unit both run this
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

work=$(mktemp -d "${TMPDIR:-/var/tmp}/sysext.XXXXXX")
trap 'find "$work" -mindepth 1 -delete; rmdir "$work"' EXIT

curl -fsSL --retry 3 --max-time 600 -o "$work/$asset" "$base/$asset"
curl -fsSL --retry 3 --max-time 60 -o "$work/$asset.sha256" "$base/$asset.sha256"
# The digest beside the asset is the host's own check: the release write is a
# push-path action, and this is the only thing that says the bytes are the ones
# that were published.
(cd "$work" && sha256sum --check --status --strict "$asset.sha256")
want=$(cut -d' ' -f1 -- "$work/$asset.sha256")

if [[ -f $installed ]] && [[ $(sha256sum "$installed" | cut -d' ' -f1) == "$want" ]]; then
  say "already at $want"
  exit 0
fi

install -d -m 0755 "$dir"
if [[ -f $installed ]]; then
  cp -a -- "$installed" "$installed.prev"
fi
# Written beside the live file and renamed over it: an interrupted fetch must not
# leave a truncated image where the next merge reads it.
install -m 0644 -- "$work/$asset" "$installed.new"
mv -f -- "$installed.new" "$installed"

# The default image policy is `root=verity+signed+encrypted+unprotected+absent`,
# and `unprotected` is the hole: an image whose signature could not be validated
# is still allowed, so the trust anchor would gate nothing. Naming the policy
# without `unprotected` makes the merge fail rather than take an image this host
# cannot vouch for.
systemd-sysext refresh --image-policy=root=verity+signed
# `systemd-sysext refresh` merges and does not reload: units that arrived with
# this image are invisible to PID 1 until this runs.
systemctl daemon-reload

# A reload makes a new unit visible and starts nothing, so a timer or oneshot the
# extension ships would sit inactive until the next boot -- the reboot the plane
# exists to remove. The extension names its own units; the image's tmpfiles wrote
# the wants symlinks that enable the ones meant to run, so `is-enabled` is the
# whole filter. A start that fails is reported and counted, never reverted: the
# merge this host verified stays in place, `.prev` stays beside it for the
# rollback, and the nonzero exit is what runs OnFailure and pages the operator.
units_file=${SYSEXT_UNITS_FILE:-/usr/share/smortress/sysext-units.txt}
started=0 failed=0
if [[ -r $units_file ]]; then
  while read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    systemctl is-enabled --quiet "$unit" || continue
    systemctl is-active --quiet "$unit" && continue
    # The bound is on this wait, not on the unit: a client that gives up leaves
    # the job running, and the timer it belongs to is no worse off.
    if timeout 120 systemctl start "$unit"; then
      started=$((started + 1))
    else
      warn "$unit did not start"
      failed=$((failed + 1))
    fi
  done <"$units_file"
  say "units: $started started, $failed failed"
else
  say "no unit manifest at $units_file; nothing to start"
fi

say "merged $want"
((failed == 0))
