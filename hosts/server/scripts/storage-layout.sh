#!/usr/bin/env bash
# The one storage table for smortress (SDLC #701, T6 of the data plane).
#
# Sourced by init-zpool, zfs-ready and restic-plane-common; never run on its
# own. Data is laid out by kind: `raw/<group>` datasets hold the files the
# system exists to serve, and `state/<app>` datasets hold the service state
# that cannot be rebuilt from them. Everything else under /var/lib is
# rebuildable and has no dataset, no snapshot and no backup.
#
# A unit is the backup and restore unit: one application, and the fixed set of
# datasets restored together. One Restic snapshot names every dataset path in
# the unit, so a restore takes one point in time.
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

pool=smortress

#: Dataset key -> mountpoint. The key is `raw/<group>` or `state/<app>`, and
#: it is what a readiness unit and a snapshot path are named from. /srv is the
#: ostree symlink to /var/srv, so the mountpoint property is /var/srv/<group>
#: and either path works for a consumer.
declare -A dataset_mount=(
  ["raw/files"]=/var/srv/files
  ["raw/photos"]=/var/srv/photos
  ["raw/books"]=/var/srv/books
  ["raw/music"]=/var/srv/music
  ["raw/wallpapers"]=/var/srv/wallpapers
  ["raw/git"]=/var/srv/git
  # Mail and calendar pages are portable content in standard formats, so they
  # live in raw; the collector's ledgers and absence history stay in
  # state/agent-feeds (#1267).
  ["raw/email"]=/var/srv/email
  ["raw/calendar"]=/var/srv/calendar
  ["state/apps"]=/var/lib/apps
  ["raw/repo-archive"]=/var/srv/repo-archive
  ["state/immich-postgres"]=/var/lib/immich/postgres
  ["state/immich-dumps"]=/var/lib/immich/dumps
  # Immich's derived media: thumbnails, transcodes, upload staging, avatars and
  # its own database dumps. Rebuilt from the originals, so it is unrestored.
  ["state/immich-media"]=/var/lib/immich/media
  ["state/syncthing-config"]=/var/lib/syncthing/config
  ["state/opdshelf"]=/var/lib/opdshelf
  # Navidrome's database: playlists, play counts, users and shares, none of
  # which the library files regenerate.
  ["state/navidrome"]=/var/lib/navidrome
  # Agent deployments (SDLC #711): one state dataset per gateway, and one for the
  # 15.4 GiB model file the personal gateway's server loads.
  ["state/agent-local"]=/var/lib/agent/local
  ["state/agent-general"]=/var/lib/agent/general
  ["state/agent-model"]=/var/lib/agent/model
  # The four API feeds (design #1204, #1267): finance and browsing pages live here
  # with the ledgers and absence history for all four; mail and calendar pages
  # are the raw datasets beside it. Absence history cannot be rebuilt from a
  # provider's current window, so it is state rather than a cache.
  ["state/agent-feeds"]=/var/lib/agent/feeds
  # The sidecar's audit log and Sieve mirror (SDLC #1266). The mirror is the
  # only copy this system keeps of a script, and the audit is append-only, so
  # both are state and one restore unit; nothing else on the host mounts it.
  ["state/agent-media"]=/var/lib/agent/media
)

#: Tests run this exact table against a scratch tree. Nothing on the host sets
#: it, and an empty value means the real roots.
if [[ -n ${STORAGE_MOUNT_ROOT:-} ]]; then
  for _layout_key in "${!dataset_mount[@]}"; do
    dataset_mount[$_layout_key]=$STORAGE_MOUNT_ROOT${dataset_mount[$_layout_key]}
  done
  unset _layout_key
fi

#: Parent datasets. A ZFS child cannot exist without its parent, and neither
#: parent is mounted: `/` is a plain filesystem, so the `raw` and `state`
#: collections exist only as namespaces in the pool.
dataset_parents=(raw state)

#: Creation order. Associative arrays have no order, and a deterministic
#: init-zpool plan is what --print-plan and its test compare.
dataset_order=(raw/files raw/photos raw/books raw/music raw/wallpapers raw/git
  raw/email raw/calendar raw/repo-archive state/apps state/immich-postgres state/immich-dumps
  state/immich-media
  state/syncthing-config state/opdshelf state/navidrome
  state/agent-local state/agent-general state/agent-model state/agent-feeds
  state/agent-media)

#: Dataset quotas. Until the core datasets carry a refreservation, a bounded set
#: of writers is what stands between a full pool and a full disk. The tenant is
#: one of them, and each app gets its own project quota inside it
#: (hosts/server/scripts/apply-apps-quota.sh). The other is the GitHub capture:
#: it is the only unattended, internet-driven writer into a raw dataset, and it
#: is the only one whose size the operator does not choose.
declare -A dataset_quota=(
  ["state/apps"]=200G
  ["state/immich-media"]=100G
  ["raw/repo-archive"]=50G
)

#: Dataset root ownership and mode. Every core dataset belongs to uid 1000 and
#: is 0750, so the unprivileged tenant user cannot read application data; the
#: tenant's own dataset belongs to the tenant and is private to it.
declare -A dataset_root_owner=(
  # No container writes these, so the operator owns them outright. Without an
  # entry they take the numeric default, which is uid 1000 -- `core` on this
  # host, not the operator -- and init-zpool chowns every dataset root at each
  # boot, so the operator's access has to be re-applied by hand every time.
  ["raw/git"]=smores:smores
  ["raw/repo-archive"]=smores:smores
  ["raw/wallpapers"]=smores:smores
  # The tenant account by name, never by id: systemd-sysusers allocates the id,
  # so a number here would hand /var/lib/apps to whoever holds it after the account
  # is recreated. init-zpool resolves the name when it chowns, and the pool unit
  # is ordered After=systemd-sysusers.service for exactly that reason — it sets
  # DefaultDependencies=no, so nothing would otherwise order it there.
  ["state/apps"]=apps:apps
)
declare -A dataset_root_mode=(
  ["state/apps"]=0700
)
: "${dataset_root_owner_default:=1000:1000}"
: "${dataset_root_mode_default:=0750}"

#: What a consumer may do with a dataset. A `user-mutable` dataset carries
#: user-facing content that an application writes -- originals, uploads, standard
#: sidecars, synced edits -- so its mount may be read-write. Everything else is
#: `immutable`: source data whose every mount must be read-only, because a writable
#: mount is how an application can put its own state into the datasource.
#: The class is a property of the dataset, not of a consumer, so gaining a writer
#: never adds an entry here: only a tree that is itself user content does. It
#: applies to raw datasets only; every state/ dataset is application state and is
#: always mounted read-write.
declare -A dataset_mutability=(
  ["raw/files"]=user-mutable
  ["raw/photos"]=user-mutable
  ["raw/books"]=user-mutable
  ["raw/git"]=user-mutable
  ["raw/email"]=user-mutable
  ["raw/calendar"]=user-mutable
)
: "${dataset_mutability_default:=immutable}"

#: POSIX ACLs must survive the chmod below. ZFS deletes every non-trivial ACE on
#: chmod by default (aclmode=discard), and init-zpool re-runs that chmod on each
#: dataset root at every boot, so an ACL granting the operator access to a
#: container-owned tree would silently vanish on the next reboot.
dataset_acl_mode=passthrough

#: Datasets whose tree a container writes while the operator still owns it.
#: `aclmode=passthrough` keeps such a grant's *entries* across the chmod above,
#: not its effect: chmod re-derives the POSIX ACL mask, so a grant written once
#: reads back as `#effective:r-x` after the next boot. init-zpool therefore
#: applies these after its chmod, and the mask is part of the spec rather than
#: something it inherits.
declare -A dataset_root_acl=(
  # /srv/git is the operator's bare-repo tree and the general deployment edits it
  # (SDLC #995, #1009). uid 1000 is the container's contract, deliberately not a
  # name: the account behind it is an implementation detail of this host.
  ["raw/git"]='u:1000:rwX,m::rwx'
)
declare -A dataset_root_acl_default=(
  # So a repo the operator clones after the boot is writable without another pass.
  ["raw/git"]='d:u:1000:rwX,d:m::rwx'
)

dataset_owner_for() { printf '%s\n' "${dataset_root_owner[$1]:-$dataset_root_owner_default}"; }
dataset_mode_for() { printf '%s\n' "${dataset_root_mode[$1]:-$dataset_root_mode_default}"; }
dataset_acl_for() { printf '%s\n' "${dataset_root_acl[$1]:-}"; }
dataset_acl_default_for() { printf '%s\n' "${dataset_root_acl_default[$1]:-}"; }

dataset_mutability_for() { printf '%s\n' "${dataset_mutability[$1]:-$dataset_mutability_default}"; }

#: The dataset key whose mountpoint contains a path, in either /srv spelling.
#: The longest match wins, so a state dataset nested under a mountpoint is not
#: attributed to its parent. A path outside every dataset fails.
dataset_for_path() { # path
  local path=$1 key alias best='' found=''
  for key in "${dataset_order[@]}"; do
    while IFS= read -r alias; do
      [[ $path == "$alias" || $path == "$alias"/* ]] || continue
      if [[ -z $best || ${#alias} -gt ${#best} ]]; then
        best=$alias
        found=$key
      fi
    done < <(mountpoint_aliases "$key")
  done
  [[ -n $best ]] || return 1
  printf '%s\n' "$found"
}

#: Why one Quadlet Volume line breaks the table, or nothing when it obeys it.
#: A dataset that is not user-mutable may only be mounted read-only; a `/srv`
#: source must name a dataset; and a mount source must be a clean absolute path,
#: because `/var/./srv/music` would otherwise match neither rule.
dataset_volume_finding() { # volume-line
  local line=$1 source options='' key
  line=${line%"${line##*[![:space:]]}"}
  source=${line#Volume=}
  source=${source%%:*}
  [[ $line == *:*:* ]] && options=${line##*:}
  case $source in
    *//* | */./* | */../* | */. | */..)
      printf 'the source path is not clean'
      return 0
      ;;
  esac
  key=$(dataset_for_path "$source") || key=''
  if [[ -z $key ]]; then
    case $source in
      /srv | /srv/* | /var/srv | /var/srv/*) printf 'no dataset row covers it' ;;
    esac
    return 0
  fi
  [[ $key == state/* ]] && return 0
  [[ $(dataset_mutability_for "$key") == user-mutable ]] && return 0
  [[ ,$options, == *,ro,* ]] && return 0
  printf '%s is immutable' "$key"
}

#: True when a Volume line obeys the table; the finding function's output is the
#: reason a failure prints.
dataset_volume_allowed() { # volume-line
  [[ -z $(dataset_volume_finding "$1") ]]
}

#: Every mount in a directory of Quadlets that breaks the table, one finding per
#: line: `<file>: <volume line>: <reason>`. Empty output means every dataset is
#: mounted by its class. A volume passed through PodmanArgs is invisible to the
#: table, so that form is itself a finding.
dataset_mount_findings() { # quadlet-dir
  local dir=$1 q line finding args
  local -a quadlets=()
  while IFS= read -r q; do quadlets+=("$q"); done < <(find "$dir" -maxdepth 1 -name '*.container' -type f | sort)
  for q in "${quadlets[@]}"; do
    while IFS= read -r line; do
      if [[ $line == PodmanArgs=* ]]; then
        args=${line#PodmanArgs=}
        if [[ $args =~ (^|[[:space:]])--(mount|volume)(=|[[:space:]])|(^|[[:space:]])-v([[:space:]]|=) ]]; then
          printf '%s: %s: volumes must use Volume=\n' "$q" "$line"
        fi
        continue
      fi
      finding=$(dataset_volume_finding "$line")
      [[ -n $finding ]] && printf '%s: %s: %s\n' "$q" "$line" "$finding"
    done < <(grep -E '^(Volume|PodmanArgs)=' "$q" || true)
  done
}

#: Restore units, in backup order, and the datasets each one restores together.
declare -A unit_datasets=(
  [files]="raw/files state/syncthing-config"
  [photos]="raw/photos state/immich-postgres state/immich-dumps"
  [books]="raw/books state/opdshelf"
  [music]="raw/music state/navidrome"
  [wallpapers]="raw/wallpapers"
  [git]="raw/git"
  [apps]="state/apps"
  ["repo-archive"]="raw/repo-archive"
  # A gateway's state is its sessions, its memory and its skills: not derivable
  # from anything else on the host, so it is a recovery point. The model file is
  # not (see dataset_unrestored).
  ["agent-local"]="state/agent-local"
  ["agent-general"]="state/agent-general"
  # The feed's state is its ledgers and absence history; mail and calendar
  # pages are the raw datasets beside it. The four API sources are still the
  # only copy of what they hold, so the feed is a recovery point of its own
  # rather than riding on a gateway's state.
  ["feeds"]="raw/email raw/calendar state/agent-feeds"
  # The sidecar's dataset is its own recovery point: the Sieve mirror is the only
  # copy of a script this system keeps, and the audit log is append-only.
  ["agent-media"]="state/agent-media"
)
units=(files photos books music wallpapers git apps repo-archive feeds agent-media agent-local
  agent-general)

#: Datasets deliberately in no unit. state/agent-model holds one 15.4 GiB GGUF
#: blob that hosts/server/runbook.md, "Fetch the pinned model" re-downloads and verifies by
#: checksum: backing it up would put a reconstructable artefact in every Restic
#: snapshot and in R2, for no restore value at all. A restore that needs it runs
#: the fetch; the gateway cannot start without it, which is loud and correct.
dataset_unrestored=(state/agent-model state/immich-media)

#: Directories that must exist for the state datasets to mount. They are not
#: datasets themselves: a cache or a version history is rebuilt, not restored.
state_parents=(/var/lib/immich /var/lib/syncthing /var/lib/agent)

dataset_name() { printf '%s/%s\n' "$pool" "$1"; }
mountpoint_for() { printf '%s\n' "${dataset_mount[$1]:?unknown dataset key: $1}"; }

#: The real host path, even when the tests have rooted the table in a scratch
#: tree: the recorded snapshot path must not depend on STORAGE_MOUNT_ROOT.
mountpoint_real() { # key
  local mountpoint
  mountpoint=$(mountpoint_for "$1") || return 1
  printf '%s\n' "${mountpoint#"${STORAGE_MOUNT_ROOT:-}"}"
}

#: The two real dataset roots and where each appears inside a Restic snapshot:
#: the mountpoint with the real root replaced by the snapshot root. Raw data sits
#: at the snapshot top level; service state keeps its /var/lib subtree under
#: /lib. The recorded path is therefore the real path with one root swapped, and
#: no dataset needs a separate label.
snapshot_roots=("/var/srv:/" "/var/lib:/lib")

dataset_stage_path() { # key
  local mountpoint entry real snapshot rest
  mountpoint=$(mountpoint_real "$1") || return 1
  for entry in "${snapshot_roots[@]}"; do
    real=${entry%%:*}
    snapshot=${entry#*:}
    [[ $mountpoint == "$real"/* ]] || continue
    rest=${mountpoint#"$real"/}
    printf '%s/%s\n' "${snapshot%/}" "$rest"
    return 0
  done
  return 1
}

#: The inverse, driven by the same table: a new dataset needs no second entry.
dataset_for_stage_path() { # path
  local key
  for key in "${dataset_order[@]}"; do
    [[ $(dataset_stage_path "$key") == "$1" ]] && {
      printf '%s\n' "$key"
      return 0
    }
  done
  return 1
}

#: systemd instance name for a dataset key. `/` cannot appear in an instance,
#: and the leading segment is always raw or state, so the mapping is reversible.
readiness_instance() { printf '%s\n' "${1//\//-}"; }

#: Dataset key from a readiness instance (`raw-files`, `state-immich-postgres`).
readiness_key() {
  local instance=$1 kind=${1%%-*}
  [[ $instance == *-* && ($kind == raw || $kind == state) ]] || return 1
  printf '%s/%s\n' "$kind" "${instance#*-}"
}

#: Every dataset the given unit restores, one key per line.
unit_keys() {
  local key
  for key in ${unit_datasets[$1]:?unknown unit: $1}; do
    printf '%s\n' "$key"
  done
}

#: The unit's recorded path set as a JSON array. Raw datasets are the snapshot
#: root; state datasets are under /lib. The backend argument is unused: the
#: recorded path no longer carries the repository it landed in.
unit_paths_json() { # unit backend
  local -a paths
  local key
  for key in $(unit_keys "$1"); do
    paths+=("$(dataset_stage_path "$key")")
  done
  if ((${#paths[@]} == 0)); then
    printf '[]\n'
    return 0
  fi
  jq -cn --args '$ARGS.positional' -- "${paths[@]}"
}

#: Every path a consumer may name for a dataset. `/srv` is a symlink to
#: `/var/srv`, so a Quadlet may mount either spelling; a check that compares a
#: volume path to the table must accept both.
mountpoint_aliases() { # key
  local mountpoint
  mountpoint=$(mountpoint_for "$1")
  printf '%s\n' "$mountpoint"
  case $mountpoint in
    */var/srv/*) printf '%s\n' "${mountpoint/\/var\/srv//srv}" ;;
  esac
}
