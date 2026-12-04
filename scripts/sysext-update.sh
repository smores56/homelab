#!/usr/bin/env bash
# Fetch, verify, merge and apply this host's runtime extension (SDLC #1234, T4).
#
# The bootc image carries the boot contract; this is the other half. One release
# asset is the runtime plane: the sha256 published beside it decides whether the
# host already has that plane, `systemd-sysext` verifies the verity signature
# inside the image at merge time against the trust store the image ships, and the
# merge is the only thing that puts files under /usr.
#
# Nothing here probes the plane afterwards. A merge either verifies or it fails,
# and a failure pages: a boot whose extension did not land is unprepared, which is
# the safe failure, while a half-swapped one is not. The previous image stays
# beside the new one so the operator has the rollback in hand.
#
#   sysext-update            the timer: fetch, install, merge, then apply
#   sysext-update --boot     the boot unit: merge what is on disk, then apply
#
# The apply pass is the same on both paths, and it is a pass rather than the tail
# of the install: a file that is already the published one is the steady state,
# not a reason to leave the plane unapplied. `daemon-reload` makes a unit visible
# and starts nothing, so the units the extension ships and the image's tmpfiles
# enabled are still started here on a night when the digest did not move. A host
# whose payload carries a config a running service has already read names the
# program that applies it (SYSEXT_APPLY_HOOK) and it runs after that pass, on a
# night the merge replaced the image.
#
# A merge deletes unit files under a live PID 1, so a renamed or dropped unit is
# stopped by the same run that drops it: the payload's lists are read before the
# merge, and a name the new payload no longer ships is stopped before the reload
# that forgets the old files. A stop that fails pages like a failed start.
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
# The signed copy of this host's payload the image ships. A host that boots with
# no extension has a day to wait for the timer and may have no network at all, so
# the boot path installs this one before anything that reads the plane starts;
# the timer replaces it with the release on its first night.
baseline=${SYSEXT_BASELINE:-/usr/share/sysext-baseline.raw}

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
# Whether this run's merge replaced what is under /usr. Only that is a reason to
# have a host apply a config a running service read before it.
replaced=0
# What the payload merged before this run shipped. Read before the merge, because
# the merge is what deletes these names; empty until a merge is under way, which
# is also what the boot path leaves them as -- it merges before the units run and
# has no previous payload to diff.
previous_units=()
previous_quadlets=()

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

# The lists the payload ships. Both are resolved here, before anything merges:
# the merge is what replaces the files they point at.
units_file=${SYSEXT_UNITS_FILE:-/usr/share/smortress/sysext-units.txt}
quadlets_file=${SYSEXT_QUADLETS_FILE:-/usr/share/smortress/sysext-quadlets.txt}

# read_list <array> <file>: the names a manifest lists, into the named array. A
# missing manifest is a payload from before the file existed and lists nothing.
read_list() {
  local -n into=$1
  local file=$2 name
  into=()
  [[ -r $file ]] || return 0
  while read -r name; do
    case $name in '' | '#'*) continue ;; esac
    into+=("$name")
  done <"$file"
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
  systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed
}

if ((boot)); then
  # The boot path fetches nothing: this unit is ordered before timers.target, so a
  # release download here would hold every timer the extension ships behind the
  # network. The file on disk was checked against the published sha256 when it was
  # installed, and the merge still verifies its signature against the image's
  # trust store -- that is the check this path needs.
  #
  # A host with no file at all installs the baseline the image ships, which took
  # the same checks at image build: a first boot without the network still has
  # its plane before the session or the timers start. No `.prev`: there is
  # nothing it replaces, and the timer's first install creates one. Written
  # beside the live file and renamed, as the fetch path does.
  baseline_installed=0
  if [[ ! -f $installed && -s $baseline ]]; then
    install -d -m 0755 "$dir"
    install -m 0644 -- "$baseline" "$installed.new"
    mv -f -- "$installed.new" "$installed"
    baseline_installed=1
    say "installed the image's baseline $baseline"
  fi
  if ! merge_now; then
    # A baseline this host cannot merge would fail every boot and, by existing,
    # keep the first-boot unit from fetching the release. Take it back so the
    # next boot has no file and the network path is open again.
    if ((baseline_installed)); then
      rm -f -- "$installed"
    fi
    exit 1
  fi
  merged="boot: refreshed $installed"
else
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
    # The operator's signal that this night published nothing new; the run does
    # not stop here, because the plane still has to be applied below.
    say "already at $want"
  else
    install -d -m 0755 "$dir"
    if [[ -f $installed ]]; then
      cp -a -- "$installed" "$installed.prev"
    fi
    # Written beside the live file and renamed over it: an interrupted fetch must
    # not leave a truncated image where the next merge reads it.
    install -m 0644 -- "$work/$asset" "$installed.new"
    mv -f -- "$installed.new" "$installed"

    # Read before the merge: it replaces /usr, so the lists of the payload it
    # deletes are gone the moment it lands.
    read_list previous_units "$units_file"
    read_list previous_quadlets "$quadlets_file"

    merge_now
    replaced=1
  fi
  merged="merged $want"
fi

# A merge deletes unit files under a live PID 1, and an active timer whose file
# vanished keeps firing into a service that no longer exists. Every name the
# previous payload listed and this one does not is stopped here, before the
# reload that forgets the old files: a rename lands without an alias window.
#
# A name both payloads list is not the merge's to stop, a template is stopped
# only through its instances and so goes with its file, and a stop that fails is
# counted like a failed start: the merge is in place, `.prev` stays beside it,
# and the nonzero exit runs OnFailure.
started=0 failed=0 unverified=0
if ((replaced)); then
  # The new payload's lists, read through the paths the merge just replaced.
  current_units=()
  current_quadlets=()
  read_list current_units "$units_file"
  read_list current_quadlets "$quadlets_file"
  declare -A shipped=()
  for name in "${current_units[@]}" "${current_quadlets[@]}"; do
    shipped["$name"]=1
  done
  stopped=0
  for unit in "${previous_units[@]}" "${previous_quadlets[@]}"; do
    [[ -n ${shipped["$unit"]:-} ]] && continue
    # `stop` on a template's own name fails the way `start` did (2026-12-03,
    # extension af338d0a): the instances are what the file's removal takes.
    case $unit in *@.*)
      say "$unit is a template, which only an instance stops; not stopped"
      continue
      ;;
    esac
    systemctl is-active --quiet "$unit" || continue
    # The bound is on this wait, not on the unit: a client that gives up leaves
    # the job running and this pass still has the other names to stop.
    rc=0
    timeout 60 systemctl stop "$unit" || rc=$?
    # "Unit ... not loaded": PID 1 has no such unit either, so there is nothing
    # left to stop and nothing to report.
    if ((rc == 5)); then
      continue
    elif ((rc == 0)); then
      say "$unit is no longer shipped; stopped"
      stopped=$((stopped + 1))
    else
      warn "$unit is no longer shipped and did not stop"
      failed=$((failed + 1))
    fi
  done
  if ((stopped > 0)); then
    say "stopped $stopped units the new payload no longer ships"
  fi
fi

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
if [[ -r $units_file ]]; then
  # Every listed unit answers for itself before any of them runs: a unit that
  # does not verify is a reason to start none, not a reason to start the rest.
  # The merge is already in place, so this validates and pages -- the nonzero
  # exit runs OnFailure and `.prev` stays beside the installed image -- rather
  # than rolling anything back.
  # The generated subset carries no unit file to read, so names in it are not
  # handed to the analyzer. It is its own file so that an updater from before
  # the split (which reads sysext-units.txt as one column) still works.
  declare -A generated=()
  if [[ -r $quadlets_file ]]; then
    while read -r name; do
      case $name in '' | '#'*) continue ;; esac
      generated["$name"]=1
    done <"$quadlets_file"
  fi
  while read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    # A Quadlet's unit is generated, not a file: systemd-analyze parses unit
    # files, and the name the stager lists for a Quadlet exists only after a
    # generator run. Verifying it aborts the pass with "Unit ... not found"
    # before anything starts, which is why the row carries the kind.
    if [[ -n ${generated["$unit"]:-} ]]; then
      say "$unit is generated from a Quadlet, which systemd-analyze does not parse; not verified"
      continue
    fi
    # The bound is on this check, not on the analyzer's own work, so a stuck one
    # cannot hold the update past its unit's TimeoutStartSec. Anything it prints
    # goes to this service's stderr, which is the journal.
    #
    # --recursive-errors=no: the analyzer looks dependencies up on its own path
    # list, which does not include /run/systemd/generator, so a unit that
    # Requires= a Quadlet's generated unit answered "Unit ... not found" and the
    # whole pass refused to start anything. What this check owns is the file the
    # extension ships -- a bad key, a bad ExecStart -- and systemd resolves the
    # rest when it starts the unit.
    timeout 60 systemd-analyze verify --recursive-errors=no "$unit" || {
      warn "$unit does not verify"
      unverified=$((unverified + 1))
    }
  done <"$units_file"
  if ((unverified > 0)); then
    warn "$unverified listed units do not verify; starting none of them"
    say "$merged"
    exit 1
  fi

  while read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    # A template is started only through an instance, and `systemctl start` on its
    # own name fails with "missing the instance name" -- which counted as a failed
    # start and paged the boot unit (2026-12-03, extension af338d0a). The stager no
    # longer lists one; this is the pass refusing a list that still does.
    case $unit in *@.*)
      say "$unit is a template, which only an instance starts; not started"
      continue
      ;;
    esac
    systemctl is-enabled --quiet "$unit" || continue
    systemctl is-active --quiet "$unit" && continue
    # A oneshot a timer drives is the timer's to start. Starting it here would run
    # the whole job on every extension update -- the repo capture is a seven-minute
    # clone, the Restic verify a network sweep -- and this pass's bound would then
    # count a run that succeeded as a failed start and page for it (2026-12-03, the
    # first unattended merge exited 1 while the capture finished). The timer itself
    # is in the list and is started below.
    triggered=$(systemctl show -p TriggeredBy --value "$unit" 2>/dev/null || true)
    if [[ -n ${triggered// /} ]]; then
      say "$unit is started by $triggered; not started"
      continue
    fi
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

# A merge replaces files under /usr while the host runs, and starting the units
# is not enough for a payload that carries a config something already loaded:
# nothing re-reads a file. The host names the program that applies its own plane
# (SYSEXT_APPLY_HOOK, from its facts through the rendered unit), and it runs only
# when this run's merge replaced the image -- a night that published nothing
# would restart a working service for no reason. The boot path runs none: its
# merge lands before the units that read the plane start, and its probe would
# answer before the network is up. A failure is counted like a failed start, so
# the nonzero exit is what pages and nothing is rolled back.
apply_hook=${SYSEXT_APPLY_HOOK:-}
if ((replaced)) && [[ -n $apply_hook ]]; then
  if timeout 300 "$apply_hook"; then
    say "applied $apply_hook"
  else
    warn "$apply_hook failed"
    failed=$((failed + 1))
  fi
fi

say "$merged"
((failed == 0))
