#!/usr/bin/env bash
# Hold the rendered platform plane to its references.
#
#   scripts/check/plane-graph.sh
#
# lib-drift.sh proves a unit exists once and that its per-host halves compose.
# This proves the units point at things that exist: an OnFailure= target that the
# image ships, a helper under /usr/libexec the build installs, a timer the image
# enables, and a secret path some step actually produces.
#
# The class this exists for is the one no other gate sees. On 2026-12-01 the
# edge's smoresnet-platform-update.service named OnFailure=smoresnet-page@%n.service
# and the image shipped no such unit, so a failed nightly switch on the internet-
# facing host paged nobody; the runbook described the page, both checkers grepped
# the OnFailure= string, and systemd-analyze verify exits 0 on a dangling
# OnFailure= because the target is expanded at failure time.
#
# Exit 0 when every reference resolves; otherwise one `FAIL <what>: <why>` line
# per problem and `N checks, N problems`, in the style of hosts/server/check.sh.
set -uo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
render=$repo/lib/systemd/render-units.py
templates=$repo/lib/systemd/units

problems=0
checks=0
ok() {
  checks=$((checks + 1))
  printf 'ok   %s\n' "$1"
}
fail() {
  checks=$((checks + 1))
  problems=$((problems + 1))
  printf 'FAIL %s: %s\n' "$1" "$2"
}

# containerfile_of <host>: the image the host's units ship in.
containerfile_of() {
  case $1 in
    server) printf 'hosts/server/Containerfile\n' ;;
    edge) printf 'hosts/edge/Containerfile\n' ;;
    *) return 1 ;;
  esac
}

# resolve_target <target> <unit>: the unit a failure hook instantiates.
#
# %n is the full unit name and %N the same without its suffix, so a template
# hook on a `.service` expands to `page@foo.service.service`. The instantiated
# name is satisfied by its template, which is what has to be shipped.
resolve_target() {
  local target=${1//%n/$2}
  target=${target//%N/${2%.*}}
  if [[ $target == *@* ]]; then
    printf '%s@.service\n' "${target%%@*}"
  else
    printf '%s\n' "$target"
  fi
}

# secret_has_producer <host> <path>: something makes the file a unit reads.
#
# A server secret is written by the boot decrypt from the ciphertext seed, so the
# manifest is the statement that it exists. The edge has no decrypt path: an
# operator stages the file, so hosts/edge/unit-paths.tsv records who makes it and
# the runbook names the step.
secret_has_producer() {
  local host=$1 path=$2 name
  case $path in
    /run/smortress/secrets/*)
      name=${path##*/}
      awk -v want="$name" '$1 == want { found = 1 } END { exit !found }' \
        "$repo/hosts/server/rootfs/usr/share/smortress/secrets.manifest"
      ;;
    *)
      # No decrypt path on the edge: an operator stages the file, and the runbook
      # step that does it is the producer this check can hold to.
      [[ $host == edge ]] || return 1
      grep -qF -- "$path" "$repo/hosts/edge/runbook.md"
      ;;
  esac
}

# installed <containerfile> <binary>: the image builds it in.
#
# A host names the destination (COPY ... /usr/libexec/x) or copies the script its
# install loop derives the binary from (the server's smortress-src strips .sh), so
# both count. A line that only asserts the path exists does not: that is the
# check, not the install, and it passes on a path the image no longer installs.
installed() {
  local cfile=$1 binary=$2 name=${2##*/}
  if grep -nF -- "$binary" "$repo/$cfile" |
    grep -qvE ':[[:space:]]*(test|!|\[|grep)'; then
    return 0
  fi
  grep -qF -- "scripts/$name.sh" "$repo/$cfile"
}

for host in server edge; do
  facts=$repo/lib/hosts.d/$host.env
  containerfile=$(containerfile_of "$host")
  if ! grep -qxF 'PLANE=1' "$facts" 2>/dev/null; then
    fail "$host runs a plane" "lib/hosts.d/$host.env declares none"
    continue
  fi

  out=$(mktemp -d)
  trap 'rm -rf "$out"' EXIT
  if ! python3 "$render" --facts "$facts" --templates "$templates" --out "$out" 2>/dev/null; then
    fail "$host's plane renders" "the renderer refused ${facts#"$repo"/}"
    rm -rf "$out"
    continue
  fi

  # Every failure hook lands on a unit the image ships.
  for unit in "$out"/*; do
    while IFS= read -r target; do
      shipped=$(resolve_target "$target" "${unit##*/}")
      if [[ -f $out/$shipped ]]; then
        ok "${unit##*/} fails into $shipped"
      else
        fail "${unit##*/} fails into $shipped" \
          "OnFailure=$target resolves to a unit this image does not ship"
      fi
    done < <(sed -n 's/^OnFailure=//p' "$unit")
  done
  # A switch that stops paging is the defect this check exists for, so the hook
  # is required rather than merely resolved wherever it appears.
  prefix=$(sed -n 's/^UNIT_PREFIX=//p' "$facts" | tr -d '"')
  if grep -q '^OnFailure=' "$out/$prefix-platform-update.service" 2>/dev/null; then
    ok "the daily switch on $host pages on failure"
  else
    fail "the daily switch on $host pages on failure" \
      "$prefix-platform-update.service carries no OnFailure="
  fi

  # Every helper a unit runs is installed by the image that runs it. A path from
  # the base image is the base's to provide and is skipped: /usr/libexec is the
  # tree this repository installs into.
  for unit in "$out"/*; do
    while IFS= read -r binary; do
      case $binary in
        /usr/libexec/*)
          if installed "$containerfile" "$binary"; then
            ok "${unit##*/} runs the installed $binary"
          else
            fail "${unit##*/} runs the installed $binary" \
              "$containerfile installs no such helper"
          fi
          ;;
      esac
    done < <(sed -n 's/^ExecStart=//p' "$unit" | grep -oE '/usr/libexec/[^ "'+"'"']+' | sort -u)
  done

  # Every timer the plane ships is enabled by the image, and the enable list is
  # the statement: a timer the image ships and never enables is a deploy that
  # never fires.
  for unit in "$out"/*.timer; do
    [[ -f $unit ]] || continue
    name=${unit##*/}
    if grep -qE "^[[:space:]]+${name//./\\.}([[:space:]]|\\\\$)" "$repo/$containerfile"; then
      ok "${name} is enabled"
    else
      fail "${name} is enabled" "$containerfile never enables it"
    fi
  done

  # Every secret path a unit names has a producer.
  while IFS= read -r path; do
    if secret_has_producer "$host" "$path"; then
      ok "$host: $path has a producer"
    else
      fail "$host: $path has a producer" 'no manifest entry, path row or runbook step makes it'
    fi
  done < <(grep -rhoE '/run/smortress/secrets/[^ "]+|/etc/smoresnet/[^ "]+' "$out" | sort -u)

  rm -rf "$out"
  trap - EXIT
done

printf '\n%d checks, %d problems\n' "$checks" "$problems"
((problems == 0))
