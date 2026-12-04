#!/usr/bin/env bash
# Prove a pinned application image contains the code it must contain.
#
#   scripts/check/pin-provenance.sh [--check] [--offline] [--commit SHA]
#   scripts/check/pin-provenance.sh --write [--commit SHA]
#
# A pin is current when the commit the image was built from is an ancestor of
# the tree and no commit since has touched the image's inputs (its Containerfile,
# every COPY/ADD source, and .dockerignore). The import probe is the same
# assertion for agent-runtime: it runs the pinned digest with the consuming
# unit's own PYTHONPATH and imports every module the units invoke.
#
# Exit 0 current, 1 stale, 2 infrastructure. `--offline` checks only that every
# unit reference equals the table pin; it never reads the registry and cannot
# report "current".
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=${PIN_REPO:-$(cd -- "$self_dir/../.." && pwd)}
table=${PIN_TABLE:-$repo/scripts/quadlet-images.sh}
units=${PIN_UNITS:-$repo/hosts/server/units}
mode='check'
offline='false'
commit_arg=HEAD

die() {
  printf 'pin-provenance: %s\n' "$*" >&2
  exit 2
}

usage() {
  cat <<'EOF'
usage: pin-provenance.sh [--check] [--offline] [--commit SHA]
       pin-provenance.sh --write [--offline] [--commit SHA]

  --check    report whether every built pin contains its inputs (default)
  --write    move a stale pin to the build of --commit (T2)
  --offline  check only the unit copies against the table; no registry
  --commit   the revision the pins must be current for (default HEAD)
  --repo     the checkout (default: this script's repository)
  --table    the pin table (default: <repo>/scripts/quadlet-images.sh)
  --units    the unit tree (default: <repo>/hosts/server/units)
EOF
}

while (($#)); do
  case $1 in
    --check) mode='check' ;;
    --write) mode='write' ;;
    --offline) offline='true' ;;
    --commit)
      [[ $# -ge 2 ]] || die "--commit needs a revision"
      shift
      [[ -n $1 ]] || die "--commit needs a revision"
      commit_arg=$1
      ;;
    --commit=*) commit_arg=${1#--commit=} ;;
    --repo)
      [[ $# -ge 2 ]] || die "--repo needs a directory"
      shift
      [[ -n $1 ]] || die "--repo needs a directory"
      repo=$1
      ;;
    --table)
      [[ $# -ge 2 ]] || die "--table needs a file"
      shift
      [[ -n $1 ]] || die "--table needs a file"
      table=$1
      ;;
    --units)
      [[ $# -ge 2 ]] || die "--units needs a path"
      shift
      [[ -n $1 ]] || die "--units needs a path"
      units=$1
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      printf 'pin-provenance: unknown argument: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

[[ -r $table ]] || die "no pin table at $table"
[[ -d $units ]] || die "no unit tree at $units"
# shellcheck source=/dev/null
source "$table"
declare -F app_image_names >/dev/null || die "the pin table has no app_image_names"
# shellcheck disable=SC2154 # app_images is set by the sourced table
((${#app_images[@]})) || die "the pin table has no rows"

commit=$(git -C "$repo" rev-parse --verify --quiet "$commit_arg^{commit}") ||
  die "cannot resolve $commit_arg in $repo"

if [[ $offline == false ]]; then
  for tool in skopeo jq; do
    command -v "$tool" >/dev/null 2>&1 || die "$tool is not installed"
  done
fi

container=${PIN_CONTAINER:-}
if [[ -z $container && $offline == false ]]; then
  if command -v podman >/dev/null 2>&1; then
    container=podman
  elif command -v docker >/dev/null 2>&1; then
    container=docker
  else
    die "neither podman nor docker is installed"
  fi
fi

# shellcheck disable=SC2154 # app_repo is set by the sourced table
escaped=${app_repo//./\\.}

# inputs_of <containerfile> -> the Containerfile, .dockerignore and every
# COPY/ADD source, which is what a rebuild of this image is built from.
inputs_of() {
  local cf=$1
  printf '%s\n' "$cf"
  if [[ -f $repo/.dockerignore ]]; then
    printf '%s\n' .dockerignore
  fi
  awk '
    /^(COPY|ADD) / {
      line = $0
      while (line ~ /\\$/) { sub(/\\$/, "", line); getline nxt; line = line " " nxt }
      n = split(line, f, /[[:space:]]+/)
      from_stage = 0
      for (i = 2; i < n; i++) if (f[i] ~ /^--from=/) from_stage = 1
      if (from_stage) next
      for (i = 2; i < n; i++) {
        if (f[i] ~ /^--/ || f[i] ~ /^\//) continue
        print f[i]
      }
    }
  ' "$repo/$cf"
}

# modules_in_units -> every `-m <module>` the units run, one per line.
modules_in_units() {
  grep -rhoE -- '-m (data_plane|apps)\.[A-Za-z0-9_.]+' "$units" |
    sed 's/^-m //' | sort -u
}

# check_name <name>: 0 current, 1 stale, 2 infrastructure.
check_name() {
  local name=$1 ref cf config rev first p found status input_text
  ref=$(app_image_ref "$name") || return 2

  found=$(grep -rhoE "${escaped}/${name}@sha256:[0-9a-f]{64}" "$units" 2>/dev/null |
    sort -u || true)
  if [[ -z $found || $found != "$ref" ]]; then
    {
      printf 'stale %s: a unit reference is not the table pin\n' "$name"
      printf '  table: %s\n' "$ref"
      printf '  units: %s\n' "${found:-<none>}"
    } >&2
    return 1
  fi
  if [[ $offline == true ]]; then
    printf 'ok %s (offline; copies only)\n' "$name"
    return 0
  fi

  cf=$(app_image_built "$name") || return 2
  [[ -f $repo/$cf ]] || die "no Containerfile at $cf"
  config=$(timeout 120 skopeo inspect --config "docker://$ref") || die "cannot read $ref"
  rev=$(jq -r '.config.Labels["org.opencontainers.image.revision"] // empty' <<<"$config") ||
    die "cannot parse the config for $ref"
  [[ -n $rev ]] || die "$ref has no org.opencontainers.image.revision label"
  git -C "$repo" cat-file -e "$rev^{commit}" 2>/dev/null ||
    die "pinned revision $rev is not in $repo (shallow clone?)"

  if git -C "$repo" merge-base --is-ancestor "$rev" "$commit"; then
    :
  else
    status=$?
    ((status == 1)) || die "cannot compare $rev with $commit"
    printf 'stale %s: pinned revision %s is not an ancestor of %s\n' "$name" "$rev" "$commit" >&2
    return 1
  fi

  local input_text
  input_text=$(inputs_of "$cf") || die "cannot parse $cf"
  local -a inputs=()
  mapfile -t inputs <<<"$input_text"
  first=$(git -C "$repo" log --format=%h -n1 "$rev..$commit" -- "${inputs[@]}") ||
    die "cannot read the history for $name"
  if [[ -n $first ]]; then
    {
      printf 'stale %s: pinned revision %s predates %s\n' "$name" "$rev" "$first"
      printf '  inputs: %s\n' "${inputs[*]}"
    } >&2
    return 1
  fi

  if [[ $name == agent-runtime ]]; then
    local -a modules=() paths=()
    mapfile -t modules < <(modules_in_units)
    ((${#modules[@]})) || die "no -m modules in $units"
    mapfile -t paths < <(grep -rhoE -- '--env PYTHONPATH=[^ "]+' "$units" |
      sed 's/^--env PYTHONPATH=//' | sort -u)
    ((${#paths[@]})) || die "no --env PYTHONPATH in $units"
    local imports import_list
    import_list=$(
      IFS=,
      printf '%s' "${modules[*]}"
    )
    timeout 300 "$container" pull "$ref" >/dev/null 2>&1 ||
      die "cannot pull $ref"
    for p in "${paths[@]}"; do
      if ! imports=$(timeout 150 "$container" run --rm --network none --read-only \
        --cap-drop=all --tmpfs /tmp:rw,size=16m --security-opt no-new-privileges \
        --user 1000:1000 --env PYTHONDONTWRITEBYTECODE=1 --entrypoint python3 \
        -e "PYTHONPATH=$p" "$ref" -c "import $import_list" 2>&1 >/dev/null); then
        printf 'stale %s: import failed with PYTHONPATH=%s\n' "$name" "$p" >&2
        printf '%s\n' "$imports" >&2
        return 1
      fi
    done
    if ! imports=$(timeout 60 "$container" run --rm --network none --read-only \
      --cap-drop=all --tmpfs /tmp:rw,size=16m --security-opt no-new-privileges \
      --user 1000:1000 --env PYTHONDONTWRITEBYTECODE=1 --entrypoint python3 \
      "$ref" -c 'compile(open("/usr/libexec/agent-proxy").read(), "agent-proxy", "exec")' \
      2>&1 >/dev/null); then
      printf 'stale %s: /usr/libexec/agent-proxy does not compile\n' "$name" >&2
      printf '%s\n' "$imports" >&2
      return 1
    fi
  fi

  printf 'ok %s %s\n' "$name" "$rev"
  return 0
}

# write_name <name>: move a stale pin to the build of $commit.
write_name() {
  local name=$1 status new_digest new_rev sig_tag old f
  if check_name "$name"; then
    printf 'current %s\n' "$name"
    return 0
  else
    status=$?
    ((status == 2)) && return 2
  fi

  # One tag per image: `latest` is the only name the pipeline pushes, so the
  # digest it resolves to is the newest build, and its revision label is the
  # commit that build came from.
  new_digest=$(timeout 120 skopeo inspect --format '{{.Digest}}' \
    "docker://${app_repo}/${name}:latest") ||
    die "$name: the registry has no latest build"
  [[ $new_digest =~ ^sha256:[0-9a-f]{64}$ ]] ||
    die "$name: the registry returned no digest: $new_digest"
  new_rev=$(timeout 120 skopeo inspect --config "docker://${app_repo}/${name}@${new_digest}" |
    jq -r '.config.Labels["org.opencontainers.image.revision"] // empty') ||
    die "$name: cannot read the config for $new_digest"
  [[ $new_rev == "$commit" ]] ||
    die "$name: latest is the build of $new_rev, not $commit"
  sig_tag=${new_digest/:/-}.sig
  timeout 60 skopeo inspect "docker://${app_repo}/${name}:${sig_tag}" >/dev/null 2>&1 ||
    die "$name: $new_digest has no ${sig_tag} signature"

  old=$(app_image_digest "$name") || return 2
  local -a files=()
  mapfile -t files < <(grep -rlF -- "$old" "$table" "$units")
  ((${#files[@]})) || die "$name: $old appears in no file"
  for f in "${files[@]}"; do
    sed -i "s|$old|$new_digest|g" "$f"
  done
  printf 'pinned %s %s -> %s\n' "$name" "$old" "$new_digest"
  return 0
}

if [[ $mode == write ]]; then
  while IFS= read -r name; do
    [[ -n $name ]] || continue
    app_image_built "$name" >/dev/null 2>&1 || continue
    write_name "$name" || exit $?
  done < <(app_image_names)
  exit 0
fi

rc=0
while IFS= read -r name; do
  [[ -n $name ]] || continue
  app_image_built "$name" >/dev/null 2>&1 || continue
  if check_name "$name"; then
    :
  else
    status=$?
    ((status == 2)) && exit 2
    rc=1
  fi
done < <(app_image_names)

exit "$rc"
