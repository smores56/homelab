#!/usr/bin/env bash
# Fetch, verify, merge and apply this host's runtime extension (SDLC #1234, T4).
#
# The bootc image carries the boot contract; this is the other half. One release
# asset is the runtime plane: the sha256 published beside it decides whether the
# host already has that plane, `systemd-sysext` verifies the verity signature
# inside the image at merge time against the trust store the image ships, and the
# merge is the only thing that puts files under /usr.
#
# A merge either verifies or it fails, and a failure pages: a boot whose
# extension did not land is unprepared, which is the safe failure, while a
# half-swapped one is not. The previous image stays beside the new one so the
# operator has the rollback in hand. A merge that reports success is read back
# once (probe_plane): systemd ignores an extension it cannot match at
# log_debug, so the merged release file is the only signal that /usr moved.
#
#   sysext-update            the timer: fetch, install, merge, then apply
#   sysext-update --boot     the boot unit: merge what is on disk, then apply
#
# The apply pass is the same on both paths, and it is a pass rather than the tail
# of the install: a file that is already the published one is the steady state,
# not a reason to leave the plane unapplied. `daemon-reload` makes a unit visible
# and starts nothing, so the units the extension ships and the image's tmpfiles
# enabled are still started here on a night when the digest did not move. A host
# host whose payload carries a config a running service has already read names
# the program that applies it (SYSEXT_APPLY_HOOK) and it runs after that pass,
# on a night the merge replaced the image. No host names one today.
#
# A merge deletes unit files under a live PID 1, so a renamed or dropped unit is
# stopped by the same run that drops it: the payload's lists are read before the
# merge, and a name the new payload no longer ships is stopped before the reload
# that forgets the old files. A stop that fails pages like a failed start.
#
# A changed Quadlet is not the start pass's to apply: it starts inactive units
# only, so a merged definition on a running container would be a silent no-op.
# The stager's digest manifest is the release's baseline (SDLC #1286); a timer
# run copies the installed one before the refresh and recreates exactly the
# units whose files moved, plus every unit systemd says requires a changed one
# (a restart stops its dependents and does not bring them back). A changed
# `.network` is stopped with its containers, removed and recreated: its
# generated unit is a oneshot with RemainAfterExit, so a start while it is active
# never re-runs the create. The boot path restarts nothing, because nothing is
# running before its start pass.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"
# The repository's table reader; the installed copy sits beside log.sh.
_tsvlib=$self_dir/../lib/shell/tsv.bash
[[ -r $_tsvlib ]] || _tsvlib=$self_dir/lib/shell/tsv.bash
# shellcheck source=/dev/null
source "$_tsvlib"

name=${SYSEXT_NAME:?SYSEXT_NAME is unset}
repo=${SYSEXT_REPO:?SYSEXT_REPO is unset}
dir=${SYSEXT_DIR:-/var/lib/extensions}
asset=$name.sysext.raw
installed=$dir/$asset
# The release's Quadlet baseline (SDLC #1286): the stager writes it beside the
# unit lists, and the merge replaces the copy this run has to diff against.
quadlet_digests_file=${SYSEXT_QUADLET_DIGESTS_FILE:-/usr/share/homelab/sysext-quadlet-digests.txt}
base=https://github.com/$repo/releases/download/sysext-$name-latest
# An optional signed copy of this host's payload an image may ship. No image in
# this repository ships one today: the server fetches its extension at first boot
# and the edge's runtime comes from Materia. The boot path still installs and
# merges one when present, and the timer replaces it with the release on its
# first night.
baseline=${SYSEXT_BASELINE:-/usr/share/sysext-baseline.raw}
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
units_file=${SYSEXT_UNITS_FILE:-/usr/share/homelab/sysext-units.txt}
quadlets_file=${SYSEXT_QUADLETS_FILE:-/usr/share/homelab/sysext-quadlets.txt}
user_units_file=${SYSEXT_USER_UNITS_FILE:-/usr/share/homelab/sysext-user-units.txt}
linger_dir=${SYSEXT_LINGER_DIR:-/var/lib/systemd/linger}
runtime_base=${SYSEXT_RUNTIME_DIR:-/run/user}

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
  # release download here would hold every timer the extension ships behind the
  # network. The file on disk was checked against the published sha256 when it was
  # installed, and the merge still verifies its signature against the image's
  # trust store -- that is the check this path needs.
  #
  # A host with no file at all installs the baseline when its image provides
  # one, which took the same checks at image build: a first boot without the
  # network still has its plane before the session or the timers start. No
  # `.prev`: there is nothing it replaces, and the timer's first install creates
  # one. Written beside the live file and renamed, as the fetch path does.
  baseline_installed=0
  # Nothing merged is not a plane that failed to land: a host with no file and
  # no baseline (the laptop's normal first state) has nothing to probe, and
  # demanding a release there would page every boot.
  probe=0
  [[ -f $installed ]] && probe=1
  if [[ ! -f $installed && -s $baseline ]]; then
    install -d -m 0755 "$dir"
    install -m 0644 -- "$baseline" "$installed.new"
    mv -f -- "$installed.new" "$installed"
    baseline_installed=1
    probe=1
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
    # The operator's signal that this night published nothing new; the run does
    # not stop here, because the plane still has to be applied below.
    say "already at $want"
  else
    # Before .prev moves: a refused release must leave the installed plane and
    # its rollback copy exactly as they were.
    check_release "$work/$asset" || exit 1
    install -d -m 0755 "$dir"
    if [[ -f $installed ]]; then
      cp -a -- "$installed" "$installed.prev"
    fi
    # The merge replaces /usr, so the manifest this run diffs against has to be
    # read before it; after the refresh the live file is the release's own.
    if [[ -f $quadlet_digests_file ]]; then
      cp -- "$quadlet_digests_file" "$work/digests.before"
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
    probe_plane || exit 1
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
started=0 failed=0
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

# A retired name is a unit the tree dropped and the image's enable list could not
# remove (SDLC #1335): the /etc/systemd/system link outlived the unit file, and
# systemd skips a link to nothing, so nothing failed and nothing cleaned it. The
# list ships with the image; a run stops, disables and unlinks each name, and a
# refusal counts like a failed start so the run pages once.
retire_file=${SYSEXT_RETIRE_FILE:-/usr/share/homelab/sysext-retire.txt}
systemd_etc=${SYSEXT_SYSTEMD_ETC:-/etc/systemd/system}
if [[ -r $retire_file ]]; then
  retired_count=0
  retire_rows=$(tsv_rows "$retire_file" 2 2) || {
    warn "malformed retire list: $retire_file"
    exit 1
  }
  while IFS=$'\t' read -r retired since; do
    [[ -n $retired ]] || continue
    # The tree retired the name; the extension on disk may not have caught up.
    # Retiring one the merged plane still lists would unlink a unit that is the
    # live plane's, so the run leaves it to the release that drops it.
    if [[ -r $units_file ]] && grep -qxF -- "$retired" "$units_file"; then
      say "$retired is retired from the tree but still shipped; not touched"
      continue
    fi
    retired_count=$((retired_count + 1))
    # A template's own name is not a unit: systemd refuses it with "missing the
    # instance name" for a stop and for a disable alike, and a refusal counts, so
    # a retired `@.` name paged on every host that ever had one (2026-12-08,
    # apps-ingress@.service, which failed the boot unit). The instances are what
    # a stop or a disable reaches, so the name expands to the loaded ones, and a
    # template with none has nothing to do.
    targets=("$retired")
    case $retired in *@.*)
      targets=()
      while read -r target _; do
        [[ -n $target ]] || continue
        targets+=("$target")
      done < <(systemctl list-units --all --plain --no-legend \
        "${retired/@./@*}" 2>/dev/null || true)
      if ((${#targets[@]} == 0)); then
        say "$retired (retired $since) is a template with no instances"
      fi
      ;;
    esac
    for target in "${targets[@]}"; do
      rc=0
      timeout 60 systemctl stop "$target" || rc=$?
      # 5 is "Unit ... not loaded": PID 1 has no file for it, which is exactly the
      # state a retired name is in after the boot that dropped it.
      if ((rc == 0)); then
        say "$target (retired $since) is stopped"
      elif ((rc != 5)); then
        warn "$target (retired $since) did not stop"
        failed=$((failed + 1))
      fi
      rc=0
      timeout 60 systemctl disable "$target" || rc=$?
      # A name PID 1 cannot load answers "does not exist" with a nonzero status and
      # touches no link; anything else is a refusal worth the page. The status alone
      # cannot tell them apart, so ask PID 1 what it knows.
      if ((rc != 0)); then
        load_state=$(systemctl show -p LoadState --value "$target" 2>/dev/null || true)
        if [[ ${load_state:-} != not-found ]]; then
          warn "$target (retired $since) did not disable"
          failed=$((failed + 1))
        fi
      fi
    done
    # The link is the thing that outlives the file, so it goes by name: every
    # wants/requires directory the image could have written, symlinks only.
    while IFS= read -r link; do
      rm -f -- "$link"
      say "removed the retired link $link"
    done < <(find "$systemd_etc" -maxdepth 2 -type l -name "$retired" 2>/dev/null || true)
  done <<<"$retire_rows"
  say "retired names checked: $retired_count"
fi

# A reload makes a new unit visible and starts nothing, so a timer or oneshot the
# extension ships would sit inactive until the next boot -- the reboot the plane
# exists to remove. The extension names its own units; the image's tmpfiles wrote
# the wants symlinks that enable the ones meant to run, so `is-enabled` is the
# whole filter. A start that fails is reported and counted, never reverted: the
# merge this host verified stays in place, `.prev` stays beside it for the
# rollback, and the nonzero exit is what runs OnFailure and pages the operator.
# At boot the loadable set is one transaction instead of one start per unit: the
# machine is being filled and systemd orders the jobs by their own dependencies.
# generated_unit <quadlet file name>: the unit the generator writes for it. The
# same rule names the rows in infra/lib/sysext/stage.sh, which is the only place a
# manifest row becomes a unit; this pass maps a changed row back to that name.
# A kind added there has to be added here.
generated_unit() {
  local stem=${1%.*} kind=${1##*.}
  case $kind in
    container) printf '%s.service\n' "$stem" ;;
    build | image | kube | network | pod | volume) printf '%s-%s.service\n' "$stem" "$kind" ;;
    *) return 1 ;;
  esac
}
if [[ -r $units_file ]]; then
  # Every listed unit answers for itself before any of them runs. On the timer a
  # name that does not verify is a reason to start none -- the host is already
  # running; at boot it is a page and the rest still start, because this path is
  # what fills a machine whose timers are waiting behind it (SDLC #1345). The
  # merge is already in place either way, so this validates and pages -- the
  # nonzero exit runs OnFailure and `.prev` stays beside the installed image --
  # rather than rolling anything back.
  # The generated subset carries no unit file to read, so names in it are not
  # handed to the analyzer. It is its own file so that an updater from before
  # the split (which reads sysext-units.txt as one column) still works.
  declare -A generated=() bad=() skip=()
  if [[ -r $quadlets_file ]]; then
    while read -r name; do
      case $name in '' | '#'*) continue ;; esac
      generated["$name"]=1
    done <"$quadlets_file"
  fi
  while read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    # LoadState is the one question PID 1 answers for a shipped file and a
    # generated unit alike, so at boot every name is asked. A name it could not
    # load is a page, and the units it did load still start.
    if ((boot)); then
      load_state=$(systemctl show -p LoadState --value "$unit" 2>/dev/null || true)
      case ${load_state:-} in
        loaded) ;;
        masked)
          # The operator's decision, not a fault: the same skip `is-enabled`
          # gives a unit the image did not enable.
          say "$unit is masked; not started"
          skip["$unit"]=1
          continue
          ;;
        *)
          warn "$unit is not loaded (LoadState=${load_state:-unknown})"
          bad["$unit"]=1
          continue
          ;;
      esac
    fi
    # A Quadlet's unit is generated, not a file: systemd-analyze parses unit
    # files, and the name the stager lists for a Quadlet exists only after a
    # generator run. Verifying it aborts the pass with "Unit ... not found"
    # before anything starts, which is why the row carries the kind. At boot
    # LoadState has already answered for the name.
    if [[ -n ${generated["$unit"]:-} ]]; then
      if ((! boot)); then
        say "$unit is generated from a Quadlet, which systemd-analyze does not parse; not verified"
      fi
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
      bad["$unit"]=1
    }
  done <"$units_file"
  if ((${#bad[@]})); then
    if ((boot)); then
      warn "${#bad[@]} listed units are not usable; starting the rest"
      failed=$((failed + ${#bad[@]}))
    else
      warn "${#bad[@]} listed units do not verify; starting none of them"
      say "$merged"
      exit 1
    fi
  fi

  # A merge that replaced the plane can have changed a definition, and the start
  # pass starts inactive units only: a merged definition on a running container
  # would otherwise be a silent no-op until the next boot. `$work/digests.before`
  # is the manifest read before the refresh, so the diff is the old release
  # against the new, never the live file against itself. An absent baseline is
  # not "everything changed": an extension from before the manifest existed has
  # no comparable state, so the first run after this ships restarts nothing.
  #
  # The transaction is wider than the changed rows. systemd stops every unit that
  # Requires= a unit it stops and does not restart it, so a changed config seeder
  # would leave the agent fleet down; and a changed `.network`'s containers may
  # be image-shipped and absent from the manifest. `RequiredBy` is the authority
  # for both, and the release's own files add the manifest rows that name a
  # changed network. A unit that is not running is the start pass's.
  restart_units=()
  if ((replaced)) && [[ ! -f $work/digests.before ]]; then
    say "no Quadlet baseline to diff; restarting nothing"
  elif ((replaced)) && [[ ! -r $quadlet_digests_file ]]; then
    say "the release carries no Quadlet digest; restarting nothing"
  elif ((replaced)); then
    declare -A before=() unit_of=() changed=() take=() net_of=()
    before_rows=$(tsv_rows "$work/digests.before" 2 2) || {
      warn "malformed Quadlet baseline: $work/digests.before"
      exit 1
    }
    while IFS=$'\t' read -r path sum; do
      [[ -n $path ]] || continue
      before["$path"]=$sum
    done <<<"$before_rows"
    installed_rows=$(tsv_rows "$quadlet_digests_file" 2 2) || {
      warn "malformed Quadlet digest: $quadlet_digests_file"
      exit 1
    }
    while IFS=$'\t' read -r path sum; do
      [[ -n $path ]] || continue
      unit=$(generated_unit "${path##*/}") || continue
      unit_of["$path"]=$unit
      [[ ${before["$path"]:-} == "$sum" ]] && continue
      changed["$path"]=1
      take["$unit"]=1
      case $path in
        *.network)
          netname=${path##*/}
          net_of["$unit"]="systemd-${netname%.network}"
          ;;
      esac
    done <<<"$installed_rows"
    for path in "${!changed[@]}"; do
      case $path in *.network) ;; *) continue ;; esac
      network=${path##*/}
      for other in "${!unit_of[@]}"; do
        [[ $other == "$path" || ! -r $other ]] && continue
        while IFS= read -r line; do
          case $line in Network=*) ;; *) continue ;; esac
          value=${line#Network=}
          value=${value%%:*}
          if [[ $value == "$network" || $value == "${network%.network}" ]]; then
            take["${unit_of[$other]}"]=1
            break
          fi
        done <"$other"
      done
    done
    # The reverse dependency closure: a unit that Requires= a stopped one stops
    # with it, and a restart does not bring it back.
    queue=("${!take[@]}")
    while ((${#queue[@]})); do
      unit=${queue[0]}
      queue=("${queue[@]:1}")
      value=$(timeout 30 systemctl show -p RequiredBy --value "$unit" 2>/dev/null || true)
      read -r -a dependents <<<"$value"
      for dep in "${dependents[@]}"; do
        case $dep in '' | *.target | *.slice | *.timer | *.socket | *.path | *.mount | *.automount) continue ;; esac
        [[ -n ${take["$dep"]:-} ]] && continue
        take["$dep"]=1
        queue+=("$dep")
      done
    done
    for unit in "${!take[@]}"; do
      systemctl is-active --quiet "$unit" || continue
      restart_units+=("$unit")
    done
    if ((${#restart_units[@]})); then
      mapfile -t restart_units < <(printf '%s\n' "${restart_units[@]}" | LC_ALL=C sort)
      # A changed network cannot be applied by restarting its unit: the generated
      # one is a oneshot with no ExecStop, so a restart only re-runs `podman
      # network create --ignore` and the live network keeps its old definition.
      # Stop the containers first (netavark refuses a network in use), remove the
      # network, then start the network and the containers in one transaction so
      # systemd's ordering creates the network before them.
      network_units=()
      other_units=()
      for unit in "${restart_units[@]}"; do
        if [[ -n ${net_of["$unit"]:-} ]]; then
          network_units+=("$unit")
        else
          other_units+=("$unit")
        fi
      done
      if ((${#network_units[@]})); then
        recreated=1
        # Stop the network with its containers: the generated unit is a oneshot
        # with RemainAfterExit=yes and no ExecStop, so starting it while it is
        # still active is a no-op and its create never re-runs. A file with
        # NetworkDeleteOnStop=true removes the network on stop; the rm below
        # covers the rest and --ignore makes the two paths agree.
        stop_units=("${network_units[@]}")
        if ((${#other_units[@]})); then
          stop_units=("${other_units[@]}" "${network_units[@]}")
        fi
        timeout 600 systemctl stop "${stop_units[@]}" || recreated=0
        for unit in "${network_units[@]}"; do
          timeout 120 podman network rm --ignore "${net_of["$unit"]}" || recreated=0
        done
        timeout 600 systemctl start "${network_units[@]}" "${other_units[@]}" || recreated=0
        if ((recreated)); then
          say "recreated units (${#restart_units[@]}): ${restart_units[*]}"
        else
          warn "a changed network could not be recreated: ${restart_units[*]}"
          failed=$((failed + 1))
        fi
      elif timeout 600 systemctl restart "${restart_units[@]}"; then
        say "restarted units (${#restart_units[@]}): ${restart_units[*]}"
      else
        warn "a changed Quadlet did not restart: ${restart_units[*]}"
        failed=$((failed + 1))
      fi
    fi
  fi

  start_units=()
  while read -r unit; do
    case $unit in '' | '#'*) continue ;; esac
    [[ -n ${bad["$unit"]:-}${skip["$unit"]:-} ]] && continue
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
    # clone, a backup profile a repository sweep -- and this pass's bound would then
    # count a run that succeeded as a failed start and page for it (2026-12-03, the
    # first unattended merge exited 1 while the capture finished). The timer itself
    # is in the list and is started below.
    triggered=$(systemctl show -p TriggeredBy --value "$unit" 2>/dev/null || true)
    if [[ -n ${triggered// /} ]]; then
      say "$unit is started by $triggered; not started"
      continue
    fi
    # At boot the set is one transaction: nothing is running yet, and systemd
    # starting them together is what lets it order them by their own dependencies
    # instead of serializing a bound per unit.
    if ((boot)); then
      start_units+=("$unit")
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
  if ((boot)) && ((${#start_units[@]})); then
    # A transaction fails as a whole and the bound is on this wait like the
    # stops' is: a client that gives up leaves the jobs running. The exit status
    # is the one thing that always says the set did not come up -- a job
    # cancelled by a failed dependency, or a client whose bound ran out, leaves
    # no unit in `failed` -- so the transaction is counted once, the names
    # systemd did mark are named, and none of the set is counted started.
    if timeout 120 systemctl start "${start_units[@]}"; then
      started=$((started + ${#start_units[@]}))
    else
      warn "starting the set failed"
      failed=$((failed + 1))
      for unit in "${start_units[@]}"; do
        systemctl is-failed --quiet "$unit" && warn "$unit did not start"
      done
    fi
  fi
  say "units: $started started, $failed failed"
else
  say "no unit manifest at $units_file; nothing to start"
fi

# A user unit is not PID 1's to start: the extension ships it under
# /usr/lib/systemd/user, the image's tmpfiles fragment writes the wants link, and
# the owner's manager starts it at boot. A merge under a live host still needs a
# reload and a start (or a restart, when the merged tree replaced what is
# running), and `systemctl --user` answers only through that manager. The pass is
# best effort: a manager that is not up yet is what the wants link is for, and
# the boot path leaves it to the link.
if [[ -r $user_units_file ]]; then
  if ! command -v runuser >/dev/null; then
    warn "runuser is missing; the user units were not applied"
    failed=$((failed + 1))
  else
    user_units=()
    while read -r unit; do
      case $unit in '' | '#'*) continue ;; esac
      user_units+=("$unit")
    done <"$user_units_file"
    user_started=0
    user_failed=0
    for linger in "$linger_dir"/*; do
      [[ -e $linger ]] || continue
      user=${linger##*/}
      uid=$(id -u "$user" 2>/dev/null) || continue
      runtime=$runtime_base/$uid
      [[ -d $runtime/systemd ]] || continue
      if ! runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
        systemctl --user daemon-reload; then
        warn "$user: the user manager did not reload"
        user_failed=$((user_failed + 1))
        continue
      fi
      for unit in "${user_units[@]}"; do
        # A failed unit keeps its start budget across the merge, and a name that
        # did not exist at boot may already be in that state.
        runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
          systemctl --user reset-failed "$unit" >/dev/null 2>&1 || true
        active=0
        runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
          systemctl --user is-active --quiet "$unit" && active=1
        verb=start
        ((active && replaced)) && verb=try-restart
        if runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
          systemctl --user "$verb" "$unit"; then
          user_started=$((user_started + 1))
        else
          warn "$user: $unit did not $verb"
          user_failed=$((user_failed + 1))
        fi
      done
    done
    say "user units: $user_started started, $user_failed failed"
    failed=$((failed + user_failed))
  fi
else
  say "no user unit manifest at $user_units_file; nothing to start"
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
