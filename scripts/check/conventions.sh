#!/usr/bin/env bash
# The repository conventions ([docs/conventions.md](../docs/conventions.md)),
# held over the tracked tree. One section per rule the tree can express; each
# prints `ok` or `FAIL` and the script exits non-zero if any failed. What the
# tree cannot express is checked elsewhere: doc references by
# scripts/check/doc-refs.py, image ownership in detail by
# scripts/check/app-images.sh, orphans by scripts/check/orphans.py.
#
#   scripts/check/conventions.sh
#
# usage: scripts/check/conventions.sh
set -uo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$repo" || exit 1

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

mapfile -t tracked < <(git ls-files)

# --- 1. names ---------------------------------------------------------------
# Snake case where Python's import syntax requires it, kebab everywhere else.
# Three names are not this repository's to choose: the files a tool defines by
# name (a Containerfile, a README), hidden files and directories, and everything
# under a host's rootfs/, which is installed at its absolute path and is
# therefore named by what the machine boots (`sshd_config.d`, `u2f_mappings`).
conventional=' README.md AGENTS.md CODEOWNERS Containerfile Dockerfile Caddyfile LICENSE '
kebab='^[a-z0-9]+(-[a-z0-9]+)*$'
snake='^[a-z0-9]+(_[a-z0-9]+)*$'
dunder='^__[a-z]+__$'
# A component in a Python tree is a package, a module, or a word that is already
# both (`tests`, `collectors`); it may be snake. Everything else is kebab.
python_word='^[a-z0-9]+([_-][a-z0-9]+)*$'
extensions='^(\.[a-z0-9]+)*$'

# python_scope <path through this component>: Python's import syntax decides the
# name below lib/python and below each application package, and an application's
# image/ build context is not importable, so its own names are kebab.
python_scope() {
  case $1 in
    lib/python | lib/python/*) return 0 ;;
    apps | apps/*/image | apps/*/image/*) return 1 ;;
    apps/*) return 0 ;;
  esac
  return 1
}

name_bad=()
named=0
for path in "${tracked[@]}"; do
  IFS=/ read -r -a parts <<<"$path"
  last=$((${#parts[@]} - 1))
  named=$((named + 1))
  head=''
  for ((i = 0; i <= last; i++)); do
    part=${parts[i]}
    head=${head:+$head/}$part
    # `rootfs/` and a containers `registries.d/` are named by the machine: the
    # first by the absolute path it is installed at, the second by the image
    # reference its config applies to (`ghcr.io-smortress.yaml`).
    [[ $part == rootfs || $part == registries.d ]] && break
    [[ $part == .* ]] && continue
    [[ $conventional == *" $part "* ]] && continue
    if ((i == last)) && [[ $part == *.py ]] && python_scope "$head"; then
      stem=${part%.py}
      [[ $stem =~ $snake || $stem =~ $dunder ]] || name_bad+=("$path: '$part' is not a snake_case module")
      continue
    fi
    # A systemd template or instance (`name@.service`, `name@instance.service.d`)
    # is kebab on both sides of the `@`.
    if [[ $part == *@* ]]; then
      templated=${part//@/ }
      all=true
      for word in $templated; do
        word=${word#.}
        stem=${word%%.*}
        extension=${word#"$stem"}
        [[ $stem =~ $kebab && $extension =~ $extensions ]] || all=false
      done
      $all && continue
    fi
    stem=${part%%.*}
    extension=${part#"$stem"}
    [[ $extension =~ $extensions ]] || {
      name_bad+=("$path: '$part' is not kebab-case")
      continue
    }
    [[ $stem =~ $kebab ]] && continue
    python_scope "$head" && [[ $stem =~ $python_word ]] && continue
    name_bad+=("$path: '$part' is not kebab-case")
  done
done
if ((${#name_bad[@]})); then
  fail "$named tracked paths follow the naming rule (${#name_bad[@]} do not)"
  printf '     %s\n' "${name_bad[@]}" >&2
else
  ok "$named tracked paths follow the naming rule"
fi

# --- 2. layout --------------------------------------------------------------
# The four roots that folded into lib/ and the host trees do not come back.
old_roots=()
for root in libs bootc units ignition; do
  found=$(git ls-files -- "$root/*" "$root")
  [[ -z $found ]] || old_roots+=("$root/: ${found%%$'\n'*}")
done
if ((${#old_roots[@]})); then
  fail 'no old root is back (libs/, bootc/, units/, ignition/)'
  printf '     %s\n' "${old_roots[@]}" >&2
else
  ok 'no old root is back (libs/, bootc/, units/, ignition/)'
fi

# --- 3. units ---------------------------------------------------------------
# Every unit carries its host's prefix; a name systemd derives from a path
# cannot, and carries a Description= instead. A drop-in of an upstream unit
# takes that unit's name, so only a drop-in of a unit this tree installs is
# judged here.
declare -A host_prefix=([server]=smortress- [edge]=smoresnet- [laptop]=smorespro-)
unit_bad=()
units=0
for path in "${tracked[@]}"; do
  case $path in
    *.service | *.timer | *.socket | *.target | *.path | *.mount | *.automount | *.slice | *.swap | *.device) ;;
    *) continue ;;
  esac
  units=$((units + 1))
  host=''
  case $path in
    hosts/*/*) host=${path#hosts/} && host=${host%%/*} ;;
  esac
  want=${host_prefix[$host]:-}
  if [[ -z $want ]]; then
    unit_bad+=("$path: not under a host root (hosts/<host>/)")
    continue
  fi
  stem=${path##*/}
  stem=${stem%.*}
  stem=${stem%%@*}
  if [[ $stem == "$want"* ]]; then
    continue
  fi
  other=''
  for prefix in "${host_prefix[@]}"; do
    [[ $stem == "$prefix"* ]] && other=$prefix
  done
  if [[ -n $other ]]; then
    unit_bad+=("$path: carries $other, and $host units carry $want")
    continue
  fi
  grep -qE '^Description=' "$path" ||
    unit_bad+=("$path: no $want prefix and no Description= for a path-derived name")
done
if ((${#unit_bad[@]})); then
  fail "$units units carry their host prefix or a Description= (${#unit_bad[@]} do not)"
  printf '     %s\n' "${unit_bad[@]}" >&2
else
  ok "$units units carry their host prefix or a Description="
fi

# --- 4. images --------------------------------------------------------------
# The ownership table has one home, scripts/check/app-images.sh: this reads it
# rather than restating it, and app-images.sh holds the rest of what a row
# promises (the Containerfile it builds, its publish row, its pin).
declare -A owner_of=()
while IFS='|' read -r name owner context; do
  [[ -n $name ]] || continue
  owner_of[$context]=$owner
done < <(sed -n "s/^[[:space:]]*'\([^|']*\)|\([^|']*\)|\([^']*\)'.*/\1|\2|\3/p" scripts/check/app-images.sh)

image_bad=()
images=0
for path in "${tracked[@]}"; do
  case $path in
    images/*/Containerfile | apps/*/image/Containerfile) ;;
    *) continue ;;
  esac
  images=$((images + 1))
  owner=${owner_of[$path]:-}
  if [[ -z $owner ]]; then
    image_bad+=("$path: no row in scripts/check/app-images.sh declares its owner")
  fi
done
if ((${#owner_of[@]} == 0)); then
  image_bad+=('scripts/check/app-images.sh: the ownership table could not be read')
fi
if ((${#image_bad[@]})); then
  fail "$images images have a declared owner (${#image_bad[@]} do not)"
  printf '     %s\n' "${image_bad[@]}" >&2
else
  ok "$images images have a declared owner"
fi

# --- 5. the machine / dotfiles boundary -------------------------------------
# A machine file may not read a dotfiles checkout, and a file the machine ships
# may not read a home directory. Prose and tests are out of scope: a runbook
# documents the human side, and a test asserts the absence it names.
#
# Two shapes are not a home directory: `\$HOME` is a pattern that matches the
# text, not an expansion of it, and `${XDG_CACHE_HOME:-$HOME/.cache}` is the
# default the XDG base-directory spec itself defines for an overridable
# variable. Everything else that expands a home path fails.
machine_roots='hosts lib images apps backrest'
boundary_bad=()
for path in "${tracked[@]}"; do
  case $path in
    *.md | docs/*) continue ;;
  esac
  shipped=''
  for root in $machine_roots; do
    [[ $path == "$root"/* ]] && shipped=1
  done
  [[ -n $shipped ]] || continue
  # A comment states what the file does not depend on ("a reboot without any
  # dotfiles still starts it"); it cannot create the dependency, so it is not
  # read here.
  while IFS=$'\t' read -r number kind text; do
    text=${text#"${text%%[![:space:]]*}"}
    if [[ $kind == dotfiles ]]; then
      boundary_bad+=("$path:$number: reads a dotfiles checkout: $text")
    else
      boundary_bad+=("$path:$number: expands a home directory: $text")
    fi
  done < <(awk '
    {
      line = $0
      gsub(/\\\$HOME/, "", line)
      gsub(/\$\{XDG_[A-Z_]+:-[^}]*\}?/, "", line)
      if (line ~ /^[[:space:]]*(#|\/\/)/) next
      if (line ~ /(^|[.\/~])dotfiles([^a-zA-Z0-9_-]|$)/) print FNR "\tdotfiles\t" line
      else if (line ~ /\$\{?HOME/) print FNR "\thome\t" line
    }
  ' "$path")
done
if ((${#boundary_bad[@]})); then
  fail "no machine file reads a dotfiles checkout or a home directory (${#boundary_bad[@]} do not)"
  printf '     %s\n' "${boundary_bad[@]}" >&2
else
  ok 'no machine file reads a dotfiles checkout or a home directory'
fi

# --- 6. ciphertext ----------------------------------------------------------
# All SOPS ciphertext is JSON, one file per consumer domain, under secrets/.
cipher_bad=()
ciphertexts=0
for path in "${tracked[@]}"; do
  [[ $path == secrets/* ]] || continue
  ciphertexts=$((ciphertexts + 1))
  [[ $path =~ ^secrets/[a-z0-9]+(-[a-z0-9]+)*\.json$ ]] ||
    cipher_bad+=("$path: not secrets/<domain>.json")
  [[ $path == secrets/index.json ]] && continue
  grep -q '"sops"' -- "$path" ||
    cipher_bad+=("$path: not SOPS ciphertext (no sops metadata)")
done
for path in "${tracked[@]}"; do
  case $path in
    secrets/* | tests/* | *.md | docs/*) continue ;;
  esac
  case $path in
    *.json | *.yaml | *.yml) ;;
    *) continue ;;
  esac
  grep -qE '^sops:|^[[:space:]]*"sops":' -- "$path" 2>/dev/null &&
    cipher_bad+=("$path: ciphertext outside secrets/")
done
if ((${#cipher_bad[@]})); then
  fail "$ciphertexts ciphertext files are secrets/<domain>.json (${#cipher_bad[@]} are not)"
  printf '     %s\n' "${cipher_bad[@]}" >&2
else
  ok "$ciphertexts ciphertext files are secrets/<domain>.json"
fi

printf '\n%d checks, %d problems\n' "$checks" "$problems"
((problems == 0))
