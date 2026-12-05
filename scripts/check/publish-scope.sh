#!/usr/bin/env bash
# Which pipeline a changed path belongs to (SDLC #1234, T8 and T9).
#
# Every host artifact is built from this tree and answers to its own trigger: the
# bootc image is the boot contract, and the runtime system extension is what may
# change under a live host. This file is the one place that decides which path
# belongs to which, for all four hosts; the workflows' `paths:` filters are held
# to the sets derived here, so a split is read from the tree instead of guessed
# at in YAML, and a path that can change neither publishes nothing.
#
#   boot     what the image is built from: every source its Containerfile copies
#            (a COPY glob such as `lib/systemd/units/sysext-*.in` expands to the
#            files it names), minus the rows the payload manifest prunes back out
#            (the image does not ship those), plus the pins, programs and
#            definitions the build reads. The manifest is itself a build input:
#            prune-image.sh reads it during the build, so a row added or removed
#            changes which files the image ships.
#   runtime  what the extension is built from: the manifest's own source rows,
#            the sysext recipe in lib/sysext/, the host facts the recipe renders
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
#   scripts/check/publish-scope.sh [--host <host>] [<path>...]   # classify paths
#   scripts/check/publish-scope.sh --check [--host <host>]        # hold both filters to the tree
#   scripts/check/publish-scope.sh --sets [--host <host>]         # print the two sets
#
# Classifying echoes `<scope>\t<path>`, the scope being boot, runtime, both or
# neither, and exits nonzero when a workflow disagrees with it: a path claimed by
# both filters that only one build reads, a path claimed by a filter that changes
# nothing (the OS rebuild and reboot the design counts), or a path one build
# reads that its filter does not claim (an image that stays stale instead of
# absent).
#
# --image-workflow and --sysext-workflow point the comparison at other files, so
# the suite can run the refusals against fixtures rather than against the tree.
#
# A pattern is matched as a bash glob, where `*` and `**` both cross a `/`; a
# filter may therefore only use `**`, and a single-segment `*` is refused rather
# than silently read more widely than GitHub reads it.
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
      [[ -n $paths_file ]] || { usage; die '--paths needs a file or -'; }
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
  [[ $mode == classify ]] || { usage; die '--paths cannot be combined with --check or --sets'; }
  ((${#paths[@]} == 0)) || { usage; die '--paths takes no positional paths'; }
fi
if ((json)); then
  [[ -n $paths_file ]] || { usage; die '--json needs --paths'; }
fi

repo=$(git rev-parse --show-toplevel) || die 'not a git checkout'
cd "$repo" || die "cannot enter $repo"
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

# payload_sources: the manifest's left column, one source path per row.
payload_sources() {
  awk -F'\t' '$1 !~ /^[[:space:]]*(#|$)/ && $2 != "" { print $1 }' "$1"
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
# a glob (`lib/systemd/units/sysext-*.in`), and the filter is written as the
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
  lib/pins.env
  scripts/build-image.sh
  scripts/render-ignition.sh
  .github/workflows/publish-bootc.yml
  # The action both bootc and the app publish sign through: a fix there must
  # republish, or every image stays signed the broken way.
  .github/actions/sign-image/**
  "$image_definition"
)
# A host that keeps pins of its own -- the laptop's Fedora release and the Pi's
# IoT tag, plus the build arguments only that host takes -- is built from that
# file: publishing on lib/pins.env alone would ship the old base.
if [[ -r hosts/$host/pins.env ]]; then
  boot_patterns+=("hosts/$host/pins.env")
fi
# A Containerfile that copies `build/baseline` ships the signed extension CI
# builds for it, and that build is lib/sysext/baseline.sh reading this host's
# payload through the stage and label programs: they are inputs to this image
# exactly as the files they compile are.
if grep -qE '^COPY build/' "$containerfile"; then
  boot_patterns+=(lib/sysext/baseline.sh lib/sysext/check-boundary.sh
    lib/sysext/stage.sh lib/sysext/build.sh lib/sysext/label.sh)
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
    lib/sysext/**
    "lib/hosts.d/$host.env"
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

# filter_patterns <workflow>: the `paths:` entries of an `on.push` trigger, with
# the YAML quoting dropped. Any spelling is accepted (double-quoted, single-
# quoted or bare), because the assertion is the coverage, not the quoting.
filter_patterns() {
  awk '
    /^[[:space:]]*paths:[[:space:]]*$/ { inpaths = 1; next }
    inpaths {
      if ($0 ~ /^[[:space:]]*$/) next
      if ($0 ~ /^[[:space:]]*#/) next
      if ($0 !~ /^[[:space:]]*-[[:space:]]/) { inpaths = 0; next }
      line = $0
      sub(/^[[:space:]]*-[[:space:]]*/, "", line)
      sub(/[[:space:]]*$/, "", line)
      gsub(/^["\047]|["\047]$/, "", line)
      print line
    }
  ' "$1"
}

declare -a image_filter=() sysext_filter=()
while IFS= read -r pattern; do
  [[ -n $pattern ]] || continue
  image_filter+=("$pattern")
done < <(filter_patterns "$image_workflow")
if $has_extension; then
  while IFS= read -r pattern; do
    [[ -n $pattern ]] || continue
    sysext_filter+=("$pattern")
  done < <(filter_patterns "$sysext_workflow")
fi

# A caller either carries the hand-written filter this split started with, or
# delegates the trigger to .github/workflows/classify-push.yml. An artifact with
# neither publishes nothing; an artifact with the classifier is not compared to
# a filter it no longer has.
image_filtered=false
((${#image_filter[@]})) && image_filtered=true
sysext_filtered=false
((${#sysext_filter[@]})) && sysext_filtered=true
image_classifier=false
if grep -qF 'uses: ./.github/workflows/classify-push.yml' "$image_workflow"; then
  image_classifier=true
fi
sysext_classifier=false
if $has_extension && grep -qF 'uses: ./.github/workflows/classify-push.yml' "$sysext_workflow"; then
  sysext_classifier=true
fi

# A pattern's meaning has to be the one GitHub gives it: `*` does not cross a
# `/` there and does here, so only `**` may be used as a wildcard.
for pattern in "${image_filter[@]}" "${sysext_filter[@]}"; do
  bare=${pattern#!}
  if [[ ${bare//\*\*/} == *'*'* ]]; then
    die "$pattern is a single-segment glob: write '**' for a tree"
  fi
  if [[ $bare == /* || $bare == *'..'* || -z $bare ]]; then
    die "$pattern is not a repository-relative path"
  fi
done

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

# A path a workflow claims has to be one its artifact is built from, and a path
# an artifact is built from has to be claimed: over-claiming is the reboot the
# design counts, under-claiming is an image nothing notices is stale.
status=0
complain() {
  printf 'publish-scope: %s\n' "$1" >&2
  status=1
}

if ! $image_filtered && ! $image_classifier; then
  complain "$image_workflow has no trigger: no paths: filter and no classifier"
fi
if $has_extension && ! $sysext_filtered && ! $sysext_classifier; then
  complain "$sysext_workflow has no trigger: no paths: filter and no classifier"
fi

# compare <path>: the four-way verdict, and the disagreement if there is one.
# A filter that is absent is the classifier's: this compares only the callers
# that still declare a filter, so a cutover host and a filtered host can sit
# beside each other while the fleet moves.
compare() {
  local path=$1 scope image sysext
  scope=$(scope_of "$path")
  image=false
  claims image_filter "$path" && image=true
  sysext=false
  claims sysext_filter "$path" && sysext=true
  case $scope in
    boot)
      if $image_filtered && ! $image; then
        complain "$path is boot contract and $image_workflow does not trigger on it: the image stays stale"
      fi
      if $sysext_filtered && $sysext; then
        complain "$path changes the image only, and $sysext_workflow triggers on it"
      fi
      ;;
    runtime)
      if $sysext_filtered && ! $sysext; then
        complain "$path is runtime plane and $sysext_workflow does not trigger on it: the extension stays stale"
      fi
      if $image_filtered && $image; then
        complain "$path changes the extension only, and $image_workflow triggers on it: the OS rebuilds and reboots for it"
      fi
      ;;
    both)
      if $image_filtered && ! $image; then
        complain "$path is an input to both builds and $image_workflow does not trigger on it"
      fi
      if $sysext_filtered && ! $sysext; then
        complain "$path is an input to both builds and $sysext_workflow does not trigger on it"
      fi
      ;;
    neither)
      if $image_filtered && $image; then
        complain "$path cannot change either artifact and $image_workflow triggers on it"
      fi
      if $sysext_filtered && $sysext; then
        complain "$path cannot change either artifact and $sysext_workflow triggers on it"
      fi
      ;;
  esac
}

if ((${#paths[@]})); then
  for path in "${paths[@]}"; do
    printf '%s\t%s\n' "$(scope_of "$path")" "$path"
    compare "$path"
  done
  exit "$status"
fi

# --check with no path is the tree's whole tracked set: a filter entry the
# Containerfile no longer reads fails here, so a stale entry cannot keep
# publishing, and a source nobody lists fails before a merge can ship it.
if [[ $mode == check ]]; then
  tracked=()
  while IFS= read -r path; do tracked+=("$path"); done < <(git ls-files)
  ((${#tracked[@]})) || die 'no tracked path to check'
  declare -a counts=(0 0 0 0)
  for path in "${tracked[@]}"; do
    compare "$path"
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
