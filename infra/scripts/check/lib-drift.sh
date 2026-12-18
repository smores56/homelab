#!/usr/bin/env bash
# Hold infra/lib/ and the host trees to each other: every shared artifact exists once,
# every host installs it from infra/lib/, and nothing still names the copy it replaced.
#
#   infra/scripts/check/lib-drift.sh
#
# Design #1011 asks for one copy per contract and a comparison that fails on
# drift, and SDLC #1024 lands the artifacts that were duplicated: the containers
# policy with the cosign public key and registries.d, the sudoers pair, and the
# greenboot required check. Before this, each of those existed two or three times
# and nothing compared the copies -- a host could run a policy, a gate or a
# health check nobody had reviewed for it.
#
# The comparison is these rules:
#
#   1. one copy. Each shared artifact is found exactly once in the tree, under
#      infra/lib/, plus the test fixture that is deliberately a different key.
#   2. no host keeps a copy. Nothing under a host rootfs holds the policy, the
#      registries.d entry, a sudoers drop-in or a greenboot check, so a host
#      cannot quietly grow its own again.
#   3. every host wires infra/lib/. Each Containerfile names the lib files that host
#      needs, and the image paths it installs them at are the host's data.
#   4. per-host differences are data. The policy composes from the shared
#      contract plus the host's registry table, and the greenboot check carries no
#      host at all while its assertions are that host's file.
#   5. no stale reference. No file in the tree names the path a copy used to
#      have.
#
# Exit 0 when every rule holds; otherwise one `FAIL <what>: <why>` line per
# problem and `N checks, N problems`, in the style of hosts/server/check.sh.
set -uo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)
lib=$repo/infra/lib

# shellcheck source=infra/scripts/check/lib.sh
. "$repo/infra/scripts/check/lib.sh"

# one_copy <what> <expected path> <path regex> [allowed path...]: the artifact is
# at <expected path> and nowhere else except where an allowance says so. This is
# the rule the whole file exists for: a second copy is how the two versions of
# every one of these artifacts came to differ. The search is the whole tree, not
# just the tracked files: a stale copy in an untracked editor backup under a host
# rootfs is the same drift as a committed one.
one_copy() {
  local what=$1 expected=$2 pattern=$3
  shift 3
  local list unexpected allowed
  list=$(tree_files | grep -E "/$pattern\$" | sed "s|^$repo/||" | sort) || true
  for allowed in "$@"; do
    list=$(printf '%s\n' "$list" | grep -vx -- "$allowed") || true
  done
  if [[ $list == "$expected" ]]; then
    ok "one copy of $what"
  else
    unexpected=$(printf '%s\n' "$list" | tr '\n' ' ')
    fail "one copy of $what" "found [${unexpected% }], want [$expected]"
  fi
}

# --- 1. one copy ---------------------------------------------------------------

# The fixture key is a second *file* with this name on purpose: it lets a render
# be proved without the operator's key, and it is not the artifact.
one_copy 'the cosign public key' infra/lib/containers/cosign.pub 'cosign\.pub' \
  tests/fixtures/cosign.pub
one_copy 'the sops env drop-in' infra/lib/sudoers/20-sops-env '20-sops-env'
one_copy 'the human gate drop-in' infra/lib/sudoers/10-human-gate '10-human-gate'
one_copy 'the agent socket keep' infra/lib/sudoers/11-agent-socket '11-agent-socket'
one_copy 'the containers policy' infra/lib/containers/policy.json 'containers/policy\.json'
one_copy 'the registry trust table' infra/lib/containers/policy.d/server.json 'policy\.d/server\.json'
one_copy 'the laptop registry trust table' infra/lib/containers/policy.d/laptop.json 'policy\.d/laptop\.json'
one_copy 'the registries.d entry' infra/lib/containers/registries.d/ghcr.io-homelab.yaml \
  'registries\.d/ghcr\.io-homelab\.yaml'
one_copy 'the greenboot required check' infra/lib/greenboot/required.d/10-health.sh \
  'greenboot/required\.d/10-health\.sh'
# A host that is not in the tree yet is not drift: the pipeline lands before the
# host tree in its own pull request, and the host's identifiers are listed here
# so a host that disappears still does.
for host in server edge tang; do
  [[ -d $repo/hosts/$host ]] || continue
  one_copy "the $host greenboot assertions" "infra/lib/greenboot/assertions.d/$host/10-health.sh" \
    "greenboot/assertions\.d/$host/10-health\.sh"
done

# The boot plane: one authored body per role, rendered into each image at
# build time. The roles are the templates, so a role added to infra/lib/systemd/units/
# is covered here without an edit -- and a second copy of it anywhere is a second
# answer to what a host runs.
for template in "$lib"/systemd/units/*.in; do
  name=$(basename "$template")
  role=${name%.in}
  one_copy "the $role template" "infra/lib/systemd/units/$name" "units/${role//./\\.}\.in"
done

# --- 2. no host keeps a copy ---------------------------------------------------

# The host trees are named one by one rather than globbed, so the list is the
# statement of which trees were checked; a fourth host that grows its own copy
# fails here on the day it appears.
for host_root in hosts/server/rootfs hosts/edge/rootfs hosts/laptop/rootfs hosts/tang/rootfs; do
  for contract in \
    etc/containers/policy.json \
    etc/containers/registries.d \
    etc/sudoers.d/10-human-gate \
    etc/sudoers.d/11-agent-socket \
    etc/sudoers.d/20-sops-env \
    etc/greenboot/check \
    etc/greenboot/assertions.d; do
    if [[ -e $repo/$host_root/$contract ]]; then
      fail "$host_root holds no copy of $contract" 'the copy is in infra/lib/; a host tree states only what is that host'"'"'s'
    else
      ok "$host_root holds no copy of $contract"
    fi
  done
done

# A rendered unit under a host tree is a second body for a role authored in infra/lib/,
# which is what the two trees did before the plane was rendered. The two tree
# paths are that host's layout; the roles come from the templates, so a new role
# needs no edit here.
for layout in 'server:hosts/server/units/systemd' \
  'edge:hosts/edge/rootfs/usr/lib/systemd/system'; do
  host=${layout%%:*}
  dir=${layout#*:}
  for template in "$lib"/systemd/units/*.in; do
    role=$(basename "$template" .in)
    copy=$dir/$role
    if [[ -e $repo/$copy ]]; then
      fail "no host keeps a copy of $role" "$copy is rendered; author it in infra/lib/systemd/units/"
    else
      ok "no host keeps a copy of $role"
    fi
  done
done

# --- 3. every host wires infra/lib/ --------------------------------------------------

# installs <containerfile> <path>...: the Containerfile names each path. This is
# the half a host cannot silently stop doing: a dropped COPY fails these lines,
# and a COPY of a file the artifact does not have fails the build.
installs() {
  local containerfile=$1
  shift
  local path missing=''
  # A host whose tree has not landed yet is not drift: the pipeline lists the
  # host here before its own pull request lands.
  [[ -f $repo/$containerfile ]] || return 0
  for path in "$@"; do
    grep -qF -- "$path" "$repo/$containerfile" || missing="$missing $path"
  done
  if [[ -z $missing ]]; then
    ok "$containerfile installs its infra/lib/ files"
  else
    fail "$containerfile installs its infra/lib/ files" "names no COPY of:$missing"
  fi
}

installs hosts/server/Containerfile \
  infra/lib/systemd/render-units.py \
  infra/lib/systemd/units/ \
  infra/lib/hosts.d/server.env \
  infra/lib/containers/cosign.pub \
  infra/lib/containers/policy.json \
  infra/lib/containers/render-policy.sh \
  infra/lib/containers/policy.d/server.json \
  infra/lib/containers/registries.d/ghcr.io-homelab.yaml \
  infra/lib/sudoers/10-human-gate \
  infra/lib/sudoers/11-agent-socket \
  infra/lib/sudoers/20-sops-env \
  infra/lib/greenboot/required.d/10-health.sh \
  infra/lib/greenboot/assertions.d/server/10-health.sh
installs hosts/edge/Containerfile \
  infra/lib/systemd/render-units.py \
  infra/lib/systemd/units/ \
  infra/lib/hosts.d/edge.env \
  infra/lib/greenboot/required.d/10-health.sh \
  infra/lib/greenboot/assertions.d/edge/10-health.sh
installs hosts/tang/Containerfile \
  infra/lib/systemd/render-units.py \
  'infra/lib/systemd/units/image-update*.in' \
  'infra/lib/systemd/units/tailscale-up.service.in' \
  'infra/lib/systemd/units/firewall-tailscale.service.in' \
  infra/lib/hosts.d/tang.env \
  infra/lib/greenboot/required.d/10-health.sh \
  infra/lib/greenboot/assertions.d/tang/10-health.sh \
  infra/lib/containers/cosign.pub \
  infra/lib/containers/policy.json \
  infra/lib/containers/render-policy.sh \
  infra/lib/containers/policy.d/tang.json \
  infra/lib/containers/registries.d/ghcr.io-homelab.yaml
installs hosts/laptop/Containerfile \
  infra/lib/systemd/render-units.py \
  'infra/lib/systemd/units/sysext-*.in' \
  'infra/lib/systemd/units/image-update*.in' \
  infra/lib/hosts.d/laptop.env \
  infra/lib/containers/cosign.pub \
  infra/lib/containers/policy.json \
  infra/lib/containers/render-policy.sh \
  infra/lib/containers/policy.d/laptop.json \
  infra/lib/containers/registries.d/ghcr.io-homelab.yaml \
  infra/lib/sudoers/10-human-gate \
  infra/lib/sudoers/20-sops-env

# The agent-socket keep is the server's factor: its sudo stack is pam_rssh. The
# laptop's is pam_u2f over HID, so the keep there would hand a root command an
# agent it has no use for.
for containerfile in hosts/edge/Containerfile hosts/laptop/Containerfile; do
  if grep -qF 'infra/lib/sudoers/11-agent-socket' "$repo/$containerfile"; then
    fail "$containerfile installs no agent-socket keep" \
      'the keep belongs to the image whose sudo stack is pam_rssh'
  else
    ok "$containerfile installs no agent-socket keep"
  fi
done

# --- 4. per-host differences are data ------------------------------------------

# The policy a host ships is the shared contract plus its role's registry table,
# and the image asserts at build time that the table names its key by the path the
# image installs. Composing them here is what turns a table that no longer merges
# -- a transport-wide accept, a key at a path nothing installs -- into a failing
# pull request instead of a rejected pull on a booted host.
#
# The roles are the tables, so a role added to policy.d/ is covered without an
# edit. The edge has no table of its own: it is the server image one derivation
# on, so it ships the server's table and its own Containerfile renders nothing.
for role in server laptop tang; do
  # Same rule: a table for a role whose tree has not landed yet is skipped here
  # and checked by the host's own suite once it has.
  [[ -r $lib/containers/policy.d/$role.json ]] || continue
  table=$lib/containers/policy.d/$role.json
  rendered=$("$lib/containers/render-policy.sh" "$role" 2>/dev/null) || rendered=''
  if [[ -z $rendered ]]; then
    fail "infra/lib/containers composes $role" "render-policy.sh $role produced nothing"
    continue
  fi
  ok "infra/lib/containers composes $role"
  if [[ $(jq -r '.default[0].type' <<<"$rendered") == reject ]]; then
    ok "$role rejects by default"
  else
    fail "$role rejects by default" 'the default rule is not reject'
  fi
  if [[ $(jq -r '.transports.docker[""] // "absent"' <<<"$rendered") == absent ]]; then
    ok "$role trusts no repository transport-wide"
  else
    fail "$role trusts no repository transport-wide" \
      'an empty docker scope shadows the default reject for every registry'
  fi
  if [[ $(jq -Sc '.transports.docker' <<<"$rendered") == "$(jq -Sc . "$table")" ]] &&
    [[ $(jq -Sc 'del(.transports.docker)' <<<"$rendered") == "$(jq -Sc . "$lib/containers/policy.json")" ]]; then
    ok "$role's policy is the shared contract plus its own table"
  else
    fail "$role's policy is the shared contract plus its own table" \
      "the render is not exactly policy.json plus policy.d/$role.json"
  fi
done

# The plane: one body per role, and what a host supplies is data. A host name in
# a template is the drift this split exists to prevent, and a host renders the
# roles it runs -- the set is the statement, and a render that quietly lost one is
# a unit the image never ships.
host_tokens=''
for template in "$lib"/systemd/units/*.in; do
  if grep -qE 'smortress|smoresnet|smorespro' "$template"; then
    host_tokens+=" ${template#"$repo"/}"
  fi
done
if [[ -z $host_tokens ]]; then
  ok "the plane templates carry no host"
else
  fail "the plane templates carry no host" \
    "named by:${host_tokens}; a difference belongs in infra/lib/hosts.d/<host>.env"
fi
# host|the COPY fragment that states the set|the globs that are the set. The
# server copies the whole directory and renders the part its own PLANE_TEMPLATES
# names -- the bind unit is the edge's and the Pi's, because this host's zone file
# declares tailscale0 instead of binding it to a zone afterwards, and the sysext
# units are the laptop's. The laptop renders the sysext units it runs plus the
# update pair it stages, and tang the update pair, the join and the bind unit,
# because neither runs the other half. A glob here and a COPY line there are the
# same statement, and the render below is what proves they still name the same
# units.
plane_sets=(
  'server|infra/lib/systemd/units/ /run/build/units/|boot-counter*.in boot-rw.service.in deploy-page@.service.in image-update*.in tailscale-up.service.in'
  'edge|infra/lib/systemd/units/ /run/build/units/|boot-counter*.in boot-rw.service.in deploy-page@.service.in image-update*.in firewall-tailscale.service.in firewall-zones.service.in tailscale-up.service.in'
  'laptop|infra/lib/systemd/units/sysext-*.in infra/lib/systemd/units/image-update*.in /run/build/units/|sysext-*.in image-update*.in'
  'tang|infra/lib/systemd/units/image-update*.in infra/lib/systemd/units/tailscale-up.service.in infra/lib/systemd/units/firewall-tailscale.service.in /run/build/units/|image-update*.in tailscale-up.service.in firewall-tailscale.service.in'
)
for entry in "${plane_sets[@]}"; do
  host=${entry%%|*}
  rest=${entry#*|}
  copy=${rest%%|*}
  globs=${rest#*|}
  facts=$lib/hosts.d/$host.env
  containerfile=hosts/$host/Containerfile
  if ! grep -qxF 'PLANE=1' "$facts"; then
    fail "$host runs the plane" "infra/lib/hosts.d/$host.env has no PLANE=1"
    continue
  fi
  if grep -qF -- "$copy" "$repo/$containerfile"; then
    ok "$containerfile renders $host's template set"
  else
    fail "$containerfile renders $host's template set" \
      "names no COPY of [$copy]"
  fi
  tmpl=$(mktemp -d)
  out=$(mktemp -d)
  # shellcheck disable=SC2086  # the globs are the set: each expands here on purpose
  for glob in $globs; do cp $lib/systemd/units/$glob "$tmpl"/ || true; done
  want=$(find "$tmpl" -maxdepth 1 -name '*.in' -type f -printf '%f\n' |
    sed 's/\.in$//' | sort | tr '\n' ' ') || true
  if ! python3 "$lib/systemd/render-units.py" --facts "$facts" \
    --templates "$tmpl" --out "$out" 2>/dev/null; then
    fail "infra/lib/systemd renders $host" "the renderer refused infra/lib/hosts.d/$host.env"
  else
    got=$(find "$out" -maxdepth 1 -type f -printf '%f\n' | sort | tr '\n' ' ') || true
    # The name is the template's own basename: a render that prefixed the roles
    # again would leave every runbook and checker naming a unit that is not there
    # (decision:units-are-named-by-type-with-no-prefix).
    if [[ $got == "$want" ]]; then
      ok "$host renders its set under the template names"
    else
      fail "$host renders its set under the template names" \
        "rendered [${got% }], want [${want% }]"
    fi
    for unit in image-update.service image-update.timer; do
      if [[ -f $out/$unit ]]; then
        ok "$host's update ships the rendered $unit"
      else
        fail "$host's update ships the rendered $unit" "no $unit in the render"
      fi
    done
  fi
  rm -rf "$tmpl" "$out"
done

# The greenboot required check is one program and what a host asserts is data. A
# host name in the program is the drift this split exists to prevent, and a second
# assertion file in one directory would run whichever the glob ordered last.
runner=$lib/greenboot/required.d/10-health.sh
if [[ -x $runner ]]; then
  ok 'the greenboot check ships executable'
else
  fail 'the greenboot check ships executable' 'greenboot would skip it silently'
fi
if grep -qE 'smortress|smorespro|smoresnet|sammohr' "$runner"; then
  fail 'the greenboot check carries no host' \
    "a host name in ${runner#"$repo"/} belongs in infra/lib/greenboot/assertions.d/<host>/"
else
  ok 'the greenboot check carries no host'
fi
for host in server edge tang; do
  dir=$lib/greenboot/assertions.d/$host
  count=$(find "$dir" -maxdepth 1 -name '*.sh' -type f 2>/dev/null | wc -l)
  if [[ $count == 1 ]]; then
    ok "the $host assertions are one file"
  else
    fail "the $host assertions are one file" "$count files in ${dir#"$repo"/}, want exactly one"
  fi
  file=$dir/10-health.sh
  if grep -qE '^assertions\(\)' "$file" 2>/dev/null; then
    ok "the $host assertions define assertions()"
  else
    fail "the $host assertions define assertions()" \
      "${file#"$repo"/} has none, so the shared check would fail every boot"
  fi
  if grep -qE '^budget=' "$file" 2>/dev/null; then
    ok "the $host assertions set a budget"
  else
    fail "the $host assertions set a budget" "${file#"$repo"/} relies on the program's default"
  fi
  if grep -qE '^check_name=' "$file" 2>/dev/null; then
    ok "the $host assertions name the check"
  else
    fail "the $host assertions name the check" "${file#"$repo"/} leaves the verdict unnamed"
  fi
done

# The deploy program the server installs. The page is the only way an update
# failure is heard; a host whose image lacks it has no deploy path at all.
program=infra/scripts/deploy-page.sh
if grep -qF -- "$program" "$repo/hosts/server/Containerfile"; then
  ok "hosts/server/Containerfile installs $program"
else
  fail "hosts/server/Containerfile installs $program" \
    'the /run/build/libexec COPY line does not name it'
fi

# A host whose updates are its own installs no deploy program: the laptop's
# rpm-ostree layer is not this plane, and a deploy-state library there would be a
# lock and a record nothing reads.
if grep -qF -- 'infra/scripts/deploy-' "$repo/hosts/laptop/Containerfile"; then
  fail 'hosts/laptop/Containerfile installs no deploy program' \
    'the laptop has no deploy plane; the update belongs to the hosts that run one'
else
  ok 'hosts/laptop/Containerfile installs no deploy program'
fi

# --- 5. no stale reference -----------------------------------------------------

# The paths the copies used to have. A script, a workflow or a document that still
# names one is a reader of a file that no longer exists, and the failure it would
# cause -- a missing key, a policy nothing reads -- only shows up on a booted host.
stale=(
  # The old shared-library root: every artifact under it moved into infra/lib/.
  'bootc/lib/'
  'rootfs/etc/containers/registries.d'
  '10-smortress-health.sh'
  '10-edge-health.sh'
  # The namespace the fleet shares before it was named `homelab`: a reader that
  # still resolves one of these reads a path the image no longer writes
  # (decision:shared-state-and-anchors-live-under-homelab).
  'usr/share/smortress'
  'run/smortress'
  'smortress-sysext.pem'
  'registries.d/ghcr.io-smortress.yaml'
  'policy.d/smortress.json'
  'policy.d/smorespro.json'
  'policy.d/smorespi.json'
)
for pattern in "${stale[@]}"; do
  # The replay fixture is the record of what past pushes changed, retired path
  # and all: naming one there is the history, not a reader of it.
  hit=$(grep -rIlF --exclude-dir=.git --exclude-dir=.worktrees --exclude-dir=node_modules \
    --exclude=lib-drift.sh --exclude=lib-drift.bats \
    --exclude=names.allowlist --exclude=reboot-replay.tsv -- "$pattern" "$repo" 2>/dev/null |
    sed "s|^$repo/||" | sort | tr '\n' ' ') || true
  if [[ -z ${hit// /} ]]; then
    ok "nothing names the retired path $pattern"
  else
    fail "nothing names the retired path $pattern" "named by: ${hit% }"
  fi
done

summary
