#!/usr/bin/env bash
# Every image this repository builds has one declared owner (SDLC #1088, design
# #1058 §2).
#
# `images/` keeps only images whose source is nothing but the build context. An
# image built from an application's source lives beside it, at
# `apps/<package>/image/`, so the program and the way it is built are one review
# and one directory.
#
# The table below is the declaration the tree is held to: `name|owner|Containerfile`.
# The name is the GHCR package, the publish matrix row, and the left half of the
# pin row in scripts/quadlet-images.sh; the owner is the application package, or
# `standalone` for an image nobody's source owns. Adding an image means adding a
# row, a matrix row and (when it is pinned) a pin row; a context on disk that no
# row declares fails here instead of publishing under a name nobody reviewed.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$repo"

workflow=.github/workflows/publish-images.yml
pins=scripts/quadlet-images.sh

checks=0
problems=0
ok() {
  checks=$((checks + 1))
  printf 'ok   %s\n' "$1"
}
fail() {
  checks=$((checks + 1))
  problems=$((problems + 1))
  printf 'FAIL %s\n' "$1" >&2
  [[ -z ${2:-} ]] || printf '     %s\n' "$2" >&2
}

# name|owner|Containerfile
declared=(
  'agent-egress|apps/agent_egress|apps/agent_egress/image/Containerfile'
  'agent-mail|standalone|images/agent-mail/Containerfile'
  'agent-runtime|standalone|images/agent-runtime/Containerfile'
  'agent-webui|standalone|images/agent-webui/Containerfile'
  'brave|apps/brave_ingest|apps/brave_ingest/image/Containerfile'
  'tuta-calendar|apps/tuta_calendar|apps/tuta_calendar/image/Containerfile'
)

declare -A context_of_name=() seen_context=()

# A package holds importable source, not a build context with a Containerfile
# beside it -- the file the app-owned half of the rule is about.
has_source() {
  [[ -n $(git ls-files "$1/*.py") ]]
}

# --- 1. every declared row is one image, and its owner matches its place -----

for row in "${declared[@]}"; do
  IFS='|' read -r name owner context <<<"$row"

  if [[ -n ${context_of_name[$name]:-} ]]; then
    fail "image '$name' is declared once" "twice in the table above"
    continue
  fi
  context_of_name[$name]=$context
  if [[ -n ${seen_context[$context]:-} ]]; then
    fail "build context '$context' declares one image" "also declared for ${seen_context[$context]}"
    continue
  fi
  seen_context[$context]=$name

  if [[ -f $context ]]; then
    ok "'$name' builds from $context"
  else
    fail "'$name' builds from $context" 'no such Containerfile'
  fi

  case $owner in
    standalone)
      if [[ $context == images/*/Containerfile ]]; then
        ok "'$name' is standalone, under images/"
      else
        fail "'$name' is standalone, under images/" "declared at $context"
      fi
      # The pre-move layout this rule replaces: an image built from an app's
      # source that still claims to be nobody's.
      if [[ -d apps/${name//-/_} ]] && has_source "apps/${name//-/_}"; then
        fail "'$name' is standalone, under images/" \
          "apps/${name//-/_}/ holds the source it belongs beside"
      else
        ok "'$name' has no application package of its own"
      fi
      ;;
    *)
      if [[ $context == "$owner/image/Containerfile" ]]; then
        ok "'$name' lives in $owner's image directory"
      else
        fail "'$name' lives in $owner's image directory" "declared at $context"
      fi
      if has_source "$owner"; then
        ok "$owner holds the source beside $owner/image/"
      else
        fail "$owner holds the source beside $owner/image/" \
          "$owner/*.py is empty or untracked"
      fi
      ;;
  esac
done

# --- 2. the tree declares no other build context -----------------------------

while IFS= read -r context; do
  if [[ -n ${seen_context[$context]:-} ]]; then
    ok "$context is declared"
  else
    fail "$context is declared" 'add its name, owner and Containerfile to the table'
  fi
done < <(git ls-files 'images/*/Containerfile' 'apps/*/image/Containerfile' | sort)

# --- 3. the publish matrix builds each declared image from that context ------

matrix_rows() {
  awk '
    /^[[:space:]]*- name:/ { name = $3; next }
    /^[[:space:]]*dockerfile:/ && name != "" { print name "|" $2; name = "" }
  ' "$workflow"
}

declare -A matrix_context=()
while IFS='|' read -r name context; do
  [[ -n $name ]] || continue
  matrix_context[$name]=$context
done < <(matrix_rows)

for name in "${!context_of_name[@]}"; do
  want=${context_of_name[$name]}
  got=${matrix_context[$name]:-}
  if [[ $got == "$want" ]]; then
    ok "publish-images builds '$name' from $want"
  else
    fail "publish-images builds '$name' from $want" "matrix says '${got:-nothing}'"
  fi
done

for name in "${!matrix_context[@]}"; do
  if [[ -n ${context_of_name[$name]:-} ]]; then
    ok "publish-images' '$name' row is declared"
  else
    fail "publish-images' '$name' row is declared" 'add its row to the table above'
  fi
done

# --- 4. a built pin row names the context it was built from ------------------

# `name|built:<Containerfile>|sha256:...` is what `_publish-image.yml` prints
# for an image this repository builds itself; the path in it is the one the
# matrix built and the one a rebuild will print again.
built_rows() {
  sed -n "s/^[[:space:]]*'\([^|']*\)|built:\([^|']*\)|.*/\1|\2/p" "$pins"
}

while IFS='|' read -r name context; do
  [[ -n $name ]] || continue
  want=${context_of_name[$name]:-}
  if [[ $context == "$want" && -n $want ]]; then
    ok "the pin row for '$name' names $context"
  else
    fail "the pin row for '$name' names $context" \
      "the table declares '${want:-no such image}' for that name"
  fi
done < <(built_rows)

printf '\n%d checks, %d problems\n' "$checks" "$problems"
((problems == 0))
