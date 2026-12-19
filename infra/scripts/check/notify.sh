#!/usr/bin/env bash
# Hold the notify plane to its declaration.
#
#   infra/scripts/check/notify.sh [--repo DIR]
#
# units/platform/state/notify/checks.tsv says which checks this repository answers, how often, and
# who answers them. Nothing else in the tree proves that the declaration and the
# code still describe each other: on 2026-12-01 two checks, `apps` among them,
# had no program left behind them at all, and the only place that showed it
# was two red rows in a web dashboard nobody was watching. This is the check that
# would have failed the pull request that orphaned them.
#
# What it proves, one line each:
#   - the declaration parses: five columns, a known period and grace, unique
#     names, and an integration list that always includes email;
#   - every `notify_ping <name>` call site names a declared check, so a new pinger
#     cannot page a check nobody declared;
#   - every PLANE_PING_KEY a host renders is declared, so a host cannot be told to
#     page a check that does not exist;
#   - every declared check has a pinger, and that file names the check, so a
#     declaration cannot outlive the program behind it;
#   - no retired identifier survives anywhere in the tree;
#   - the document is declared in the index, the decrypt manifest and the
#     secrets documentation.
#
# Exit 0 when every rule holds; otherwise one `FAIL <rule>: <why>` line per
# problem and `N checks, N problems`.
set -uo pipefail

self=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/$(basename -- "${BASH_SOURCE[0]}")
repo=$(cd -- "$(dirname -- "$self")/../../.." && pwd -P)
# shellcheck source=/dev/null
source "$repo/units/platform/state/shell/tsv.bash"
while (($#)); do
  case $1 in
    --repo)
      repo=$(cd -- "${2:?--repo needs a directory}" && pwd -P) || exit 2
      shift 2
      ;;
    -h | --help)
      sed -n '2,9p' "$self"
      exit 0
      ;;
    *)
      printf 'usage: notify.sh [--repo DIR]\n' >&2
      exit 2
      ;;
  esac
done

declaration=$repo/units/platform/state/notify/checks.tsv
document=notifications.yaml
retired='deploy\.ping_url|deploy-ping-url\.yaml|healthchecks\.yaml|restic-ping-url|apps-ping-url|FLEET_PING_URL'

# shellcheck source=infra/scripts/check/lib.sh
. "$repo/infra/scripts/check/lib.sh"

tracked() { # every text file the rules read, minus history, other checkouts and this checker
  tree_files 2>/dev/null |
    grep -E '(/[^/]*\.(sh|yml|md|tsv|in|json)|/Containerfile)$' |
    grep -vxF -- "$self" | sort
}

if [[ ! -r $declaration ]]; then
  fail "the declaration exists" "$declaration is missing"
  printf '%d checks, %d problems\n' "$checks" "$problems"
  exit 1
fi

# --- the declaration itself -------------------------------------------------
declare -A declared=()
declaration_rows=$(tsv_rows "$declaration" 5 5) ||
  fail "the declaration parses" "$declaration has a row without its five columns"
while IFS=$'\t' read -r name period grace delivery pingers; do
  [[ -n $name ]] || continue
  if [[ -z ${pingers:-} ]]; then
    fail "the declaration parses" "$name has no pinger column"
    continue
  fi
  if [[ -n ${declared[$name]:-} ]]; then
    fail "the declaration parses" "$name is declared twice"
    continue
  fi
  declared[$name]=$pingers
  [[ $period =~ ^[0-9]+[smhd]$ ]] ||
    fail "the declaration parses" "$name has period '$period', not a duration like 5m"
  [[ $grace =~ ^[0-9]+[smhd]$ ]] ||
    fail "the declaration parses" "$name has grace '$grace', not a duration like 15m"
  [[ ",$delivery," == *,email,* ]] ||
    fail "every check has a second transport" "$name delivers to '$delivery' and not email"
  IFS=',' read -ra channels <<<"$delivery"
  for channel in "${channels[@]}"; do
    case $channel in
      email | pushover:high | pushover:emergency) ;;
      *) fail "the declaration parses" "$name names an unknown integration '$channel'" ;;
    esac
  done
done <<<"$declaration_rows"
((${#declared[@]})) && ok "the declaration parses: ${#declared[@]} check(s)"

# --- a call site cannot name a check nobody declared ------------------------
before=$problems
while IFS=$'\t' read -r file name; do
  [[ -n ${declared[$name]:-} ]] ||
    fail "every pinger names a declared check" \
      "$file calls notify_ping $name, which $declaration does not declare"
done < <(grep -rHnoE 'notify_ping[[:space:]]+[a-z0-9][a-z0-9._-]*' \
  --include='*.sh' --include='*.yml' --exclude-dir=.git --exclude-dir=.worktrees "$repo" 2>/dev/null |
  sed -E "s#^$repo/##; s#^([^:]+):[0-9]+:notify_ping[[:space:]]+#\1\t#" | sort -u)
((problems == before)) && ok "every pinger names a declared check"

# --- a host cannot be told to page a check nobody declared -------------------
before=$problems
while IFS= read -r fact; do
  name=${fact#PLANE_PING_KEY=}
  [[ -n ${declared[$name]:-} ]] ||
    fail "every host pages a declared check" "PLANE_PING_KEY=$name, which $declaration does not declare"
done < <(grep -hE '^PLANE_PING_KEY=' "$repo"/units/platform/state/hosts.d/*.env 2>/dev/null)
((problems == before)) && ok "every host pages a declared check"

# --- a declaration cannot outlive its pinger --------------------------------
before=$problems
for name in "${!declared[@]}"; do
  for pinger in ${declared[$name]}; do
    if [[ ! -e $repo/$pinger ]]; then
      fail "every declared check has a pinger" "$name names $pinger, which does not exist"
    elif [[ $pinger == units/platform/state/hosts.d/*.env ]]; then
      # A host fact binds a shared unit to this check; the unit's own text then
      # says only {{PLANE_PING_KEY}}, so the fact is the pinger.
      grep -qxF "PLANE_PING_KEY=$name" "$repo/$pinger" ||
        fail "every declared check has a pinger" "$pinger does not set PLANE_PING_KEY=$name"
    # `grep -q` exits at the match and closes the pipe, so the comment filter
    # feeding it is killed by SIGPIPE whenever the scheduler lets the reader
    # finish first; under `pipefail` that 141 reads as "no pinger" on a file
    # that names it. Reading to EOF keeps the pipeline's status the match's.
    elif ! grep -vE '^[[:space:]]*#' "$repo/$pinger" |
      grep -E "notify_ping[[:space:]]+$name([^a-z0-9._-]|\$)" >/dev/null; then
      fail "every declared check has a pinger" "$pinger never calls notify_ping $name"
    fi
  done
done
((problems == before)) && ok "every declared check has a pinger that names it"

# --- a retired identifier cannot come back ----------------------------------
before=$problems
while IFS= read -r hit; do
  [[ -n $hit ]] || continue
  token=$(grep -oE "$retired" <<<"$hit" | head -n 1)
  fail "no retired identifier survives" "${hit%%:*} still names $token"
done < <(tracked | xargs -r grep -nHE "$retired" 2>/dev/null | sed -E "s#^$repo/##")
((problems == before)) && ok "no retired identifier survives"

# --- the document is declared everywhere a secret is declared ---------------
before=$problems
for file in units/secrets/state/index.json \
  hosts/server/rootfs/usr/share/homelab/secrets.manifest docs/secrets.md; do
  if [[ ! -e $repo/$file ]]; then
    fail "the document is declared" "$file does not exist"
  elif ! grep -qF -- "$document" "$repo/$file"; then
    fail "the document is declared" "$file never names $document"
  fi
done
((problems == before)) && ok "the document is declared in every staging file"

summary
