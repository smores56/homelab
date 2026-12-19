#!/usr/bin/env bash
# Hold the four naming buckets over the tracked tree.
#
#   infra/scripts/check/names.sh
#
# docs/conventions.md decides a name by who reads it: an identity name only
# where something outside the fleet addresses the machine, a role name only for
# the artefact that must differ per host, a type name for everything inside an
# image, and `homelab` for the state every host shares. The token is cheap to
# type and impossible to review, so this check is what keeps a new one out:
#
#   1. no unit this tree installs, and no template it renders, carries an
#      identity token in its name;
#   2. a unit names no other host's identity;
#   3. a path literal under /usr/share, /usr/libexec, /usr/lib/systemd, /etc,
#      /run or /var/lib carries no identity token;
#   4. a name this tree gives a unit or a container, and the same kind of path
#      literal, carries no role token where only the role bucket may;
#   5. no Quadlet `ContainerName=` carries an identity token;
#   6. no unit name is installed by two host trees unless it is rendered from
#      infra/lib/systemd/units/*.in;
#   7. no host tree installs a file whose name a template already renders;
#   8. no unit this tree installs is named in infra/scripts/check/names.shadow, where
#      an upstream unit or a `dotfiles` user unit already owns the name, unless
#      the row's second column is the host tree replacing it on purpose;
#   9. a directory a unit asks systemd for, or a `%t/`-style specifier path it
#      writes, carries no identity token: the directive's value is a path every
#      program on the host reads, and the machine is already the reader's.
#
# A comment is prose: the taxonomy allows an identity name in prose about the
# estate, so only a directive is judged. A path literal is named by the first
# component that carries the token, so `/usr/share/homelab/agent/local.json`
# is the one name `/usr/share/homelab` and a namespace moving once shrinks
# one row rather than a hundred.
#
# A name is judged on a word boundary, not as a prefix: the template's basename
# is the installed unit name, so `firewall-smortress.service` is the identity in
# a name exactly as `smortress-firewall.service` is. The role rule reads the
# other end for the same reason `immich-server` is a type name -- a service
# named for what it is, not for the host it runs on -- so only a role *prefix*
# fails, and only on a component that starts the read.
#
# The suites are not judged for a path literal either. A suite asserts that a
# name is *absent* -- `lib-drift.bats` writes a retired health-check path to
# prove a stale path fails -- so allowlisting one would pin a name the tree is
# trying to lose, and the check that name belongs to already fails the day the
# artifact comes back. Checked-in Pants `BUILD` manifests repeat tracked source
# paths as target inputs, so they are not judged for a path literal either.
#
# A runbook's maintenance step is an instruction about the state a *previous*
# image left on a host, so the names it quotes are history rather than a live
# name. A line `<!-- names:legacy -->` exempts the fenced block that follows it --
# the marker is markdown's because a unit file has no history, only what this
# image starts -- and a live instruction outside a marked block is still judged.
# See docs/conventions.md.
#
# The role bucket owns the artefact that must differ per host, and the sysext
# asset and its release are it: `<role>.sysext.raw`, the `.prev` copy the updater
# keeps and `sysext-<role>-latest`, wherever the path puts them, are role
# locations rather than a name inside an image.
#
# No name predating the rule is left, so the list that held them,
# infra/scripts/check/names.allowlist, is gone: a missing file is zero legacy names,
# and a tree that ships one again fails here. The row mechanism stays -- one
# `<name> TAB <task>` per line, which may only shrink, because a row whose name
# is gone fails too -- so a later rename ratchets the same way instead of paying
# for a second list, and a file that comes back is already holdable.
#
# The checker's own files are exempt from its rule: a suite has to be able to
# write the violation it asserts, and this file, the allowlist and the shadow
# list each name every token they refuse -- judging the allowlist by itself
# would let every row keep itself alive. infra/scripts/check/lib-drift.sh makes the
# same exemption for the same reason.
#
# Exit 0 when every rule holds; otherwise one `FAIL <what>: <why>` line per
# problem and `N checks, N problems`, in the style of hosts/server/check.sh.
set -uo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)
cd -- "$repo" || exit 1

# shellcheck source=infra/scripts/check/lib.sh
. "$repo/infra/scripts/check/lib.sh"

allowlist=infra/scripts/check/names.allowlist
shadow=infra/scripts/check/names.shadow
exempt=(
  infra/scripts/check/names.sh
  infra/scripts/check/names.allowlist
  infra/scripts/check/names.shadow
  infra/scripts/tests/names.bats
)

# The nominal name of each host tree's machine: the identity bucket, and the one
# token a name inside an image never carries. docs/conventions.md names all four
# host trees, so each has the identity its names must not carry.
identities=(smortress smoresnet smorespro smorespi)
alts=$(printf '%s|' "${identities[@]}")
alts=${alts%|}
roles=(server edge laptop tang)
role_alts=$(printf '%s|' "${roles[@]}")
role_alts=${role_alts%|}
token_re="(^|[^a-z0-9])($alts)([^a-z0-9]|\$)"
# A name is prefixed by a role, a path component starts with one: the two ends
# are the only shapes a type name cannot take, and both are unambiguous.
role_name_re="^($role_alts)-"
role_part_re="^($role_alts)([^a-z0-9]|\$)"
path_re='/(usr/share|usr/libexec|usr/lib/systemd|etc|run|var/lib)/[A-Za-z0-9._/@%+~-]*'
unit_re='\.(service|timer|socket|target|path|mount|automount|slice|swap|device)$'
# The role bucket's artefacts: the sysext asset, the copy the updater keeps as
# its rollback and the release the host downloads it from.
role_artifact_re="(^|/)($role_alts)\.sysext\.raw(\.prev)?\$|^sysext-($role_alts)-latest\$"

identity_of() { # <host>: the identity token its tree must not put in a name
  case $1 in
    server) printf 'smortress\n' ;;
    edge) printf 'smoresnet\n' ;;
    laptop) printf 'smorespro\n' ;;
    tang) printf 'smorespi\n' ;;
    *) return 1 ;;
  esac
}

# host_of <path>: the host tree a path under hosts/<host>/ belongs to.
host_of() {
  local host=${1#hosts/}
  printf '%s\n' "${host%%/*}"
}

# installed <path>: the path is a file a host installs into a systemd directory,
# drop-in or not, or a Quadlet. The layouts are the host's business, so the test
# is the basename: a unit nested anywhere under a host tree is the same name
# installed, and a copy a layout rule would miss is still a copy.
installed() {
  local base=${1##*/}
  [[ $1 == hosts/*/* ]] || return 1
  [[ $base =~ $unit_re || $base == *.container ]]
}

exempt_path() { # <path>: the checker's own files, which are not judged by it
  local name
  for name in "${exempt[@]}"; do
    [[ $name == "$1" ]] && return 0
  done
  return 1
}

mapfile -t tracked < <(machine_tracked)
judged=()
for path in "${tracked[@]}"; do
  exempt_path "$path" && continue
  judged+=("$path")
done

installed_files() {
  local path
  for path in "${judged[@]}"; do
    installed "$path" && printf '%s\n' "$path"
  done
}

unit_files() { # the installed files that are units, rather than drop-ins
  local path base
  while IFS= read -r path; do
    base=${path##*/}
    [[ $base =~ $unit_re ]] && printf '%s\n' "$path"
  done < <(installed_files)
}

container_files() { # the installed files that are Quadlets
  local path
  while IFS= read -r path; do
    [[ $path == *.container ]] && printf '%s\n' "$path"
  done < <(installed_files)
}

# unit_names: `<name> TAB <where>` per unit this tree installs. A template is
# named by the unit it renders to -- the template's own basename -- so its stem is
# judged in the same breath as a committed unit's name.
unit_names() {
  local path base
  while IFS= read -r path; do
    printf '%s\t%s\n' "${path##*/}" "$path"
  done < <(unit_files)
  for path in infra/lib/systemd/units/*.in; do
    [[ -e $path ]] || continue
    base=${path##*/}
    printf '%s\t%s\n' "${base%.in}" "$path"
  done
}

# container_names: `<name> TAB <where>` per `ContainerName=` a Quadlet declares --
# the name `podman ps`, the journal and this tree's own scripts type.
container_names() {
  local path value
  while IFS= read -r path; do
    while IFS= read -r value; do
      [[ -n $value ]] || continue
      printf '%s\t%s\n' "$value" "$path"
    done < <(sed -n 's/^[[:space:]]*ContainerName=//p' -- "$path" | sed 's/[[:space:]]*$//')
  done < <(container_files)
}

# named_names: every name this tree gives something inside an image.
named_names() {
  unit_names
  container_names
}

# --- the allowlist -------------------------------------------------------------
# A row is a name and the task that removes it, so a stale row can say who owed
# the rename; the file is sorted so a merge that keeps both sides is visible. The
# tree ships no file today, so the block is only entered when one comes back.
declare -A allow_task=()
declare -A seen=()
rows=()
if [[ -f $allowlist ]]; then
  lineno=0
  while IFS=$'\t' read -r name task extra || [[ -n ${name:-} ]]; do
    lineno=$((lineno + 1))
    case $name in '' | '#'*) continue ;; esac
    if [[ -z ${task:-} || -n ${extra:-} ]]; then
      rows+=("$allowlist:$lineno: a row is <name> TAB <task>")
      continue
    fi
    allow_task[$name]=$task
  done <"$allowlist"
fi
if [[ ! -f $allowlist ]]; then
  ok "no $allowlist: no name predates the rule"
else
  if ((${#rows[@]})); then
    fail 'every allowlist row is a name and the task that removes it' "${#rows[@]} are not"
    printf '     %s\n' "${rows[@]}" >&2
  else
    ok 'every allowlist row is a name and the task that removes it'
  fi

  order=$(awk -F'\t' '$0 !~ /^[[:space:]]*#/ && $0 != "" { print $1 }' "$allowlist")
  if [[ $(printf '%s\n' "$order" | LC_ALL=C sort -u) == "${order%$'\n'}" ]]; then
    ok "the allowlist is sorted with one row per name"
  else
    fail "the allowlist is sorted with one row per name" \
      "the rows that are out of order or repeated are: $(printf '%s\n' "$order" | LC_ALL=C sort | uniq -d | paste -sd' ')"
  fi
fi

# judge <list> <name> <where>: an allowlisted name is recorded as still present;
# anything else is a violation of the calling rule. The list is the caller's
# array, named by the first argument.

# summarize <list>: one line per name, with the first place it was found and how
# many other places there are. The name is the unit of the allowlist, so the
# name is the unit of the failure too.
summarize() {
  local -n list=$1
  local entry name where
  local -A at=() count=()
  for entry in "${list[@]}"; do
    name=${entry%%$'\t'*}
    where=${entry#*$'\t'}
    count[$name]=$((${count[$name]:-0} + 1))
    at[$name]=${at[$name]:-$where}
  done
  for name in "${!at[@]}"; do
    if ((${count[$name]} > 1)); then
      printf '%s\t%s (+%d more)\n' "$name" "${at[$name]}" "$((${count[$name]} - 1))"
    else
      printf '%s\t%s\n' "$name" "${at[$name]}"
    fi
  done | LC_ALL=C sort
}
judge() {
  local -n list=$1
  if [[ -n ${allow_task[$2]:-} ]]; then
    seen[$2]=${seen[$2]:-$3}
    return 0
  fi
  list+=("$2"$'\t'"$3")
  return 1
}

# --- 1. a unit is named by its type --------------------------------------------
# The machine is the namespace: a unit exists on one host, so an identity token
# in its name is characters of a fact the reader already has. The token counts on
# a word boundary rather than as a prefix, and a template is judged by the name it
# renders to, because the template's own basename is the installed unit name.
prefixed=()
units=0
while IFS=$'\t' read -r name where; do
  units=$((units + 1))
  [[ $name =~ $token_re ]] || continue
  judge prefixed "$name" "$where"
done < <(unit_names)
if ((${#prefixed[@]})); then
  mapfile -t detail < <(summarize prefixed)
  fail 'no unit or template name carries a host identity' \
    "${#detail[@]} are not allowlisted"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok "$units unit and template names carry no host identity"
fi

# --- 2. a unit names no other host ---------------------------------------------
# A retired host's name inside a live unit is how one machine starts, stops or
# pages for another: it reads as a typo until the day it fires. There is no
# allowance -- the unit is wrong, not early.
foreign=()
scanned=0
while IFS= read -r path; do
  scanned=$((scanned + 1))
  own=$(identity_of "$(host_of "$path")") || continue
  while IFS= read -r hit; do
    number=${hit%%:*}
    line=${hit#*:}
    for token in "${identities[@]}"; do
      [[ $token == "$own" ]] && continue
      re="(^|[^a-z0-9])$token([^a-z0-9]|\$)"
      [[ $line =~ $re ]] || continue
      foreign+=("$path:$number names $token")
    done
  done < <(grep -nE "($alts)" -- "$path" 2>/dev/null | grep -vE '^[0-9]+:[[:space:]]*#')
done < <(installed_files)
if ((${#foreign[@]})); then
  fail 'no unit names another host' "${#foreign[@]} do"
  printf '     %s\n' "${foreign[@]}" >&2
else
  ok "$scanned units name no host but their own"
fi

# --- 3. a path under an image root carries no token -----------------------------
# These six roots are where an image and its operator meet, so a token here is the
# identity name in the place a reader is most likely to trust it. The name
# reported is the literal truncated at the component that carries the token, so
# the row that disappears when a namespace moves is the namespace's. The same pass
# keeps the role-shaped literals for rule 4: a component that starts with a role
# token is the role bucket where only the artefact that differs per host may.
sources=()
for path in "${judged[@]}"; do
  case $path in tests/* | */tests/* | BUILD | */BUILD) continue ;; esac
  sources+=("$path")
done
mapfile -t literals_found < <(git grep -nE "($alts)|/($role_alts)([^a-z0-9]|\$)" -- "${sources[@]}" |
  awk -v pathre="$path_re" -v tokre="$token_re" -v rolere="$role_part_re" '
    {
      split($0, head, ":")
      file = head[1]
      lineno = head[2]
      rest = $0
      sub(/^[^:]*:[0-9]+:/, "", rest)
      while (match(rest, pathre)) {
        literal = substr(rest, RSTART, RLENGTH)
        rest = substr(rest, RSTART + RLENGTH)
        count = split(literal, part, "/")
        sofar = ""
        identity = 0
        role = 0
        for (i = 1; i <= count; i++) {
          if (part[i] == "") continue
          sofar = sofar "/" part[i]
          if (!identity && part[i] ~ tokre) {
            print "identity\t" sofar "\t" file ":" lineno
            identity = 1
          }
          if (!role && part[i] ~ rolere) {
            print "role\t" sofar "\t" file ":" lineno
            role = 1
          }
          if (identity && role) break
        }
      }
    }' | sort -u)

# A marker exempts the block it introduces: an operator instruction about the
# state a previous image left behind is history, and the names it quotes are not
# the image's. Only a document carries a marker -- a unit has no history, only
# what this image starts.
declare -A legacy_block=()
for path in "${sources[@]}"; do
  case $path in *.md) ;; *) continue ;; esac
  while IFS= read -r lineno; do
    legacy_block["$path:$lineno"]=1
  done < <(awk '
    /^[[:space:]]*<!--[[:space:]]*names:legacy[[:space:]]*-->[[:space:]]*$/ { legacy = 1; next }
    legacy && /^[[:space:]]*(```|~~~)/ { legacy = 0; fenced = 1; next }
    legacy { next }
    fenced && /^[[:space:]]*(```|~~~)/ { fenced = 0; next }
    fenced { print FNR }
  ' "./$path")
done
if ((${#legacy_block[@]})); then
  kept=()
  for entry in "${literals_found[@]}"; do
    IFS=$'\t' read -r kind name where <<<"$entry"
    [[ -n ${legacy_block[$where]:-} ]] || kept+=("$entry")
  done
  if ((${#kept[@]})); then literals_found=("${kept[@]}"); else literals_found=(); fi
  ok "${#legacy_block[@]} lines inside a marked migration block are not judged"
fi

literals=()
for entry in "${literals_found[@]}"; do
  IFS=$'\t' read -r kind name where <<<"$entry"
  [[ $kind == identity ]] || continue
  judge literals "$name" "$where"
done
if ((${#literals[@]})); then
  mapfile -t detail < <(summarize literals)
  fail 'no path under an image root carries a host identity' \
    "${#detail[@]} names are not allowlisted"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok 'no path under an image root carries a host identity'
fi

# --- 4. a name a host decides is not named by role -----------------------------
# A role name belongs to the artefact that must differ per host, so a name this
# tree gives an image -- a unit, a template's unit, a container -- is not one: the
# image is already that host's. Only the unambiguous shapes count. A role prefix
# fails, and so does a path component that starts with one, while `immich-server`
# is a type name, `agent-local` is an agent, and prose is prose.
roles_named=()
roled=0
while IFS=$'\t' read -r name where; do
  roled=$((roled + 1))
  [[ $name =~ $role_name_re ]] || continue
  [[ $name =~ $role_artifact_re ]] && continue
  judge roles_named "$name" "$where"
done < <(named_names)
for entry in "${literals_found[@]}"; do
  IFS=$'\t' read -r kind name where <<<"$entry"
  [[ $kind == role ]] || continue
  [[ $name =~ $role_artifact_re ]] && continue
  judge roles_named "$name" "$where"
done
if ((${#roles_named[@]})); then
  mapfile -t detail < <(summarize roles_named)
  fail 'no name or path is prefixed by a role' \
    "${#detail[@]} names are not allowlisted"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok "$roled unit, template and container names carry no role prefix"
fi

# --- 5. a container is named by its type ---------------------------------------
# `ContainerName=` is the name the host types: `podman ps`, the journal, the CNI
# network and this tree's own scripts read it, and the machine is the namespace.
containers=()
quadlets=0
while IFS=$'\t' read -r name where; do
  quadlets=$((quadlets + 1))
  [[ $name =~ $token_re ]] || continue
  judge containers "$name" "$where"
done < <(container_names)
if ((${#containers[@]})); then
  mapfile -t detail < <(summarize containers)
  fail 'no container carries a host identity in its name' \
    "${#detail[@]} names are not allowlisted"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok "$quadlets Quadlet container names carry no host identity"
fi

# --- 6. one name is one body ---------------------------------------------------
# The same unit name installed by two host trees is two bodies a reader cannot
# tell apart from the name, which is how the two copies of the plane came to
# differ. A rendered unit is the one legitimate shared name: the differences are
# in the host's facts, not in a second file. The name is read from the basename,
# so a copy nested in a layout this file does not know is still a second body.
declare -A host_of_name=()
while IFS= read -r path; do
  base=${path##*/}
  host=$(host_of "$path")
  case ${host_of_name[$base]:-} in
    *" $host "*) ;;
    '') host_of_name[$base]=" $host " ;;
    *) host_of_name[$base]+="$host " ;;
  esac
done < <(unit_files)
shared=()
for base in "${!host_of_name[@]}"; do
  read -r -a trees <<<"${host_of_name[$base]}"
  ((${#trees[@]} > 1)) || continue
  [[ -f infra/lib/systemd/units/$base.in ]] && continue
  shared+=("$base: installed by ${trees[*]}")
done
if ((${#shared[@]})); then
  fail 'one unit name is one body' "${#shared[@]} are not rendered from infra/lib/systemd/units/"
  printf '     %s\n' "${shared[@]}" >&2
else
  ok 'no unit name is installed by two host trees outside the renderer'
fi

# --- 7. a host installs no copy of a rendered unit -----------------------------
# `infra/lib/systemd/units/<name>.in` renders to `<name>` in every image that runs the
# plane, so a committed file of that name under a host tree is a second body for
# one name: whichever the build copies last wins, and the next host's rename lands
# on one of the two. lib-drift.sh compares the two layouts it knows; the name is
# the same drift, so this reads it from the basename wherever it sits.
copies=()
while IFS= read -r path; do
  base=${path##*/}
  [[ -f infra/lib/systemd/units/$base.in ]] || continue
  copies+=("$base: $path is rendered from infra/lib/systemd/units/$base.in")
done < <(installed_files)
if ((${#copies[@]})); then
  fail 'no host tree installs a copy of a rendered unit' "${#copies[@]} do"
  printf '     %s\n' "${copies[@]}" >&2
else
  ok 'no host tree installs a copy of a rendered unit'
fi

# --- 8. a name a layer above already owns --------------------------------------
# The laptop runs this homelab image and a `dotfiles` user session, and any host runs
# its base image's units, and a bare name is the one shape that can collide
# between the layers: whichever unit started is not something the name says. The
# list is static by design -- see names.shadow.
#
# A name a tree replaces on purpose -- the tang host states the tailscaled
# daemon's flags where upstream's unit reads them from a file its image does not
# have -- carries the tree in the row's second column and is allowed there alone:
# the replacement is a decision, and the same name installed by any other tree is
# still two bodies for one name. A template renders into every host, so a
# marked row never covers one.
declare -A shadow_tree=()
shadow_names=()
while IFS=$'\t' read -r name tree || [[ -n ${name:-} ]]; do
  [[ -n $name ]] || continue
  shadow_names+=("$name")
  shadow_tree[$name]=${tree:-}
done < <(sed -n '/^[[:space:]]*#/d; s/[[:space:]]*$//; /^$/d; p' "$shadow")
shadowed=()
replaced=0
while IFS= read -r path; do
  name=${path##*/}
  [[ -v shadow_tree[$name] ]] || continue
  tree=${shadow_tree[$name]}
  if [[ -n $tree && $tree == "hosts/$(host_of "$path")" ]]; then
    replaced=$((replaced + 1))
    continue
  fi
  shadowed+=("$name"$'\t'"$path")
done < <(unit_files)
for template in infra/lib/systemd/units/*.in; do
  name=${template##*/}
  [[ -v shadow_tree[${name%.in}] ]] || continue
  shadowed+=("${name%.in}"$'\t'"$template")
done
if ((${#shadowed[@]})); then
  mapfile -t detail < <(summarize shadowed)
  fail 'no unit shadows an upstream or dotfiles unit' \
    "${#detail[@]} install one outside the tree that replaces it"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok "no unit shadows one of the ${#shadow_names[@]} names a layer above owns, outside ${replaced} deliberate replacements"
fi

# --- 9. a directory a unit asks systemd for is named by its type ----------------
# Every directive below is a path systemd creates or points the unit at, and the
# specifier forms are the same path written from the unit's side. The rules above
# judge a unit's filename and the literals under the image roots; the value the
# unit asks for is a name in the one namespace every program on the host reads,
# and it is the machine's name there. A `:mode` suffix is a permission and is
# stripped before the name is read; a comment is still prose.
dirs=()
scanned=0
while IFS=$'\t' read -r hit name where; do
  [[ -n $hit ]] || continue
  scanned=$((scanned + 1))
  [[ $hit == 1 ]] || continue
  judge dirs "$name" "$where"
done < <(git grep -nE \
  '^[[:space:]]*(RuntimeDirectory|StateDirectory|CacheDirectory|LogsDirectory|ConfigurationDirectory)=|%[tSCL]/' \
  -- "${judged[@]}" | awk -v tokre="$token_re" '
    {
      sep = index($0, ":")
      file = substr($0, 1, sep - 1)
      head = substr($0, sep + 1)
      sep = index(head, ":")
      lineno = substr(head, 1, sep - 1)
      rest = substr(head, sep + 1)
      if (rest ~ /^[[:space:]]*#/) next
      n = 0
      if (rest ~ /^[[:space:]]*(RuntimeDirectory|StateDirectory|CacheDirectory|LogsDirectory|ConfigurationDirectory)=/) {
        value = rest
        sub(/^[^=]*=/, "", value)
        sub(/[[:space:]]+$/, "", value)
        m = split(value, word, /[[:space:]]+/)
        for (i = 1; i <= m; i++) {
          sub(/:.*$/, "", word[i])
          cand[++n] = word[i]
        }
      }
      tail = rest
      while (match(tail, /%[tSCL]\/[A-Za-z0-9._\/@%+~-]*/)) {
        cand[++n] = substr(tail, RSTART, RLENGTH)
        tail = substr(tail, RSTART + RLENGTH)
      }
      for (i = 1; i <= n; i++) {
        s = cand[i]
        off = 0
        hit = 0
        while (off < length(s) && match(substr(s, off + 1), /[^\/]+/)) {
          start = off + RSTART
          end = start + RLENGTH - 1
          if (substr(s, start, RLENGTH) ~ tokre) {
            print "1\t" substr(s, 1, end) "\t" file ":" lineno
            hit = 1
            break
          }
          off = end
        }
        if (!hit) print "0\t-\t" file ":" lineno "#" i
      }
    }' | LC_ALL=C sort -u)
if ((${#dirs[@]})); then
  mapfile -t detail < <(summarize dirs)
  fail 'no directory a unit asks systemd for carries a host identity' \
    "${#detail[@]} names are not allowlisted"
  printf '     %s\n' "${detail[@]}" >&2
else
  ok "$scanned directory values and specifier paths carry no host identity"
fi

# --- 10. the ratchet -----------------------------------------------------------
# The allowlist's other half: a row whose name no longer appears is a rename
# that landed without the row, and the row is what tells the next reader which
# task still owed one.
gone=()
for name in "${!allow_task[@]}"; do
  [[ -n ${seen[$name]:-} ]] && continue
  gone+=("$name (${allow_task[$name]})")
done
if ((${#gone[@]})); then
  fail "every allowlist row is still in the tree" \
    "${#gone[@]} are gone: delete the row, the task named in it has run"
  printf '     %s\n' "${gone[@]}" >&2
elif [[ -f $allowlist ]]; then
  ok "the allowlist's $((${#allow_task[@]})) names are all still in the tree"
fi

summary
