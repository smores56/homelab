#!/usr/bin/env bash
# The one storage table for smortress (SDLC #701, T6 of the data plane).
#
# Sourced by init-zpool, zfs-ready, the migration scripts and the backup
# profile renderer; never run on its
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
  # Mail and calendar pages are portable content in standard formats, so they
  # live in raw; the collector's ledgers and absence history stay in
  # state/agent-feeds (#1267).
  ["raw/email"]=/var/srv/email
  ["raw/calendar"]=/var/srv/calendar
  ["raw/github"]=/var/srv/github
  # The state root (SDLC #1380 T3): one dataset at /var/lib/state. Every state
  # service's contents live in a directory under it.
  ["state"]=/var/lib/state
  ["state/immich-postgres"]=/var/lib/state/immich/postgres
  ["state/immich-dumps"]=/var/lib/state/immich/dumps
  ["state/syncthing-config"]=/var/lib/state/syncthing/config
  ["state/opdshelf"]=/var/lib/state/opdshelf
  # Beszel's hub database: users, systems, alert settings and history. The
  # agent's state is a fingerprint on the cache root, rebuilt at will.
  ["state/beszel"]=/var/lib/state/beszel
  # Navidrome's database: playlists, play counts, users and shares, none of
  # which the library files regenerate.
  ["state/navidrome"]=/var/lib/state/navidrome
  # Agent deployments (SDLC #711): one state tree per gateway.
  ["state/agent-local"]=/var/lib/state/agent/local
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
dataset_order=(raw/files raw/photos raw/books raw/music raw/wallpapers
  raw/email raw/calendar raw/github state state/immich-postgres
  state/immich-dumps state/syncthing-config state/opdshelf state/beszel
  state/navidrome state/agent-local state/agent-feeds state/agent-media)

#: Keys that are actual ZFS datasets, in creation order. `raw` is the one
#: dataset for `/var/srv` (SDLC #1380 T4); its `raw/<group>` rows above are
#: directories inside it. The state services folded into `tank/state` in
#: SDLC #1380 T3, so a state key missing here is a directory inside the state
#: root dataset. `dataset_roots` is what init-zpool creates and what a readiness
#: unit probes; `dataset_order` is every path a unit or a Quadlet may name.
#: `cache` is a lifecycle root created here with no dataset_mount row, so it is
#: never staged or restored.
dataset_roots=(raw state cache)

#: The dataset that holds a key's contents. A raw group is a directory inside
#: `tank/raw` and a state service is a directory inside `tank/state`; a key
#: absent here is its own dataset.
declare -gA dataset_root=(
  ["raw/files"]=raw
  ["raw/photos"]=raw
  ["raw/books"]=raw
  ["raw/music"]=raw
  ["raw/wallpapers"]=raw
  ["raw/email"]=raw
  ["raw/calendar"]=raw
  ["raw/github"]=raw
  ["state/immich-postgres"]=state
  ["state/immich-dumps"]=state
  ["state/syncthing-config"]=state
  ["state/opdshelf"]=state
  ["state/beszel"]=state
  ["state/navidrome"]=state
  ["state/agent-local"]=state
  ["state/agent-feeds"]=state
  ["state/agent-media"]=state
)

dataset_root_for() { printf '%s\n' "${dataset_root[$1]:-$1}"; }

#: The documented T4 merge order: smallest first, largest last. Photos (the
#: photo library) and music are the two biggest trees; photos, the largest, is
#: the final move. The migration measures the live `used` and uses this order
#: only to break a tie, so a host whose sizes disagree still moves its largest
#: dataset last.
raw_merge_order=(raw/calendar raw/email raw/wallpapers raw/github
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
#: of writers is what stands between a full pool and a full disk. A row here
#: bounds a whole dataset; the writers whose size the operator does not choose
#: are bounded per directory with `project_quota` instead, so nothing sets one
#: here today.
declare -A dataset_quota=()

#: Dataset root ownership and mode. The personal data plane belongs to the
#: operator; the assistant's state dataset belongs to the assistant. Other core
#: datasets stay on uid 1000.
declare -A dataset_root_owner=(
  # The operator owns /srv now that the agents are sealed on their own UIDs.
  # The services that read it get ACLs below, not the tree itself. The root's
  # own owner/mode are the lifecycle path table's.
  ["raw/files"]=smores:smores
  ["raw/photos"]=smores:smores
  ["raw/books"]=smores:smores
  ["raw/music"]=smores:smores
  ["raw/email"]=smores:smores
  ["raw/calendar"]=smores:smores
  ["raw/github"]=smores:smores
  ["raw/wallpapers"]=smores:smores
  # The assistant is its own principal, not the shared application uid 1000.
  ["state/agent-local"]=assistant:assistant
  # The hub runs as root with every capability dropped, so its state directory
  # must be root-owned: a uid-1000 directory at 0750 would make SQLite's open
  # fail with EACCES. The backup and restore drivers run as root too.
  ["state/beszel"]=root:root
  # The operator is named rather than numbered: systemd-sysusers allocates the
  # id, so a number here would go stale. init-zpool resolves the name when it
  # chowns, and the pool unit is ordered After=systemd-sysusers.service for
  # exactly that reason — it sets DefaultDependencies=no, so nothing would
  # otherwise order it there.
)
declare -A dataset_root_mode=()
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
  ["raw/email"]=user-mutable
  ["raw/calendar"]=user-mutable
  ["raw/github"]=user-mutable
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
  # The assistant reads the data plane; Syncthing and the application plane
  # keep the uid-1000 write/read they already had. The agent has no entry.
  ["raw/files"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
  ["raw/books"]="u:assistant:rX,u:core:rwX,u:smores:rX"
  ["raw/photos"]="u:assistant:rX,u:core:rwX,u:smores:rX"
  ["raw/music"]="u:assistant:rX,u:core:rX,u:smores:rX"
  ["raw/email"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
  ["raw/calendar"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
)
declare -A dataset_root_acl_default=(
  ["raw/files"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
  ["raw/books"]="u:assistant:rX,u:core:rwX,u:smores:rX"
  ["raw/photos"]="u:assistant:rX,u:core:rwX,u:smores:rX"
  ["raw/music"]="u:assistant:rX,u:core:rX,u:smores:rX"
  ["raw/email"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
  ["raw/calendar"]="u:assistant:rX,u:core:rwX,u:smores:rwX"
)
#: Per-path overrides applied after the dataset ACL: the assistant's two write
#: targets, the owner's read of the assistant state, and the collector feed the
#: assistant reads.
declare -A path_acl=(
  ["/var/srv/files/todos"]="u:assistant:rwX,u:core:rwX,u:smores:rwX"
  ["/var/srv/files/notes"]="u:assistant:rwX,u:core:rwX,u:smores:rwX"
  ["/var/lib/state/agent/feeds"]="u:assistant:rX"
)
declare -A path_acl_default=(
  ["/var/srv/files/todos"]="u:assistant:rwX,u:core:rwX,u:smores:rwX"
  ["/var/srv/files/notes"]="u:assistant:rwX,u:core:rwX,u:smores:rwX"
  ["/var/lib/state/agent/feeds"]="u:assistant:rX"
)

#: A lifecycle root has no dataset table row: its owner and mode are the path
#: table's. The shared cache root is root:root 0755, while the dataset default
#: would chown it to the tenant and chmod it 0750 at every boot.
dataset_owner_for() { # dataset key
  local mountpoint
  if [[ -n ${lifecycle_mount[$1]:-} ]]; then
    mountpoint=$(dataset_root_mountpoint "$1")
    path_owner_for "${mountpoint#"${STORAGE_MOUNT_ROOT:-}"}"
    return 0
  fi
  printf '%s\n' "${dataset_root_owner[$1]:-$dataset_root_owner_default}"
}
dataset_mode_for() { # dataset key
  local mountpoint
  if [[ -n ${lifecycle_mount[$1]:-} ]]; then
    mountpoint=$(dataset_root_mountpoint "$1")
    path_mode_for "${mountpoint#"${STORAGE_MOUNT_ROOT:-}"}"
    return 0
  fi
  printf '%s\n' "${dataset_root_mode[$1]:-$dataset_root_mode_default}"
}
dataset_acl_for() { printf '%s\n' "${dataset_root_acl[$1]:-}"; }
dataset_acl_default_for() { printf '%s\n' "${dataset_root_acl_default[$1]:-}"; }

#: A per-path override wins over the dataset grant; otherwise the path takes its
#: dataset's row. init-zpool and the T4 migration apply these after the chmod
#: that re-derives the mask, so the entry and its effect stay together.
path_acl_for() { # path
  local path key
  path=$(path_canonical "$1")
  if [[ -n ${path_acl[$path]:-} ]]; then
    printf '%s\n' "${path_acl[$path]}"
    return 0
  fi
  key=$(dataset_for_path "$path") || return 0
  dataset_acl_for "$key"
}
path_acl_default_for() { # path
  local path key
  path=$(path_canonical "$1")
  if [[ -n ${path_acl_default[$path]:-} ]]; then
    printf '%s\n' "${path_acl_default[$path]}"
    return 0
  fi
  key=$(dataset_for_path "$path") || return 0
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

#: The operator's session state (features/home-state). `/var/home` is a
#: root-filesystem path: no dataset row covers it and no project quota can bound
#: it, so this class names the two heaps nobody can reproduce, the growth bound
#: each must stay under and the capture directory its state lands in under the
#: pooled state root. A row's value is `<bound> <capture>`; the bound is what the
#: access check measures, and the capture is what the home capture unit copies
#: (tasks/capture-home-state). Keep the class small: a derived path or a tree
#: already symlinked into a backed-up raw tree stays out, and
#: `home_state_refusal` is the reason the check prints when it refuses one.
declare -A home_state=(
  # Zellij's resurrection data: layouts, scrollback and the session snapshot.
  # Nothing else on the host can regenerate a session, so it is the one cache
  # that is operator state.
  ["/var/home/smores/.cache/zellij"]="2G /var/lib/state/home/zellij-cache"
  # The web terminal's login token database (`tokens.db`, 0600 in its own
  # directory). A token is cheap to re-mint but every browser session holding one
  # dies with the store, so the capture returns it rather than the operator
  # re-enrolling.
  ["/var/home/smores/.local/share/zellij"]="256M /var/lib/state/home/zellij-tokens"
)

#: The operator home the class is rooted at. Nothing on the host sets it; a test
#: roots a scratch home the same way `STORAGE_MOUNT_ROOT` roots the datasets, so
#: the access check can measure a fixture without touching the live one.
home_state_root=${HOME_STATE_ROOT:-/var/home/smores}
if [[ -n ${HOME_STATE_ROOT:-} && $home_state_root != /var/home/smores ]]; then
  for _home_key in "${!home_state[@]}"; do
    home_state["$home_state_root${_home_key#/var/home/smores}"]=${home_state[$_home_key]}
    unset 'home_state[$_home_key]'
  done
  unset _home_key
fi

#: The capture root the rows land under. A test roots it in a scratch tree so the
#: capture program can be driven without writing the live dataset; on the host it
#: is the one pooled path the class names.
home_state_capture_root=${HOME_STATE_CAPTURE_ROOT:-/var/lib/state/home}
if [[ -n ${HOME_STATE_CAPTURE_ROOT:-} && $home_state_capture_root != /var/lib/state/home ]]; then
  for _home_key in "${!home_state[@]}"; do
    _home_row=${home_state[$_home_key]}
    home_state[$_home_key]="${_home_row%% *} $home_state_capture_root${_home_row#* /var/lib/state/home}"
  done
  unset _home_key _home_row
fi

#: The class row that contains a path, as `<row><TAB><bound> <capture>`. The
#: longest row wins, so a nested row is not attributed to its parent. A path
#: under `/var/home` outside every row fails.
home_state_row_for() { # path
  local path root best='' found=''
  path=$(path_canonical "$1")
  for root in "${!home_state[@]}"; do
    [[ $path == "$root" || $path == "$root"/* ]] || continue
    if [[ -z $best || ${#root} -gt ${#best} ]]; then
      best=$root
      found=${home_state[$root]}
    fi
  done
  [[ -n $best ]] || return 1
  printf '%s\t%s\n' "$best" "$found"
}

home_state_bound_for() { # path
  local row
  row=$(home_state_row_for "$1") || return 1
  row=${row#*$'\t'}
  printf '%s\n' "${row%% *}"
}

home_state_capture_for() { # path
  local row
  row=$(home_state_row_for "$1") || return 1
  row=${row#*$'\t'}
  printf '%s\n' "${row#* }"
}

#: True when a directory has a declared row at or beneath it. A unit names an
#: XDG root (`%h/.cache`), not the heap it keeps there, so coverage is a prefix
#: test in this direction: no row beneath the root means the capture would miss
#: whatever the unit writes.
home_state_covered_by() { # dir
  local dir=$1 row
  dir=$(path_canonical "$dir")
  for row in "${!home_state[@]}"; do
    [[ $row == "$dir" || $row == "$dir"/* ]] && return 0
  done
  return 1
}

#: Why a path must not enter the class, or nothing when it may. These are the
#: kinds the design keeps out: derived state a toolchain rebuilds, a tree that is
#: a symlink into a backed-up raw dataset, and the clone root and file plane,
#: which are not session state. The names are checked even where no home exists,
#: because the access check runs in CI too.
home_state_refusal() { # path
  local path target
  path=$(path_canonical "$1")
  case $path in
    "$home_state_root/.local/bin" | "$home_state_root/.local/bin/"* | \
      "$home_state_root/.local/share/mise" | "$home_state_root/.local/share/mise/"*)
      printf 'derived from the toolchain, not operator state'
      return 0
      ;;
    "$home_state_root/.ssh" | "$home_state_root/.ssh/"*)
      printf 'out of scope: an ssh decision, neither captured nor restored'
      return 0
      ;;
    "$home_state_root/Repos" | "$home_state_root/Repos/"*)
      printf 'out of scope: the clone root is remote-backed, not session state'
      return 0
      ;;
    "$home_state_root/Sync" | "$home_state_root/Sync/"*)
      printf 'out of scope: the file plane is not in the account on this host'
      return 0
      ;;
  esac
  target=$(readlink -f -- "$1" 2>/dev/null) || target=''
  case $target in
    /var/srv/files | /var/srv/files/*)
      printf 'a symlink into raw/files, which is already backed up'
      return 0
      ;;
  esac
}

#: A size in the table's human form (`2G`, `256M`) as bytes. A bare number is
#: already bytes, which is what `du -sb` and the tests hand the finding.
home_state_bytes() { # size
  local size=$1 number unit factor
  case $size in
    '') return 1 ;;
    *[!0-9]*)
      unit=${size: -1}
      number=${size%?}
      [[ $number =~ ^[0-9]+$ ]] || return 1
      case $unit in
        K) factor=1024 ;;
        M) factor=1048576 ;;
        G) factor=1073741824 ;;
        T) factor=1099511627776 ;;
        *) return 1 ;;
      esac
      printf '%s\n' $((number * factor))
      ;;
    *) printf '%s\n' "$size" ;;
  esac
}

#: Why a path under `/var/home` is outside the bounded class, or nothing when it
#: is inside it. An unlisted path is a finding with or without a size; a listed
#: path is one only when its measured size exceeds the row's bound. A path
#: outside `/var/home` belongs to another class and is not this function's
#: business.
home_state_finding() { # path [size]
  local path=$1 size=${2:-} row bound refusal
  path=$(path_canonical "$path")
  case $path in
    "$home_state_root" | "$home_state_root/"*) ;;
    *) return 0 ;;
  esac
  if ! row=$(home_state_row_for "$path"); then
    refusal=$(home_state_refusal "$path")
    printf '%s is %s' "$path" "${refusal:-not a declared home_state path}"
    return 0
  fi
  [[ -n $size ]] || return 0
  bound=$(home_state_bound_for "$path")
  if (($(home_state_bytes "$size") > $(home_state_bytes "$bound"))); then
    printf '%s is %s, over its %s bound' "$path" "$size" "$bound"
  fi
  return 0
}

#: Host write roots: places a unit or a script may write that are neither a
#: dataset nor a restore unit. This is an inventory, not a sandbox: the walk
#: below sees a literal path in a unit directive or a script's `--volume`, and
#: nothing else -- a computed path, a shell line in ExecStartPost and a podman
#: invocation outside hosts/server/scripts/* stay invisible.
declare -A host_write_roots=(
  # Control-plane state: the pre-update record and the host's secret ciphertext.
  # None of it is application data a restore unit walks, and none of it is a
  # dataset the pool can stage.
  ["/var/lib/homelab"]=control
  # The local Restic repositories on the ext4 backup devices. They are the
  # destination a restore reads, not a source a restore unit writes, and the
  # mount units own the device, not ZFS.
  ["/var/lib/restic"]=repository
  # resticprofile's scratch cache, declared with CacheDirectory=. It is rebuildable, so
  # it is neither a dataset nor something a restore unit would recover.
  ["/var/cache/restic"]=cache
  # Materia's runtime state: the source clone and last-applied revision, the
  # config directory, the Quadlet and unit trees it writes, and the two host
  # control sockets it talks to. None is application data a restore unit walks.
  ["/var/lib/materia"]=control
  ["/etc/materia"]=control
  ["/etc/containers/systemd"]=control
  ["/etc/systemd/system"]=control
  ["/run/dbus"]=control
  ["/run/podman"]=control
)

#: Real writes outside every root above that are not storage: /boot and /sysroot
#: are the bootc deployment image-update writes, /tmp and /var/tmp are
#: scratch. Naming them is the allowance, not a silent exclusion.
#: `/run/homelab/secrets` (a tmpfs sops-decrypt rebuilds every boot) and
#: `/etc/{luks,crypttab}` (provisioning) are deliberately outside this table.
declare -A host_write_allowance=(
  ["/boot"]=image-update
  ["/sysroot"]=image-update
  ["/tmp"]=scratch
  ["/var/tmp"]=scratch
)

#: The class a host write root gives a path, longest match wins.
host_write_root_for() { # path
  local path root best='' found=''
  path=$(path_canonical "$1")
  for root in "${!host_write_roots[@]}"; do
    [[ $path == "$root" || $path == "$root"/* ]] || continue
    if [[ -z $best || ${#root} -gt ${#best} ]]; then
      best=$root
      found=${host_write_roots[$root]}
    fi
  done
  [[ -n $best ]] || return 1
  printf '%s\n' "$found"
}

#: The allowance a path falls under, longest match wins.
host_write_allowance_for() { # path
  local path root best='' found=''
  path=$(path_canonical "$1")
  for root in "${!host_write_allowance[@]}"; do
    [[ $path == "$root" || $path == "$root"/* ]] || continue
    if [[ -z $best || ${#root} -gt ${#best} ]]; then
      best=$root
      found=${host_write_allowance[$root]}
    fi
  done
  [[ -n $best ]] || return 1
  printf '%s\n' "$found"
}

#: True when a path is a declared write location. A write must sit under a
#: dataset mount, a lifecycle mount, a host write root or the operator's home.
host_write_allowed() { # path
  local path root mount
  path=$(path_canonical "$1")
  [[ $path == /var/home || $path == /var/home/* ]] && return 0
  host_write_root_for "$path" >/dev/null && return 0
  host_write_allowance_for "$path" >/dev/null && return 0
  dataset_for_path "$path" >/dev/null && return 0
  for root in "${lifecycle_order[@]}"; do
    mount=$(dataset_root_mountpoint "$root")
    [[ $path == "$mount" ]] && return 0
    # Cache is the lifecycle root with no dataset rows: every tree under it is
    # rebuildable. Raw and state name their subtrees in dataset_order, so an
    # unlisted /srv path is not covered by the raw root.
    [[ ${lifecycle_class[$root]:-} == cache && $path == "$mount"/* ]] && return 0
  done
  return 1
}

#: Why a path is not a declared write location, or nothing when it is. This is
#: the reason a unit or script finding prints.
write_path_finding() { # path
  local path=$1
  path=$(path_canonical "$path")
  host_write_allowed "$path" && return 0
  printf '%s is not a declared write root' "$path"
}

#: One logical systemd line per output line: continuations joined, comment
#: lines skipped. A comment in the middle of a continuation leaves the buffer
#: intact, which is how a unit with a note between arguments reads.
unit_logical_lines() { # file
  local line buf=''
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line#"${line%%[![:space:]]*}"}
    case $line in
      \#* | \;*) continue ;;
    esac
    if [[ $line == *\\ ]]; then
      buf+=${line%\\}' '
      continue
    fi
    printf '%s%s\n' "$buf" "$line"
    buf=''
  done <"$1"
  [[ -z $buf ]] || printf '%s\n' "$buf"
}

#: The volume flags a podman command line carries, as `<flag><TAB><spec>`. The
#: forms are the ones this repository uses; a variable in an argument names no
#: path here, so a computed mount stays invisible.
podman_volume_specs() { # command-line
  local line=$1 i
  local -a args
  line=${line//--volume=/--volume }
  line=${line//--mount=/--mount }
  line=${line//-v=/-v }
  read -ra args <<<"$line"
  for ((i = 0; i < ${#args[@]}; i++)); do
    case ${args[$i]} in
      --volume | -v | --mount)
        [[ -n ${args[$((i + 1))]:-} ]] || continue
        printf '%s\t%s\n' "${args[$i]}" "${args[$((i + 1))]}"
        ((i++))
        ;;
    esac
  done
}

#: The host source a volume spec writes, or nothing when it is read-only, a
#: named volume, or not an absolute host path. `kind` is --volume (the default)
#: or --mount.
volume_host_source() { # spec [kind]
  local spec=$1 kind=${2:---volume} source opts f
  local -a fields
  spec=${spec//\"/}
  spec=${spec//\'/}
  if [[ $kind == --mount ]]; then
    local type='' src='' ro=0
    IFS=, read -ra fields <<<"$spec"
    for f in "${fields[@]}"; do
      case $f in
        type=*) type=${f#type=} ;;
        source=* | src=*) src=${f#*=} ;;
        ro | readonly | ro=* | readonly=*) ro=1 ;;
      esac
    done
    [[ $type == bind && $ro -eq 0 && $src == /* ]] || return 0
    printf '%s\n' "$src"
    return 0
  fi
  [[ $spec == *:* ]] || return 0
  source=${spec%%:*}
  opts=${spec##*:}
  [[ $source == /* ]] || return 0
  [[ ,$opts, == *,ro,* || ,$opts, == *,readonly,* ]] && return 0
  printf '%s\n' "$source"
}

#: Every write a unit performs outside a declared root, one finding per line:
#: `<file>: <line>: <reason>`. The walk covers the write-bearing systemd
#: directives, Quadlet volumes and the podman argv of ExecStart lines. Read-only
#: sources are not writes and are skipped.
unit_write_findings() { # unit-dir...
  local file line directive values value path finding spec flag
  local -a paths
  while IFS= read -r file; do
    while IFS= read -r line; do
      case $line in
        Volume=*)
          path=$(volume_host_source "${line#Volume=}") || path=''
          [[ -z $path ]] && continue
          finding=$(write_path_finding "$path")
          [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          ;;
        ReadWritePaths=*)
          values=${line#ReadWritePaths=}
          read -ra paths <<<"$values"
          for value in "${paths[@]}"; do
            value=${value#-}
            [[ $value == /* ]] || continue
            finding=$(write_path_finding "$value")
            [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          done
          ;;
        StateDirectory=* | CacheDirectory=*)
          directive=${line%%=*}
          values=${line#*=}
          read -ra paths <<<"$values"
          for value in "${paths[@]}"; do
            value=${value#-}
            value=${value%%:*}
            case $directive in
              StateDirectory) path=/var/lib/$value ;;
              CacheDirectory) path=/var/cache/$value ;;
            esac
            [[ $value == /* ]] && path=$value
            finding=$(write_path_finding "$path")
            [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          done
          ;;
        WorkingDirectory=*)
          path=${line#WorkingDirectory=}
          path=${path#-}
          [[ $path == /* ]] || continue
          finding=$(write_path_finding "$path")
          [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          ;;
        PodmanArgs=*)
          while IFS=$'\t' read -r flag spec; do
            path=$(volume_host_source "$spec" "$flag") || path=''
            [[ -z $path ]] && continue
            finding=$(write_path_finding "$path")
            [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          done < <(podman_volume_specs "${line#PodmanArgs=}")
          ;;
        ExecStart=* | ExecStartPre=* | ExecStartPost=*)
          [[ $line == *podman* ]] || continue
          while IFS=$'\t' read -r flag spec; do
            path=$(volume_host_source "$spec" "$flag") || path=''
            [[ -z $path ]] && continue
            finding=$(write_path_finding "$path")
            [[ -n $finding ]] && printf '%s: %s: %s\n' "$file" "$line" "$finding"
          done < <(podman_volume_specs "$line")
          ;;
      esac
    done < <(unit_logical_lines "$file")
  done < <(find "$@" -type f | sort)
  return 0
}

#: Every read-write `--volume` in a directory of scripts that breaks the write
#: table, one finding per line. This is the narrow second resolver: the capture
#: mounts its dataset with a volume flag no systemd directive carries, and a
#: read-write mount of an immutable tree is a finding.
script_write_findings() { # script-dir...
  local dir file spec path finding key
  while IFS= read -r dir; do
    while IFS= read -r file; do
      while IFS= read -r spec; do
        spec=${spec#--volume}
        spec=${spec#=}
        spec=${spec# }
        path=$(volume_host_source "$spec") || path=''
        [[ -z $path ]] && continue
        if ! host_write_allowed "$path"; then
          printf '%s: --volume %s: %s is not a declared write root\n' \
            "$file" "$spec" "$(path_canonical "$path")"
          continue
        fi
        key=$(dataset_for_path "$path") || continue
        [[ $key == state || $key == state/* ]] && continue
        [[ $(dataset_mutability_for "$key") == user-mutable ]] && continue
        printf '%s: --volume %s: %s is immutable\n' "$file" "$spec" "$key"
      done < <(grep -oE -- "--volume[= ]+\"?[^\"' )]+\"?" "$file" || true)
    done < <(find "$dir" -maxdepth 1 -name '*.sh' -type f | sort)
  done < <(printf '%s\n' "$@")
  return 0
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

#: Restore units, in backup order. `services` and `service_paths` are the one
#: table that names what each unit restores; a unit key is only membership.
units=(files photos books beszel music wallpapers github feeds agent-media agent-local home)

#: Datasets deliberately in no unit. The state root itself is a container:
#: each service's directory is restored by its unit. The model blob and Immich's
#: derived media moved to the cache root (SDLC #1380 T2), which no repository
#: walks: the model is re-fetched by checksum and the media is rebuilt from the
#: originals, so backing either up would add no restore value.
dataset_unrestored=(state)

#: Directories outside the state root that the cache rollback drains into. The
#: state root is a dataset now, so its children need no host-side parent; these
#: two are the targets `migrate-cache.sh` moves the T2 trees back to (runbook
#: §5.22). Keep them until the cache rollback window has closed (2026-12-09):
#: removing them would turn that rollback into a 15 GiB write onto `/`.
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

#: The mountpoint of the dataset holding a key. A lifecycle root takes its
#: mount from lifecycle_mount, not a dataset_mount row: the raw group rows are
#: paths inside the raw root, and cache has no stage path at all. It takes the
#: same STORAGE_MOUNT_ROOT prefix the tables apply to their rows.
dataset_root_mountpoint() { # dataset key
  if [[ -n ${lifecycle_mount[$1]:-} ]]; then
    printf '%s\n' "${STORAGE_MOUNT_ROOT:-}${lifecycle_mount[$1]}"
    return 0
  fi
  mountpoint_for "$1"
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
#: merge; only the not-yet-migrated cache datasets keep their own instances.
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

#: Dataset key from a readiness instance (`raw-files`, `state`, `cache`). A
#: lifecycle root is its own instance because it has no slash; a state service
#: shares the root dataset's instance among the actual datasets. The order comes
#: first because it names every unit's key, a raw group included (`raw-photos`),
#: while the roots name only `raw`; the roots follow for the instances the order
#: omits, and first match wins either way, so `state` resolves to the state root
#: ahead of the services that share its instance.
readiness_key() {
  local instance=$1 key
  is_lifecycle_ready "$instance" && {
    printf '%s\n' "$instance"
    return 0
  }
  for key in "${dataset_order[@]}" "${dataset_roots[@]}"; do
    [[ $(readiness_instance "$key") == "$instance" ]] || continue
    printf '%s\n' "$key"
    return 0
  done
  return 1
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
# the backup plane, so they must not change until T2..T4 migrate the host onto
# the roots below, in the order cache, state, raw. The tables here are the
# authoritative description those migrations and the backup profiles are
# written against. `cache` is in `dataset_roots`, so init-zpool creates it as a
# lifecycle root; the per-dataset tables above still name the trees T2 has not
# moved yet.
# ---------------------------------------------------------------------------

#: Lifecycle datasets in creation order. `raw`, `state` and `cache` are direct
#: children of the pool; no lifecycle dataset nests.
lifecycle_order=(raw state cache)
declare -A lifecycle_mount=(
  [raw]=/var/srv
  [state]=/var/lib/state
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
  [cache]=cache
)
#: An entry here names a lifecycle dataset's parent; a missing key is a direct
#: child of the pool. Nothing nests today.
declare -A lifecycle_parent=()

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
  ["/var/srv/email"]=user-mutable
  ["/var/srv/calendar"]=user-mutable
  ["/var/srv/github"]=user-mutable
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

#: Root ownership and mode. The defaults are the core owner and the mode an
#: unprivileged account cannot read.
declare -A path_owner=(
  ["/var/srv"]=smores:smores
  ["/var/srv/github"]=smores:smores
  ["/var/srv/wallpapers"]=smores:smores
  # The cache root is shared: uid 1000's services read their own trees under the
  # same mount. The root and its parents therefore stay root-owned and
  # traversable.
  ["/var/lib/cache"]=root:root
  ["/var/lib/cache/agent"]=root:root
  ["/var/lib/cache/immich"]=root:root
  # The local mise build cache's blobs belong to the mbx-cache container's
  # nonroot uid/gid 65532, which has no host login and is numeric here.
  ["/var/lib/cache/mbx-cache"]=65532:65532
)
declare -A path_mode=(
  ["/var/srv"]=0751
  ["/var/lib/cache"]=0755
  ["/var/lib/cache/agent"]=0755
  ["/var/lib/cache/immich"]=0755
  ["/var/lib/cache/mbx-cache"]=0750
)
: "${path_owner_default:=1000:1000}"
: "${path_mode_default:=0750}"
path_owner_for() { printf '%s\n' "${path_owner[$(path_canonical "$1")]:-$path_owner_default}"; }
path_mode_for() { printf '%s\n' "${path_mode[$(path_canonical "$1")]:-$path_mode_default}"; }

#: Project quotas on directories, not datasets. The values bound what ZFS
#: accounts to the path's project.
declare -A project_quota=(
  ["/var/srv/github"]=50G
  ["/var/lib/cache/immich/media"]=100G
  # The local mise build cache's blobs: a hard cap, never a reservation, so a
  # rebuildable upload cannot fill the pool.
  ["/var/lib/cache/mbx-cache"]=50G
)
project_quota_for() { printf '%s\n' "${project_quota[$(path_canonical "$1")]:-}"; }

#: Stable ZFS project ids for the directories that carry a project quota. They
#: are per dataset and outside every service's own range; every cache path is
#: under the one `tank/cache` dataset, and the raw archive lives under `tank/raw`.
#: 7002 stays retired with the removed apps tenant so its one-time clearance
#: script cannot clear the live cache quota.
declare -A project_id=(
  ["/var/lib/cache/immich/media"]=7001
  ["/var/lib/cache/mbx-cache"]=7003
  ["/var/srv/github"]=7010
)
project_id_for() { printf '%s\n' "${project_id[$(path_canonical "$1")]:-}"; }

#: The rebuildable trees the cache migration (SDLC #1380 T2) fills, keyed by
#: the tree it moves. Sources are the live paths the previous layout uses; the
#: targets are the cache paths the new units mount.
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
)
#: The documented move order: the model and Immich's derived trees, largest last.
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
  ["raw/email"]=/var/srv/email
  ["raw/calendar"]=/var/srv/calendar
  ["raw/github"]=/var/srv/github
  ["state"]=/var/lib/state
  ["state/immich-postgres"]=/var/lib/state/immich/postgres
  ["state/immich-dumps"]=/var/lib/state/immich/dumps
  ["state/syncthing-config"]=/var/lib/state/syncthing/config
  ["state/opdshelf"]=/var/lib/state/opdshelf
  ["state/beszel"]=/var/lib/state/beszel
  ["state/navidrome"]=/var/lib/state/navidrome
  ["state/agent-local"]=/var/lib/state/agent/local
  ["state/agent-feeds"]=/var/lib/state/agent/feeds
  ["state/agent-media"]=/var/lib/state/agent/media
)
dataset_target_for() { printf '%s\n' "${dataset_target_path[$1]:?unknown dataset key: $1}"; }

#: The only roots a backup may walk. Cache is a lifecycle root on purpose, not
#: a backup root: excluding it by class is what keeps it out of every snapshot.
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

#: Services in backup order, each backed up independently per repository. A
#: service names stable snapshot paths, so a cache path can never enter the
#: table. The service set is the current restore-unit set: the migration must
#: not lose a recovery point, only stop tying it to a dataset.
services=(files photos books beszel music wallpapers github feeds agent-media
  agent-local home)
declare -A service_paths=(
  [files]="/raw/files /state/syncthing"
  [photos]="/raw/photos /state/immich"
  [books]="/raw/books /state/opdshelf"
  [beszel]="/state/beszel"
  [music]="/raw/music /state/navidrome"
  [wallpapers]="/raw/wallpapers"
  ["github"]="/raw/github"
  [feeds]="/raw/email /raw/calendar /state/agent/feeds"
  ["agent-media"]="/state/agent/media"
  ["agent-local"]="/state/agent/local"
  # The operator's home state is a capture directory inside the pooled state
  # root, not the root itself: /var/home is a reserved stage path and no dataset
  # row covers it.
  [home]="/state/home"
)
#: A hook writes a consistent dump into the service's state tree before the
#: snapshot. A hook failure fails that service; the ZFS snapshot remains the
#: crash-consistent fallback.
declare -A service_hook=(
  [photos]=/var/lib/materia/scripts/immich-dump.sh
)
#: Default cadence. A raw-only service whose scan cannot fit the hourly budget
#: is marked daily and skipped by the hourly run.
declare -A service_cadence=(
  [music]=daily
  ["github"]=daily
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
