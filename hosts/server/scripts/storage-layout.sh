#!/usr/bin/env bash
# The one storage table for smortress (SDLC #701, T6 of the data plane).
#
# Sourced by init-zpool, zfs-ready and restic-plane-common; never run on its
# own. The per-dataset rows below describe the host that boots today: data is
# laid out by kind, `raw/<group>` datasets hold the files the system exists to
# serve, `state/<app>` datasets hold the service state that cannot be rebuilt
# from them, and everything else under /var/lib is rebuildable. They stay
# operative until the migrations in SDLC #1380 land.
#
# The lifecycle tables at the bottom of this file are the target those
# migrations move onto: three lifecycle datasets, path classes, project quotas,
# the service table and the structural cache exclusion. T1 states them only;
# nothing here creates, mounts or moves a dataset.
#
# A unit is the current backup and restore unit: one application and the fixed
# set of datasets restored together. The target keeps the service as that unit
# but makes a run the consistency boundary.
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

pool=tank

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
  ["raw/repo-archive"]=/var/srv/repo-archive
  # The state root (SDLC #1380 T3): one dataset at /var/lib/state. Every state
  # service's contents live in a directory under it; only the tenant boundary
  # keeps a child dataset. The cache-bound state datasets below are moved by T2
  # and keep their old paths until that migration lands.
  ["state"]=/var/lib/state
  ["state/apps"]=/var/lib/state/apps
  ["state/immich-postgres"]=/var/lib/state/immich/postgres
  ["state/immich-dumps"]=/var/lib/state/immich/dumps
  # Immich's derived media: thumbnails, transcodes, upload staging, avatars and
  # its own database dumps. Rebuilt from the originals, so it is unrestored.
  ["state/immich-media"]=/var/lib/immich/media
  ["state/syncthing-config"]=/var/lib/state/syncthing/config
  ["state/opdshelf"]=/var/lib/state/opdshelf
  # Navidrome's database: playlists, play counts, users and shares, none of
  # which the library files regenerate.
  ["state/navidrome"]=/var/lib/state/navidrome
  # Agent deployments (SDLC #711): one state tree per gateway, and one for the
  # 15.4 GiB model file the personal gateway's server loads.
  ["state/agent-local"]=/var/lib/state/agent/local
  ["state/agent-general"]=/var/lib/state/agent/general
  ["state/agent-model"]=/var/lib/agent/model
  # The four API feeds (design #1204, #1267): finance and browsing pages live here
  # with the ledgers and absence history for all four; mail and calendar pages
  # are the raw datasets beside it. Absence history cannot be rebuilt from a
  # provider's current window, so it is state rather than a cache.
  ["state/agent-feeds"]=/var/lib/state/agent/feeds
  # The sidecar's audit log and Sieve mirror (SDLC #1266). The mirror is the
  # only copy this system keeps of a script, and the audit is append-only, so
  # both are state and one restore unit; nothing else on the host mounts it.
  ["state/agent-media"]=/var/lib/state/agent/media
)

#: Tests run this exact table against a scratch tree. Nothing on the host sets
#: it, and an empty value means the real roots.
if [[ -n ${STORAGE_MOUNT_ROOT:-} ]]; then
  for _layout_key in "${!dataset_mount[@]}"; do
    dataset_mount[$_layout_key]=$STORAGE_MOUNT_ROOT${dataset_mount[$_layout_key]}
  done
  unset _layout_key
fi

#: Parent datasets. A ZFS child cannot exist without its parent. `raw` and
#: `state` are both real datasets in `dataset_roots` now, so neither is a
#: namespace parent; the list stays for the datasets that still need one.
dataset_parents=(state)

#: Every table key in a deterministic order: data paths then state services.
#: Associative arrays have no order, and the per-unit paths are compared.
dataset_order=(raw/files raw/photos raw/books raw/music raw/wallpapers raw/git
  raw/email raw/calendar raw/repo-archive state state/apps state/immich-postgres
  state/immich-dumps
  state/immich-media
  state/syncthing-config state/opdshelf state/navidrome
  state/agent-local state/agent-general state/agent-model state/agent-feeds
  state/agent-media)

#: Keys that are actual ZFS datasets, in creation order. `raw` is the one
#: dataset for `/var/srv` (SDLC #1380 T4); its `raw/<group>` rows above are
#: directories inside it. The state services folded into `tank/state` in
#: SDLC #1380 T3, so a state key missing here is a directory inside the state
#: root dataset. `dataset_roots` is what init-zpool creates and what a readiness
#: unit probes; `dataset_order` is every path a unit or a Quadlet may name.
#: `state/apps` stays a child dataset because the tenant's ownership and quota
#: are a hard boundary; the two cache-bound state datasets keep their rows until
#: T2 moves them under the cache root.
dataset_roots=(raw state state/apps state/immich-media state/agent-model)

#: The dataset that holds a key's contents. A raw group is a directory inside
#: `tank/raw` and a state service is a directory inside `tank/state`; a key
#: absent here is its own dataset.
declare -gA dataset_root=(
  ["raw/files"]=raw
  ["raw/photos"]=raw
  ["raw/books"]=raw
  ["raw/music"]=raw
  ["raw/wallpapers"]=raw
  ["raw/git"]=raw
  ["raw/email"]=raw
  ["raw/calendar"]=raw
  ["raw/repo-archive"]=raw
  ["state/immich-postgres"]=state
  ["state/immich-dumps"]=state
  ["state/syncthing-config"]=state
  ["state/opdshelf"]=state
  ["state/navidrome"]=state
  ["state/agent-local"]=state
  ["state/agent-general"]=state
  ["state/agent-feeds"]=state
  ["state/agent-media"]=state
)

dataset_root_for() { printf '%s\n' "${dataset_root[$1]:-$1}"; }

#: The documented T4 merge order: smallest first, largest last. Photos (the
#: photo library) and music are the two biggest trees; photos, the largest, is
#: the final move. The migration measures the live `used` and uses this order
#: only to break a tie, so a host whose sizes disagree still moves its largest
#: dataset last.
raw_merge_order=(raw/calendar raw/email raw/wallpapers raw/repo-archive raw/git
  raw/books raw/files raw/music raw/photos)

#: A key's path below its dataset's mountpoint, empty for the dataset root
#: itself. Snapshots stage this subdirectory at the key's own stage path.
dataset_relative_for() { # key
  local path root
  path=$(mountpoint_real "$1") || return 1
  # The root mount may be a lifecycle root (`raw`) with no dataset_mount row,
  # so resolve it through dataset_mount_for rather than mountpoint_real.
  root=$(dataset_mount_for "$1") || return 1
  root=${root#"${STORAGE_MOUNT_ROOT:-}"}
  [[ $path != "$root" ]] || return 0
  printf '%s\n' "${path#"$root"/}"
}

#: Dataset quotas. Until the core datasets carry a refreservation, a bounded set
#: of writers is what stands between a full pool and a full disk. The tenant is
#: one of them, and each app gets its own project quota inside it
#: (hosts/server/scripts/apply-apps-quota.sh). The other is the GitHub capture:
#: it is the only unattended, internet-driven writer into a raw dataset, and it
#: is the only one whose size the operator does not choose.
declare -A dataset_quota=(
  ["state/apps"]=200G
  ["state/immich-media"]=100G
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
  # so a number here would hand /var/lib/state/apps to whoever holds it after the account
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

#: The ACL a directory gets from the raw/<group> row that still names its tree.
#: init-zpool and the T4 migration apply it after the chmod that re-derives the
#: mask; the row stays the one declaration of the grant.
path_acl_for() { # path
  local key
  key=$(dataset_for_path "$1") || return 0
  dataset_acl_for "$key"
}
path_acl_default_for() { # path
  local key
  key=$(dataset_for_path "$1") || return 0
  dataset_acl_default_for "$key"
}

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
  [[ $key == state || $key == state/* ]] && return 0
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
#: The state root itself is a container: each service's directory is restored by
#: its unit, and `state/apps` is the one child dataset with a unit of its own.
dataset_unrestored=(state/agent-model state/immich-media state)

#: Directories outside the state root that a remaining state dataset mounts
#: under. The state root is a dataset now, so its children need no host-side
#: parent; the two cache-bound datasets still do until T2 moves them.
state_parents=(/var/lib/immich /var/lib/agent)

#: Plain directories inside the state root, re-created by init-zpool after the
#: dataset is mounted: tmpfiles runs before the pool in the boot transaction, so
#: an entry there would land on the root filesystem and be hidden by the mount.
state_plain_dirs=(/var/lib/state/syncthing/versions)

dataset_name() { printf '%s/%s\n' "$pool" "$(dataset_root_for "$1")"; }
mountpoint_for() { printf '%s\n' "${dataset_mount[$1]:?unknown dataset key: $1}"; }

#: The root dataset for a key: `tank/raw` for every raw group, the key's own
#: dataset otherwise. `dataset_name` resolves through `dataset_root`, so this
#: spells the dataset that actually exists for a legacy per-group key.
dataset_root_name() { dataset_name "$(dataset_root_for "$1")"; }

#: The mountpoint of the dataset holding a key. The raw root is a lifecycle
#: mount, not a dataset_mount row, because the group rows are paths inside it.
#: It takes the same STORAGE_MOUNT_ROOT prefix the table applies to its rows.
dataset_root_mountpoint() { # dataset key
  case $1 in
    raw) printf '%s\n' "${STORAGE_MOUNT_ROOT:-}${lifecycle_mount[raw]}" ;;
    *) mountpoint_for "$1" ;;
  esac
}
dataset_mount_for() { dataset_root_mountpoint "$(dataset_root_for "$1")"; }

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

#: systemd instance name for a dataset key. `/` cannot appear in an instance.
#: State services share the root dataset's instance (`state`), so they are
#: ordered after one probe; a raw group keeps its own instance (`raw-files`)
#: because the Quadlets name it and zfs-ready maps it to `tank/raw` after the T4
#: merge; only the tenant child and the not-yet-migrated cache datasets keep
#: their own instances.
readiness_instance() {
  local root
  root=$(dataset_root_for "$1")
  case $root in
    raw) printf '%s\n' "${1//\//-}" ;;
    state) printf 'state\n' ;;
    *) printf '%s\n' "${root//\//-}" ;;
  esac
}

#: Lifecycle roots that already have a mount to prove. Cache is the only one in
#: the T2 migration; T3 and T4 attach state and raw and add their keys here.
lifecycle_ready=(cache)
is_lifecycle_ready() { # key
  local key
  for key in "${lifecycle_ready[@]}"; do
    [[ $1 == "$key" ]] && return 0
  done
  return 1
}

#: The mountpoint a readiness instance proves, for a per-dataset key or a
#: lifecycle root. Empty and non-zero for a key the table does not name.
readiness_mountpoint() { # key
  if [[ -n ${dataset_mount[$1]:-} ]]; then
    mountpoint_for "$1"
    return
  fi
  if is_lifecycle_ready "$1"; then
    printf '%s\n' "${lifecycle_mount[$1]:?no lifecycle mount for: $1}"
    return
  fi
  return 1
}

#: Dataset key from a readiness instance (`raw-files`, `state`, `state-apps`,
#: `cache`). A lifecycle root is its own instance because it has no slash; a
#: state service shares the root dataset's instance among the actual datasets.
readiness_key() {
  local instance=$1 key
  is_lifecycle_ready "$instance" && {
    printf '%s\n' "$instance"
    return 0
  }
  for key in "${dataset_roots[@]}"; do
    [[ $(readiness_instance "$key") == "$instance" ]] || continue
    printf '%s\n' "$key"
    return 0
  done
  return 1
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

# ---------------------------------------------------------------------------
# Target lifecycle layout (SDLC #1380, T1).
#
# The per-dataset tables above still drive init-zpool, zfs-ready, the checks and
# the Restic plane, so they must not change until T2..T4 migrate the host onto
# the roots below, in the order cache, state, raw. The tables here are the
# authoritative description those migrations and the run/service plane (T5,
# T6) are written against. Do not feed a lifecycle row to init-zpool: creating
# or mounting one is a migration step with a window and a rollback.
# ---------------------------------------------------------------------------

#: Lifecycle datasets in creation order. `raw`, `state` and `cache` are direct
#: children of the pool; `state/apps` is the one child dataset because the
#: tenant's ownership and quota are a hard boundary.
lifecycle_order=(raw state state/apps cache)
declare -A lifecycle_mount=(
  [raw]=/var/srv
  [state]=/var/lib/state
  ["state/apps"]=/var/lib/state/apps
  [cache]=/var/lib/cache
)
# Tests root the lifecycle roots in a scratch tree the same way they root the
# operative datasets; nothing on the host sets STORAGE_MOUNT_ROOT.
if [[ -n ${STORAGE_MOUNT_ROOT:-} ]]; then
  for _layout_key in "${!lifecycle_mount[@]}"; do
    lifecycle_mount[$_layout_key]=$STORAGE_MOUNT_ROOT${lifecycle_mount[$_layout_key]}
  done
  unset _layout_key
fi
declare -A lifecycle_class=(
  [raw]=raw
  [state]=state
  ["state/apps"]=state
  [cache]=cache
)
#: An entry here names a lifecycle dataset's parent; a missing key is a direct
#: child of the pool. Only the tenant boundary is allowed to nest.
declare -A lifecycle_parent=(
  ["state/apps"]=state
)

#: The deterministic plan a renderer prints: dataset, mountpoint and class in
#: creation order. Re-sourcing this file reproduces it byte for byte.
lifecycle_plan() {
  local key
  for key in "${lifecycle_order[@]}"; do
    printf '%s %s %s\n' \
      "$(dataset_name "$key")" \
      "${lifecycle_mount[$key]:?unknown lifecycle dataset: $key}" \
      "${lifecycle_class[$key]:?no class for lifecycle dataset: $key}"
  done
}

#: `/srv` is the same tree as `/var/srv` (the ostree symlink), so every lookup
#: canonicalises the alias before matching.
path_canonical() { # path
  local path=$1
  case $path in
    /srv | /srv/*) printf '/var/srv%s\n' "${path#/srv}" ;;
    *) printf '%s\n' "$path" ;;
  esac
}

#: What a path is for. The longest matching root wins. A path outside every
#: root is not storage this host owns.
declare -A path_class=(
  ["/var/srv"]=raw
  ["/var/lib/state"]=state
  ["/var/lib/cache"]=cache
)
path_class_for() { # path
  local path root best='' found=''
  path=$(path_canonical "$1")
  for root in "${!path_class[@]}"; do
    [[ $path == "$root" || $path == "$root"/* ]] || continue
    if [[ -z $best || ${#root} -gt ${#best} ]]; then
      best=$root
      found=${path_class[$root]}
    fi
  done
  [[ -n $best ]] || return 1
  printf '%s\n' "$found"
}

#: Raw paths an application may write user-facing content into; every other raw
#: path is immutable. State is application state and is writable by definition;
#: cache is rebuildable and never enters a snapshot.
declare -A path_mutability=(
  ["/var/srv/files"]=user-mutable
  ["/var/srv/photos"]=user-mutable
  ["/var/srv/books"]=user-mutable
  ["/var/srv/git"]=user-mutable
  ["/var/srv/email"]=user-mutable
  ["/var/srv/calendar"]=user-mutable
)
path_mutability_for() { # path
  local path root best='' found='' class
  path=$(path_canonical "$1")
  class=$(path_class_for "$path") || return 1
  case $class in
    raw)
      for root in "${!path_mutability[@]}"; do
        [[ $path == "$root" || $path == "$root"/* ]] || continue
        if [[ -z $best || ${#root} -gt ${#best} ]]; then
          best=$root
          found=${path_mutability[$root]}
        fi
      done
      printf '%s\n' "${found:-immutable}"
      ;;
    state) printf 'mutable\n' ;;
    cache) printf 'rebuildable\n' ;;
    *) return 1 ;;
  esac
}

#: Root ownership and mode. The defaults are the core owner and the mode the
#: tenant cannot read; `state/apps` is the tenant's own tree.
declare -A path_owner=(
  ["/var/srv/git"]=smores:smores
  ["/var/srv/repo-archive"]=smores:smores
  ["/var/srv/wallpapers"]=smores:smores
  ["/var/lib/state/apps"]=apps:apps
  # The cache root is shared: uid 1000's services read their own trees and the
  # tenant reaches its container storage under the same mount. The root and its
  # parents therefore stay root-owned and traversable; only the tenant's own
  # Podman storage is private to the tenant account.
  ["/var/lib/cache"]=root:root
  ["/var/lib/cache/agent"]=root:root
  ["/var/lib/cache/apps"]=root:root
  ["/var/lib/cache/immich"]=root:root
  ["/var/lib/cache/apps/containers"]=apps:apps
)
declare -A path_mode=(
  ["/var/lib/state/apps"]=0700
  ["/var/lib/cache"]=0755
  ["/var/lib/cache/agent"]=0755
  ["/var/lib/cache/apps"]=0755
  ["/var/lib/cache/immich"]=0755
  ["/var/lib/cache/apps/containers"]=0700
)
: "${path_owner_default:=1000:1000}"
: "${path_mode_default:=0750}"
path_owner_for() { printf '%s\n' "${path_owner[$(path_canonical "$1")]:-$path_owner_default}"; }
path_mode_for() { printf '%s\n' "${path_mode[$(path_canonical "$1")]:-$path_mode_default}"; }

#: Project quotas on directories, not datasets. The values bound what ZFS
#: accounts to the path's project; the appended per-app quotas stay in the
#: tenant plan. `cache/apps/containers` is the tenant's rootless Podman storage
#: and is bounded here rather than left to fill the cache root.
declare -A project_quota=(
  ["/var/lib/state/apps"]=200G
  ["/var/srv/repo-archive"]=50G
  ["/var/lib/cache/immich/media"]=100G
  ["/var/lib/cache/apps/containers"]=100G
)
project_quota_for() { printf '%s\n' "${project_quota[$(path_canonical "$1")]:-}"; }

#: Stable ZFS project ids for the directories that carry a project quota. They
#: are per dataset and outside the tenant plan's range; every cache path is under
#: the one `tank/cache` dataset, and the raw archive lives under `tank/raw`.
declare -A project_id=(
  ["/var/lib/cache/immich/media"]=7001
  ["/var/lib/cache/apps/containers"]=7002
  ["/var/srv/repo-archive"]=7010
)
project_id_for() { printf '%s\n' "${project_id[$(path_canonical "$1")]:-}"; }

#: The rebuildable trees the cache migration (SDLC #1380 T2) fills, keyed by
#: the tree it moves. Sources are the live paths the previous layout uses; the
#: targets are the cache paths the new units mount. `containers` is the tenant's
#: rootless Podman storage, moved last by the migration script.
declare -A cache_source_path=(
  [model]=/var/lib/agent/model
  ["immich-media"]=/var/lib/immich/media
  [valkey]=/var/lib/immich/valkey
  ["ml-cache"]=/var/lib/immich/ml-cache
)
declare -A cache_target_path=(
  [model]=/var/lib/cache/agent/model
  ["immich-media"]=/var/lib/cache/immich/media
  [valkey]=/var/lib/cache/immich/valkey
  ["ml-cache"]=/var/lib/cache/immich/ml-cache
  [containers]=/var/lib/cache/apps/containers
)
#: The documented move order: the model and Immich's derived trees first, the
#: tenant's container storage last, because a tenant converge may recreate its
#: store until the new storage config is in place.
cache_move_order=(model immich-media valkey ml-cache)
cache_source_for() { printf '%s\n' "${cache_source_path[$1]:?unknown cache source: $1}"; }
cache_target_for() { printf '%s\n' "${cache_target_path[$1]:?unknown cache target: $1}"; }

#: Where each operative dataset's contents land. This is the migration map: it
#: proves every tree this host holds has a target class before T2..T4 execute
#: the move.
declare -A dataset_target_path=(
  ["raw/files"]=/var/srv/files
  ["raw/photos"]=/var/srv/photos
  ["raw/books"]=/var/srv/books
  ["raw/music"]=/var/srv/music
  ["raw/wallpapers"]=/var/srv/wallpapers
  ["raw/git"]=/var/srv/git
  ["raw/email"]=/var/srv/email
  ["raw/calendar"]=/var/srv/calendar
  ["raw/repo-archive"]=/var/srv/repo-archive
  ["state"]=/var/lib/state
  ["state/apps"]=/var/lib/state/apps
  ["state/immich-postgres"]=/var/lib/state/immich/postgres
  ["state/immich-dumps"]=/var/lib/state/immich/dumps
  ["state/immich-media"]=/var/lib/cache/immich/media
  ["state/syncthing-config"]=/var/lib/state/syncthing/config
  ["state/opdshelf"]=/var/lib/state/opdshelf
  ["state/navidrome"]=/var/lib/state/navidrome
  ["state/agent-local"]=/var/lib/state/agent/local
  ["state/agent-general"]=/var/lib/state/agent/general
  ["state/agent-model"]=/var/lib/cache/agent/model
  ["state/agent-feeds"]=/var/lib/state/agent/feeds
  ["state/agent-media"]=/var/lib/state/agent/media
)
dataset_target_for() { printf '%s\n' "${dataset_target_path[$1]:?unknown dataset key: $1}"; }

#: The only roots a backup may walk. Cache is a lifecycle root on purpose, not
#: a backup root: excluding it by class is what keeps it out of every snapshot,
#: including the tenant's rebuildable container storage.
backup_roots=(/var/srv /var/lib/state)
cache_roots=(/var/lib/cache)
path_backed_up() { # path
  local class
  class=$(path_class_for "$(path_canonical "$1")") || return 1
  [[ $class != cache ]]
}

#: The stable paths a run snapshot exposes to a service. The first segment is
#: the lifecycle and the rest is the path inside that lifecycle root; cache has
#: no entry because it is never staged.
lifecycle_snapshot_roots=(
  /raw:/var/srv
  /state:/var/lib/state
)
snapshot_path_live() { # /raw/<group> or /state/<service>
  local path=$1 entry prefix live
  for entry in "${lifecycle_snapshot_roots[@]}"; do
    prefix=${entry%%:*}
    live=${entry#*:}
    [[ $path == "$prefix" || $path == "$prefix"/* ]] || continue
    printf '%s%s\n' "$live" "${path#"$prefix"}"
    return 0
  done
  return 1
}

#: Services in backup order, one restic snapshot each per run. A service names
#: stable snapshot paths, so a cache path can never enter the table. The service
#: set is the current restore-unit set: the migration must not lose a recovery
#: point, only stop tying it to a dataset.
services=(files photos books music wallpapers git apps repo-archive feeds agent-media
  agent-local agent-general)
declare -A service_paths=(
  [files]="/raw/files /state/syncthing"
  [photos]="/raw/photos /state/immich"
  [books]="/raw/books /state/opdshelf"
  [music]="/raw/music /state/navidrome"
  [wallpapers]="/raw/wallpapers"
  [git]="/raw/git"
  [apps]="/state/apps"
  ["repo-archive"]="/raw/repo-archive"
  [feeds]="/raw/email /raw/calendar /state/agent/feeds"
  ["agent-media"]="/state/agent/media"
  ["agent-local"]="/state/agent/local"
  ["agent-general"]="/state/agent/general"
)
#: A hook writes a consistent dump into the service's state tree before the
#: snapshot. A hook failure fails that service; the ZFS snapshot remains the
#: crash-consistent fallback.
declare -A service_hook=(
  [photos]=/usr/libexec/immich-dump
)
#: Default cadence. A raw-only service whose scan cannot fit the hourly budget
#: is marked daily and skipped by the hourly run.
declare -A service_cadence=(
  [music]=daily
  ["repo-archive"]=daily
)
: "${service_cadence_default:=hourly}"

service_paths_for() { # service
  local -a paths
  read -ra paths <<<"${service_paths[$1]:?unknown service: $1}"
  printf '%s\n' "${paths[@]}"
}
service_hook_for() { printf '%s\n' "${service_hook[$1]:-}"; }
service_cadence_for() { printf '%s\n' "${service_cadence[$1]:-$service_cadence_default}"; }

#: The deterministic service plan a renderer prints: name, cadence, snapshot
#: paths and an optional hook, one service per line.
service_plan() {
  local service path hook
  for service in "${services[@]}"; do
    printf '%s %s' "$service" "$(service_cadence_for "$service")"
    while IFS= read -r path; do
      printf ' %s' "$path"
    done < <(service_paths_for "$service")
    hook=$(service_hook_for "$service")
    [[ -z $hook ]] || printf ' %s' "$hook"
    printf '\n'
  done
}
