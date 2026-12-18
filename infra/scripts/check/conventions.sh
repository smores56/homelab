#!/usr/bin/env bash
# The repository conventions ([docs/conventions.md](../docs/conventions.md)),
# held over the tracked tree. One section per rule the tree can express; each
# prints `ok` or `FAIL` and the script exits non-zero if any failed. What the
# tree cannot express is checked elsewhere: doc references by
# infra/scripts/check/doc-refs.py, image ownership in detail by
# infra/scripts/check/app-images.sh, orphans by infra/scripts/check/orphans.py.
#
#   infra/scripts/check/conventions.sh
#
# usage: infra/scripts/check/conventions.sh
set -uo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
cd -- "$repo" || exit 1

# shellcheck source=infra/scripts/check/lib.sh
. "$repo/infra/scripts/check/lib.sh"

mapfile -t tracked < <(machine_tracked)

# --- 1. names ---------------------------------------------------------------
# Snake case where Python's import syntax requires it, kebab everywhere else.
# The names a tool defines by name are not this repository's to choose (a
# Containerfile, a README, Materia's MANIFEST.toml, Pkl's PklProject, Pants's
# BUILD); hidden files and directories, and everything under a host's rootfs/,
# are named by what the machine boots (`sshd_config.d`, `u2f_mappings`).
conventional=' README.md AGENTS.md CODEOWNERS Containerfile Dockerfile Caddyfile LICENSE MANIFEST.toml PklProject BUILD '
kebab='^[a-z0-9]+(-[a-z0-9]+)*$'
snake='^[a-z0-9]+(_[a-z0-9]+)*$'
dunder='^__[a-z]+__$'
# A component in a Python tree is a package, a module, or a word that is already
# both (`tests`, `collectors`); it may be snake. Everything else is kebab.
python_word='^[a-z0-9]+([_-][a-z0-9]+)*$'
extensions='^(\.[a-z0-9]+)*$'

# python_scope <path through this component>: Python's import syntax decides the
# name below infra/lib/python and below each application package, and an application's
# image/ build context is not importable, so its own names are kebab.
python_scope() {
  case $1 in
    infra/lib/python | infra/lib/python/*) return 0 ;;
    # An application package under apps/ is importable Python; its image build
    # context is not, so names there stay kebab.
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
    # reference its config applies to (`ghcr.io-homelab.yaml`).
    [[ $part == rootfs || $part == registries.d ]] && break
    [[ $part == .* ]] && continue
    # `apps/_shared` is a package, not an app: the underscore keeps it out of
    # the per-app image table, and the Python-name rule still applies to its
    # modules below it.
    [[ $head == apps/_shared ]] && continue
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
# The four roots that folded into infra/lib/ and the host trees do not come back.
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
# A unit is a file a host installs, so every one lives under its host root: the
# tree keeps one place to look for what a boot runs. The name is
# infra/scripts/check/names.sh's business -- it holds every unit to the four naming
# buckets and allowlists the identity prefixes that predate the rule.
unit_bad=()
units=0
for path in "${tracked[@]}"; do
  case $path in
    *.service | *.timer | *.socket | *.target | *.path | *.mount | *.automount | *.slice | *.swap | *.device) ;;
    *) continue ;;
  esac
  units=$((units + 1))
  case $path in
    hosts/*/*) continue ;;
    # A generated Materia component is runtime state, not a host tree: the
    # controller installs these resources at runtime, and their source is the
    # committed apps/materia repository, not a host's units/systemd/. The
    # gateway component's Pkl model reads these source unit assets before the
    # renderer emits the generated tree under apps/materia/components/.
    apps/materia/components/*/*) continue ;;
    apps/gateway/*.service) continue ;;
  esac
  unit_bad+=("$path: not under a host root (hosts/<host>/)")
done
if ((${#unit_bad[@]})); then
  fail "$units units live under a host root (${#unit_bad[@]} do not)"
  printf '     %s\n' "${unit_bad[@]}" >&2
else
  ok "$units units live under a host root"
fi

# --- 4. images --------------------------------------------------------------
# The ownership table has one home, infra/scripts/check/app-images.sh: this reads it
# rather than restating it, and app-images.sh holds the rest of what a row
# promises (the Containerfile it builds, its publish row, its pin).
declare -A owner_of=()
while IFS='|' read -r name owner context; do
  [[ -n $name ]] || continue
  owner_of[$context]=$owner
done < <(sed -n "s/^[[:space:]]*'\([^|']*\)|\([^|']*\)|\([^']*\)'.*/\1|\2|\3/p" infra/scripts/check/app-images.sh)

image_bad=()
images=0
for path in "${tracked[@]}"; do
  case $path in
    apps/images/*/Containerfile | apps/*/image/Containerfile) ;;
    *) continue ;;
  esac
  images=$((images + 1))
  owner=${owner_of[$path]:-}
  if [[ -z $owner ]]; then
    image_bad+=("$path: no row in infra/scripts/check/app-images.sh declares its owner")
  fi
done
if ((${#owner_of[@]} == 0)); then
  image_bad+=('infra/scripts/check/app-images.sh: the ownership table could not be read')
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
machine_roots='hosts infra/lib infra/tofu apps'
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
  done < <(awk -v path="$path" '
    {
      line = $0
      gsub(/\\\$HOME/, "", line)
      gsub(/\$\{XDG_[A-Z_]+:-[^}]*\}?/, "", line)
      if (line ~ /^[[:space:]]*(#|\/\/)/) next
      # The one exception: the public bootstrap name redirects to the installer
      # inside the independent user domain of this repository (docs/conventions.md,
      # the boundary section).
      bootstrap = (path == "apps/gateway/Caddyfile" ||
                   path == "apps/materia/components/gateway/Caddyfile" ||
                   path == "hosts/edge/check.sh") &&
                  line ~ /raw\.githubusercontent\.com\/smores56\/homelab\/main\/user\/scripts\/bootstrap\.sh/
      if (!bootstrap && line ~ /(^|[.\/~])dotfiles([^a-zA-Z0-9_-]|$)/) print FNR "\tdotfiles\t" line
      # A word boundary, not a prefix: `HOMELAB_SECRETS_DIR` starts with HOME
      # and expands nothing of a home directory.
      else if (line ~ /\$\{?HOME([^A-Za-z0-9_]|$)/) print FNR "\thome\t" line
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
# Boot SOPS ciphertext is JSON, one file per consumer domain, under secrets/.
# The Materia runtime vault is the one YAML exception, component-scoped under
# apps/materia/secrets/ and owned by the rendered component repository.
cipher_bad=()
ciphertexts=0
for path in "${tracked[@]}"; do
  if [[ $path == secrets/* ]]; then
    ciphertexts=$((ciphertexts + 1))
    [[ $path =~ ^secrets/[a-z0-9]+(-[a-z0-9]+)*\.json$ ]] ||
      cipher_bad+=("$path: not secrets/<domain>.json")
    [[ $path == secrets/index.json ]] && continue
    grep -q '"sops"' -- "$path" ||
      cipher_bad+=("$path: not SOPS ciphertext (no sops metadata)")
  elif [[ $path == apps/materia/secrets/*.yml ]]; then
    ciphertexts=$((ciphertexts + 1))
    grep -q '^sops:' -- "$path" ||
      cipher_bad+=("$path: not SOPS ciphertext (no sops metadata)")
  fi
done
for path in "${tracked[@]}"; do
  case $path in
    secrets/* | apps/materia/secrets/*.yml | tests/* | *.md | docs/*) continue ;;
  esac
  case $path in
    *.json | *.yaml | *.yml) ;;
    *) continue ;;
  esac
  grep -qE '^sops:|^[[:space:]]*"sops":' -- "$path" 2>/dev/null &&
    cipher_bad+=("$path: ciphertext outside secrets/ or the Materia vault")
done
if ((${#cipher_bad[@]})); then
  fail "$ciphertexts ciphertext files follow the domain layout (${#cipher_bad[@]} do not)"
  printf '     %s\n' "${cipher_bad[@]}" >&2
else
  ok "$ciphertexts ciphertext files follow the domain layout"
fi

summary
