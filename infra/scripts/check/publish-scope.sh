#!/usr/bin/env bash
# Which pipeline a changed path belongs to (SDLC #1234, T8 and T9).
#
# Every host artifact is built from this tree: the bootc image is the boot
# contract, and the runtime system extension is what may change under a live
# host. This file decides which path belongs to which, for all four hosts. The
# callers delegate their trigger to .github/workflows/classify-push.yml, which
# runs this file over the push range; a path that can change neither publishes
# nothing.
#
#   boot     what the image is built from: every source its Containerfile copies
#            (a COPY glob such as `infra/lib/systemd/units/sysext-*.in` expands to the
#            files it names), minus the rows the payload manifest prunes back out
#            (the image does not ship those), plus the pins, programs and
#            definitions the build reads. The manifest is itself a build input:
#            prune-image.sh reads it during the build, so a row added or removed
#            changes which files the image ships.
#   runtime  what the extension is built from: the manifest's own source rows,
#            the sysext recipe in infra/lib/sysext/, the host facts the recipe renders
#            the release file from, the manifest tree, and the publish
#            definitions. A host with no extension -- tang ships no payload and
#            has no sysext caller -- has no runtime set at all, and every path
#            the extension is built from is neither for it.
#
# A path in both sets is an input to both builds and republishes both -- today
# the manifest and prune-image.sh, each compiled into the image and read by the
# extension's build. A path in neither publishes nothing: CI-only scripts, tests,
# docs, the data-plane libraries, application sources and every secret the image
# does not bake.
#
# usage:
#   infra/scripts/check/publish-scope.sh [--host <host>] [<path>...]   # classify paths
#   infra/scripts/check/publish-scope.sh --check [--host <host>]        # hold the tree and its callers to the split
#   infra/scripts/check/publish-scope.sh --sets [--host <host>]         # print the two sets
#
# Classifying echoes `<scope>\t<path>`, the scope being boot, runtime, both or
# neither. `--check` reports the four counts and refuses a caller that delegates
# its trigger to neither the classifier nor a path list.
#
# --image-workflow and --sysext-workflow point the trigger check at other files,
# so the suite can run the refusal against fixtures rather than the tree.
#
# A pattern is matched as a bash glob, where `*` and `**` both cross a `/`.
set -uo pipefail

usage() {
  printf 'usage: %s [--host <host>] [--check|--sets] [--image-workflow <file>] [--sysext-workflow <file>] [<path>...]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'publish-scope: %s\n' "$*" >&2
  exit 2
}

host=server
mode=classify
image_workflow=''
sysext_workflow=''
paths_file=''
json=0
paths=()
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --check)
      mode=check
      shift
      ;;
    --sets)
      mode=sets
      shift
      ;;
    --paths)
      paths_file=${2:-}
      [[ -n $paths_file ]] || {
        usage
        die '--paths needs a file or -'
      }
      shift 2
      ;;
    --json)
      json=1
      shift
      ;;
    --image-workflow)
      image_workflow=${2:-}
      shift 2
      ;;
    --sysext-workflow)
      sysext_workflow=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    --)
      shift
      while (($#)); do
        paths+=("$1")
        shift
      done
      ;;
    -*)
      usage
      die "unknown option: $1"
      ;;
    *)
      paths+=("$1")
      shift
      ;;
  esac
done

case $host in
  server | edge | laptop | tang) ;;
  *) die "unknown host: $host" ;;
esac

if [[ -n $paths_file ]]; then
  [[ $mode == classify ]] || {
    usage
    die '--paths cannot be combined with --check or --sets'
  }
  ((${#paths[@]} == 0)) || {
    usage
    die '--paths takes no positional paths'
  }
fi
if ((json)); then
  [[ -n $paths_file ]] || {
    usage
    die '--json needs --paths'
  }
fi

repo=$(git rev-parse --show-toplevel) || die 'not a git checkout'
cd "$repo" || die "cannot enter $repo"
# shellcheck source=infra/scripts/check/lib.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/lib.sh"
# The shared reader travels with the checker, not with the tree it inspects.
# shellcheck source=/dev/null
source "$(dirname -- "${BASH_SOURCE[0]}")/../../lib/shell/payload.bash"
# The trigger's own definition is an input to its artifact, whichever file the
# comparison happens to read: a fix to a workflow must republish what it builds,
# or the last artifact built from the old definition stays current.
image_definition=.github/workflows/publish-$host-image.yml
sysext_caller=.github/workflows/publish-$host-sysext.yml
: "${image_workflow:=$image_definition}"
: "${sysext_workflow:=$sysext_caller}"
# The shared definition both hosts' callers invoke: a fix to the build, the
# signature or the release step republishes the extension the same way it
# republishes an image.
sysext_shared=.github/workflows/publish-sysext.yml
containerfile=hosts/$host/Containerfile
manifest=hosts/$host/sysext/payload.tsv
# One malformed row must fail the classifier, not empty the payload sets the
# process substitutions below read. The validated rows are kept once, so the
# owner loop reads the same parse rather than the manifest a second time.
if [[ -r $manifest ]]; then
  manifest_rows=$(payload_rows "$manifest") || die "malformed payload manifest: $manifest"
fi
for file in "$containerfile" "$image_workflow"; do
  [[ -r $file ]] || die "cannot read $file"
done
# The extension is a per-host artifact too, and tang has none: no payload, no
# sysext caller. The absence is read from the tree rather than declared, so the
# empty runtime set below is the tang tree's answer, not a host name in this
# file.
has_extension=false
if [[ -r $manifest ]]; then
  for file in "$sysext_workflow" "$sysext_shared"; do
    [[ -r $file ]] || die "cannot read $file"
  done
  has_extension=true
fi

# copy_sources <containerfile>: every repository path a COPY reads. A stage's
# paths (`--from=`) belong to another image's filesystem, and the destination is
# absolute, so only relative tokens survive.
copy_sources() {
  awk '
    {
      line = $0
      while (sub(/\\[[:space:]]*$/, "", line)) {
        if ((getline more) <= 0) break
        line = line " " more
      }
      if (line !~ /^COPY /) next
      n = split(line, token, /[[:space:]]+/)
      for (i = 2; i < n; i++) {
        if (token[i] ~ /^--/) continue
        if (token[i] ~ /^\//) continue
        print token[i]
      }
    }
  ' "$1"
}

declare -A payload_source=()
if $has_extension; then
  while IFS= read -r source; do
    [[ -n $source ]] || continue
    payload_source[$source]=1
  done < <(payload_sources "$manifest")
fi

# The two sets. The image filter is one entry per COPY source at the precision
# the COPY has: a directory source becomes `dir/**`, a file source stays itself.
#
# expand_source <token>: the repository paths a COPY token names. A token may be
# a glob (`infra/lib/systemd/units/sysext-*.in`), and the filter is written as the
# files it expands to: a pattern the filter carries has to be one GitHub reads,
# and expanding here keeps the comparison to concrete paths. A token with no
# match is kept as written, so a broken COPY is named rather than dropped.
expand_source() {
  local token=$1 match found=false
  if [[ $token == *[*?[]* ]]; then
    while IFS= read -r match; do
      [[ -n $match ]] || continue
      found=true
      printf '%s\n' "$match"
    done < <(compgen -G "$token" || true)
    $found || printf '%s\n' "$token"
  else
    printf '%s\n' "$token"
  fi
}

boot_patterns=("$containerfile")
while IFS= read -r token; do
  [[ -n $token ]] || continue
  # A trailing slash is the COPY's own statement that the source is a directory,
  # which is what a build-time one -- CI's build/baseline, made after checkout --
  # can only say here.
  directory=false
  [[ $token == */ ]] && directory=true
  while IFS= read -r source; do
    [[ -n $source ]] || continue
    # A payload row is pruned back out of the image after the copy, so the image
    # does not ship it and a change to it is the extension's alone.
    [[ -n ${payload_source[$source]:-} ]] && continue
    source=${source%/}
    if $directory || [[ -d $source ]]; then
      boot_patterns+=("$source/**")
    else
      boot_patterns+=("$source")
    fi
  done < <(expand_source "$token")
done < <(copy_sources "$containerfile")
# The build's own inputs: the pins the build sources, the two programs that
# build and render, and the pair of definitions that build and sign. A fix to
# any of them must republish, or the last image built from the old one stays
# current.
boot_patterns+=(
  # The build context's exclusions: what the builder can see is part of what the
  # image is, and an edit here can silently drop a tree the Containerfile copies.
  .containerignore
  infra/lib/pins.env
  infra/scripts/build-image.sh
  infra/scripts/render-ignition.sh
  .github/workflows/publish-bootc.yml
  # The action both bootc and the app publish sign through: a fix there must
  # republish, or every image stays signed the broken way.
  .github/actions/sign-image/**
  "$image_definition"
)
# A host that keeps pins of its own -- the laptop's Fedora release and the Pi's
# IoT tag, plus the build arguments only that host takes -- is built from that
# file: publishing on infra/lib/pins.env alone would ship the old base.
if [[ -r hosts/$host/pins.env ]]; then
  boot_patterns+=("hosts/$host/pins.env")
fi
# A Containerfile that copies `build/baseline` ships the signed extension CI
# builds for it, and that build is infra/lib/sysext/baseline.sh reading this host's
# payload through the stage and label programs: they are inputs to this image
# exactly as the files they compile are.
if grep -qE '^COPY build/' "$containerfile"; then
  boot_patterns+=(infra/lib/sysext/baseline.sh infra/lib/sysext/check-boundary.sh
    infra/lib/sysext/stage.sh infra/lib/sysext/build.sh infra/lib/sysext/label.sh)
fi
# The exclusions come last, because a manifest row sits under a directory the
# COPY reads whole and the build prunes it back out: the image does not ship it,
# so the image must not rebuild for it.
if $has_extension; then
  while IFS= read -r source; do
    [[ -n $source ]] || continue
    boot_patterns+=("!$source")
  done < <(payload_sources "$manifest")
fi

runtime_patterns=()
if $has_extension; then
  runtime_patterns+=(
    "hosts/$host/sysext/**"
    # The recipe's programs, not the page beside them: a document cannot change
    # a byte the DDI carries, and matching `infra/lib/sysext/**` republished every
    # host's extension when #371 edited `infra/lib/sysext/README.md`.
    infra/lib/sysext/*.sh
    "infra/lib/hosts.d/$host.env"
    "$sysext_shared"
    "$sysext_caller"
  )
  while IFS= read -r source; do
    [[ -n $source ]] || continue
    runtime_patterns+=("$source")
  done < <(payload_sources "$manifest")
fi

# A pattern may arrive twice -- a COPY source and a program that compiles it --
# and the filter is a list, so the second copy adds nothing: keep the first, in
# the order the derivation found it, because the exclusions have to stay last.
declare -a unique_boot=()
declare -A boot_seen=()
for pattern in "${boot_patterns[@]}"; do
  [[ -n ${boot_seen[$pattern]:-} ]] && continue
  boot_seen[$pattern]=1
  unique_boot+=("$pattern")
done
boot_patterns=("${unique_boot[@]}")

# The caller delegates its trigger to .github/workflows/classify-push.yml. An
# artifact whose caller does not is a caller that publishes nothing.
image_classifier=false
if grep -qF 'uses: ./.github/workflows/classify-push.yml' "$image_workflow"; then
  image_classifier=true
fi
sysext_classifier=false
if $has_extension && grep -qF 'uses: ./.github/workflows/classify-push.yml' "$sysext_workflow"; then
  sysext_classifier=true
fi

# claims <array-name> <path>: whether a pattern list claims a path, last match
# winning, which is how GitHub reads a positive entry followed by an exclusion.
claims() {
  local -n patterns=$1
  local path=$2 pattern hit=false
  for pattern in "${patterns[@]}"; do
    if [[ $pattern == '!'* ]]; then
      # shellcheck disable=SC2254  # the pattern is a glob by design
      case $path in ${pattern#'!'}) hit=false ;; esac
    else
      # shellcheck disable=SC2254  # the pattern is a glob by design
      case $path in $pattern) hit=true ;; esac
    fi
  done
  $hit
}

# scope_of <path>: both sets as one word, so one place decides the answer.
scope_of() {
  local path=$1 in_boot=false in_runtime=false
  claims boot_patterns "$path" && in_boot=true
  claims runtime_patterns "$path" && in_runtime=true
  if $in_boot && $in_runtime; then
    printf 'both\n'
  elif $in_boot; then
    printf 'boot\n'
  elif $in_runtime; then
    printf 'runtime\n'
  else
    printf 'neither\n'
  fi
}

if [[ -n $paths_file ]]; then
  list=()
  input=$paths_file
  [[ $input == - ]] && input=/dev/stdin
  [[ -r $input ]] || die "cannot read $paths_file"
  while IFS= read -r path || [[ -n $path ]]; do
    [[ -n $path ]] && list+=("$path")
  done <"$input"
  if ((json)); then
    json_escape() {
      local value=$1
      value=${value//\\/\\\\}
      value=${value//\"/\\\"}
      printf '%s' "$value"
    }
    counts=(0 0 0 0)
    printf '{"host":"%s","paths":[' "$host"
    first=1
    for path in "${list[@]}"; do
      scope=$(scope_of "$path")
      case $scope in
        boot) counts[0]=$((counts[0] + 1)) ;;
        runtime) counts[1]=$((counts[1] + 1)) ;;
        both) counts[2]=$((counts[2] + 1)) ;;
        neither) counts[3]=$((counts[3] + 1)) ;;
      esac
      ((first)) || printf ','
      first=0
      printf '{"path":"%s","scope":"%s"}' "$(json_escape "$path")" "$scope"
    done
    printf '],"counts":{"boot":%d,"runtime":%d,"both":%d,"neither":%d}}\n' \
      "${counts[0]}" "${counts[1]}" "${counts[2]}" "${counts[3]}"
  else
    for path in "${list[@]}"; do
      printf '%s\t%s\n' "$(scope_of "$path")" "$path"
    done
  fi
  exit 0
fi

if [[ $mode == sets ]]; then
  for pattern in "${boot_patterns[@]}"; do printf 'boot\t%s\n' "$pattern"; done
  for pattern in "${runtime_patterns[@]}"; do printf 'runtime\t%s\n' "$pattern"; done
  exit 0
fi

# An artifact whose caller does not delegate to the classifier publishes nothing.
status=0
complain() {
  printf 'publish-scope: %s\n' "$1" >&2
  status=1
}

if ! $image_classifier; then
  complain "$image_workflow has no classifier"
fi
if $has_extension && ! $sysext_classifier; then
  complain "$sysext_workflow has no classifier"
fi

# The caller's trigger is the classifier, and its publish job is the output. A
# caller that calls the classifier and ignores the answer publishes on every
# push -- the rebuild and reboot this split exists to stop -- so the gate is
# asserted here, beside the delegation it depends on.
if ! grep -qF "needs.classify.outputs.image == 'true'" "$image_workflow"; then
  complain "$image_workflow does not gate its image job on the classifier"
fi
if $has_extension && ! grep -qF "needs.classify.outputs.sysext == 'true'" "$sysext_workflow"; then
  complain "$sysext_workflow does not gate its sysext job on the classifier"
fi

if ((${#paths[@]})); then
  for path in "${paths[@]}"; do
    printf '%s\t%s\n' "$(scope_of "$path")" "$path"
  done
  exit "$status"
fi

# Every unit the host authors has exactly one owner (SDLC #1335, T4): the image
# ships it (a line in boot-units.list) or the extension does (a payload row). A
# unit in both is the overwrite the merge wins; a unit in neither is a file no
# artifact ships, and a push that changes it publishes nothing. A host without an
# allowlist -- the edge and the laptop ship no units of this shape -- is not
# judged.
if [[ -r hosts/$host/boot-units.list && -d hosts/$host/units/systemd ]]; then
  declare -A unit_owned=() unit_row=()
  while IFS= read -r unit; do
    [[ -n $unit ]] && unit_owned[$unit]=1
  done < <(awk '{ sub(/#.*/, ""); gsub(/[[:space:]]+$/, ""); if ($0 != "") print }' \
    "hosts/$host/boot-units.list")
  if $has_extension; then
    while IFS=$'\t' read -r _source dest; do
      # payload_rows already resolved a trailing-slash destination to the source
      # basename, so this is the file the row installs.
      [[ $dest == /usr/lib/systemd/system/* ]] || continue
      unit_row[${dest##*/}]=1
    done <<<"$manifest_rows"
  fi
  while IFS= read -r file; do
    unit=${file##*/}
    if [[ -n ${unit_owned[$unit]:-} && -n ${unit_row[$unit]:-} ]]; then
      complain "$unit is in hosts/$host/boot-units.list and a payload row: give it one owner"
    elif [[ -z ${unit_owned[$unit]:-} && -z ${unit_row[$unit]:-} ]]; then
      complain "$unit is neither in hosts/$host/boot-units.list nor a payload row: classify it"
    fi
  done < <(find "hosts/$host/units/systemd" -maxdepth 1 -type f | LC_ALL=C sort)
  for unit in "${!unit_owned[@]}"; do
    [[ -f hosts/$host/units/systemd/$unit ]] ||
      complain "hosts/$host/boot-units.list lists $unit, which the host does not ship"
  done
fi

# --check with no path is the tree's whole tracked set, counted by artifact, plus
# the caller refusal above: the split is readable even when every path is
# classified.
if [[ $mode == check ]]; then
  tracked=()
  while IFS= read -r path; do tracked+=("$path"); done < <(machine_tracked)
  ((${#tracked[@]})) || die 'no tracked path to check'
  declare -a counts=(0 0 0 0)
  for path in "${tracked[@]}"; do
    case $(scope_of "$path") in
      boot) counts[0]=$((counts[0] + 1)) ;;
      runtime) counts[1]=$((counts[1] + 1)) ;;
      both) counts[2]=$((counts[2] + 1)) ;;
      neither) counts[3]=$((counts[3] + 1)) ;;
    esac
  done
  printf 'publish-scope: %s boot, %s runtime, %s both, %s neither (%s tracked paths)\n' \
    "${counts[0]}" "${counts[1]}" "${counts[2]}" "${counts[3]}" "${#tracked[@]}"
  exit "$status"
fi

usage
die 'no path to classify'
