#!/usr/bin/env bash
# Which application images a change republishes (SDLC #1234, T9).
#
# One matrix caller builds every application image, and `on.push.paths` is a
# property of the workflow rather than of a row: the filter can only say "an app
# tree changed", so a run that reads the filter alone rebuilds every image
# for any one of them. This program answers the per-row question -- given the
# paths a push changed, which rows are built from one of them -- and
# publish-images.yml feeds its answer to the matrix job.
#
# An image is built from:
#   - its Containerfile, and every source beside it that a COPY or ADD reads (a
#     directory as `dir/**`, a file as itself);
#   - the context's exclusions, `.dockerignore`: the build context is the
#     repository root for every row, so what the builder can see is part of what
#     the image is;
#   - the action that signs every pushed digest and the two definitions that
#     build, sign and prove it. A fix there republishes every image, because
#     every image is built, signed and proven through them.
#
# The rows are declared below, in the order the pipeline builds them, because a
# matrix computed at run time cannot also be written in the caller: the caller's
# `strategy.matrix` is this program's answer. infra/scripts/check/app-images.sh holds
# the same names against its ownership table, so the two lists cannot drift.
#
# usage:
#   infra/scripts/publish-plan.sh --all                       # every row (workflow_dispatch)
#   infra/scripts/publish-plan.sh --changed <before> <after>  # the rows a push changed
#   infra/scripts/publish-plan.sh --path <path>...            # the rows a path selects
#   infra/scripts/publish-plan.sh --inputs                    # every row's input patterns
#
# Options: --only base|derived (the half of the selection a row belongs to),
# --matrix (print the selected rows as the JSON a `strategy.matrix` takes),
# --github-output (write `matrix=` and `count=` as a step output block),
# --prefix NAME (with --github-output, write `NAME_matrix=` and `NAME_count=`,
# so the caller can read the two halves into one job's outputs).
# Output is `<name>\t<dockerfile>` per selected row, or `<name>\t<pattern>` for
# --inputs.
#
# A derived row builds FROM its base row's tag. The tag moves in the run that
# publishes the base, so the caller builds the base rows first and the derived
# rows after them: in one parallel matrix a derived row resolves whatever the
# tag held when it started, and on the run that changed the base that is the
# old image. The assistant is the one derived row today: it starts from
# agent-runtime, so a runtime fix rebuilds it and the build order is base first.
#
# A pattern is matched as a bash glob, where `*` and `**` both cross a `/`, so
# the patterns this program prints are the ones a workflow filter can carry.
set -uo pipefail

repo=$(git rev-parse --show-toplevel 2>/dev/null) || {
  printf 'publish-plan: not a git checkout\n' >&2
  exit 2
}
cd "$repo" || {
  printf 'publish-plan: cannot enter %s\n' "$repo" >&2
  exit 2
}

usage() {
  printf 'usage: %s [--workflow FILE] [--all | --changed <before> <after> | --path <path>... | --inputs] [--only base|derived] [--prefix NAME] [--matrix|--github-output]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'publish-plan: %s\n' "$*" >&2
  exit 2
}

mode=''
before='' after=''
paths=()
format=rows
only=''
prefix=''
while (($#)); do
  case $1 in
    --all)
      mode=all
      shift
      ;;
    --changed)
      [[ -n ${2:-} && -n ${3:-} ]] || die '--changed needs <before> <after>'
      mode=changed
      before=$2
      after=$3
      shift 3
      ;;
    --path)
      [[ -n ${2:-} ]] || die '--path needs a path'
      mode=paths
      paths+=("$2")
      shift 2
      ;;
    --inputs)
      mode=inputs
      shift
      ;;
    --only)
      [[ ${2:-} == base || ${2:-} == derived ]] || die '--only takes base or derived'
      only=$2
      shift 2
      ;;
    --prefix)
      [[ -n ${2:-} ]] || die '--prefix needs a name'
      prefix=$2
      shift 2
      ;;
    --matrix)
      format=matrix
      shift
      ;;
    --github-output)
      format=github
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument $1 (try --help)" ;;
  esac
done
[[ -n $mode ]] || {
  usage
  die 'no mode'
}

# What every row is built through, one copy of it: the context's exclusions
# (every row builds with the repository root as its context), the action that
# signs each pushed digest, and the two definitions that build, sign and prove
# it. A change to any of them republishes everything, because every image is
# built the same way.
shared_inputs=(
  .dockerignore
  .github/actions/sign-image/**
  .github/workflows/publish-image.yml
  .github/workflows/publish-images.yml
)

# name|dockerfile, one row per image the pipeline builds. A row here that names
# no Containerfile fails below; a Containerfile no row names fails
# infra/scripts/check/app-images.sh.
rows=(
  'agent-egress|apps/agent_egress/image/Containerfile'
  'agent-media|apps/agent_media/image/Containerfile'
  'agent-runtime|apps/images/agent-runtime/Containerfile'
  'assistant|apps/images/assistant/Containerfile'
  'tinyfish-proxy|apps/tinyfish_proxy/image/Containerfile'
)

# A derived image's Dockerfile names its base by tag, which COPY reads cannot
# see. The base tag moves whenever the base row's bytes move, so the derived row
# is built from every input of the base row too; otherwise a runtime fix would
# never reach the image that runs on top of it. The relation also orders the
# build: the caller runs `--only base` first and `--only derived` after it, so
# the tag this row resolves is the one that run published (see usage above).
declare -A derives_from=()
derives_from["apps/images/assistant/Containerfile"]=apps/images/agent-runtime/Containerfile

# copy_sources <dockerfile>: every repository path the Containerfile copies, at
# the precision the COPY has -- a trailing slash or a directory is a tree, a file
# stays itself. A stage's paths (`--from=`) belong to another image's
# filesystem and the destination is absolute, so only relative tokens survive.
copy_sources() {
  awk '
    {
      line = $0
      while (sub(/\\[[:space:]]*$/, "", line)) {
        if ((getline more) <= 0) break
        line = line " " more
      }
      if (line !~ /^(COPY|ADD) /) next
      n = split(line, token, /[[:space:]]+/)
      for (i = 2; i < n; i++) {
        if (token[i] ~ /^--/) continue
        if (token[i] ~ /^\//) continue
        print token[i]
      }
    }
  ' "$1"
}

# row_inputs <dockerfile>: the patterns a change has to match to rebuild the
# image, one per line. A derived row also reads its base row's inputs: the FROM
# tag names no repository path, so this map is the only way the copy sources
# under the base are visible to the row built on top of it.
row_inputs() {
  local dockerfile=$1 token source base
  printf '%s\n' "$dockerfile"
  while IFS= read -r token; do
    [[ -n $token ]] || continue
    source=${token%/}
    if [[ $token == */ || -d $source ]]; then
      printf '%s\n' "$source/**"
    else
      printf '%s\n' "$source"
    fi
  done < <(copy_sources "$dockerfile")
  base=${derives_from[$dockerfile]:-}
  if [[ -n $base && $base != "$dockerfile" ]]; then
    row_inputs "$base"
  fi
  printf '%s\n' "${shared_inputs[@]}"
}

declare -a names=() dockerfiles=()
for row in "${rows[@]}"; do
  IFS='|' read -r name dockerfile <<<"$row"
  [[ -f $dockerfile ]] || die "the row '$name' builds from $dockerfile, which is not a file"
  names+=("$name")
  dockerfiles+=("$dockerfile")
done

# selected <path>: the indexes of the rows this path belongs to.
selected() {
  local path=$1 i pattern found
  for i in "${!names[@]}"; do
    found=0
    # Read every pattern: breaking on the first match closes the producer early,
    # and a derived row's recursive input list writes more than one line.
    while IFS= read -r pattern; do
      [[ -n $pattern ]] || continue
      # shellcheck disable=SC2254  # the pattern is a glob by design
      case $path in $pattern)
        found=1
        ;;
      esac
    done < <(row_inputs "${dockerfiles[i]}")
    if ((found)); then
      printf '%s\n' "$i"
    fi
  done
}

declare -a chosen=()

case $mode in
  all)
    chosen+=("${!names[@]}")
    ;;
  changed)
    # A branch's first push has no predecessor to diff against, and a shallow
    # clone may not hold the one it names: both mean "nothing to compare", which
    # builds everything rather than nothing.
    if [[ -z $before || $before =~ ^0+$ ]] || ! git cat-file -e "$before^{commit}" 2>/dev/null; then
      chosen+=("${!names[@]}")
    else
      changed=$(git diff --name-only --no-renames "$before" "$after") ||
        die "cannot diff $before..$after"
      while IFS= read -r path; do
        [[ -n $path ]] || continue
        while IFS= read -r i; do
          [[ -n $i ]] || continue
          chosen+=("$i")
        done < <(selected "$path")
      done <<<"$changed"
    fi
    ;;
  paths)
    for path in "${paths[@]}"; do
      while IFS= read -r i; do
        [[ -n $i ]] || continue
        chosen+=("$i")
      done < <(selected "$path")
    done
    ;;
  inputs)
    for i in "${!names[@]}"; do
      while IFS= read -r pattern; do
        [[ -n $pattern ]] || continue
        printf '%s\t%s\n' "${names[i]}" "$pattern"
      done < <(row_inputs "${dockerfiles[i]}")
    done
    exit 0
    ;;
esac

# One row per image, in the matrix's order: two changed paths inside one tree
# are one build, and the dispatch's order is the order the caller declares.
declare -a unique=()
declare -A seen=()
for i in "${chosen[@]}"; do
  [[ -n ${seen[$i]:-} ]] && continue
  seen[$i]=1
  unique+=("$i")
done

# The caller builds the two halves as two jobs, in order: a row whose
# Containerfile names another row by tag reads what the base job just published.
# The split is derives_from rather than a second list of names.
if [[ -n $only ]]; then
  declare -a kept=()
  for i in "${unique[@]}"; do
    if [[ -n ${derives_from[${dockerfiles[i]}]:-} ]]; then
      is_derived=1
    else
      is_derived=0
    fi
    if [[ $only == derived && $is_derived -eq 1 ]] ||
      [[ $only == base && $is_derived -eq 0 ]]; then
      kept+=("$i")
    fi
  done
  unique=("${kept[@]}")
fi

if [[ $format == rows ]]; then
  for i in "${unique[@]}"; do
    printf '%s\t%s\n' "${names[i]}" "${dockerfiles[i]}"
  done
  exit 0
fi

matrix='{"include":['
separator=''
for i in "${unique[@]}"; do
  matrix+="${separator}{\"name\":\"${names[i]}\",\"dockerfile\":\"${dockerfiles[i]}\"}"
  separator=','
done
matrix+=']}'

if [[ $format == matrix ]]; then
  printf '%s\n' "$matrix"
  exit 0
fi
label=${prefix:+${prefix}_}
printf '%smatrix=%s\n' "$label" "$matrix"
printf '%scount=%s\n' "$label" "${#unique[@]}"
