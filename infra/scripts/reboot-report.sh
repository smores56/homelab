#!/usr/bin/env bash
# An image publish that no boot path justified (SDLC #1333, T4).
#
# A bootc image publish moves `:latest`, and a host that reboots onto it spends a
# reboot for whatever changed. The classifier (.github/workflows/classify-push.yml)
# now routes every push, so a publish means a boot path changed -- but a manual
# dispatch bypasses the classifier, and every publish from before it did not. This
# report names each publish and the boot path that justified it, so a leak is
# visible the week it happens instead of as a reboot nobody counted.
#
# usage:
#   infra/scripts/reboot-report.sh --since <YYYY-MM-DD> [--host <host>]... [--restarts <file>] [--json]
#   infra/scripts/reboot-report.sh --ensure-issue --since <YYYY-MM-DD> [--host <host>]...
#
# The report reads the image workflow's push runs on `main` and classifies each
# run's push range with infra/scripts/check/publish-scope.sh. A run is a publish when
# its `publish` job ran: a run whose job was skipped (the classifier said no) or
# that failed published nothing. A rerun of the same commit is one publish, taken
# from the first attempt that succeeded.
#
# The range is `sha^1..sha`. For the pushes this repository lands on `main` that
# is `github.event.before` -- a merge commit's first parent is the tip the push
# started from -- but the API does not carry `before`, so a multi-commit
# fast-forward push would be read as its last commit alone. A commit with no
# parent (the tree's first) is reported as `unknown`, never as a leak.
#
# A dispatch is a publish too, and the one the classifier cannot see: it is
# listed and classified like a push, because a dispatch of a commit that changed
# no boot path is exactly the reboot this report exists to name.
#
# --ensure-issue owns one issue per offending week: it creates or rewrites the
# week's issue when a publish in it had no boot path, and closes the issue of a
# week in the window that had none. The title is the key, so a rerun edits rather
# than duplicates. A week with no publish at all in the window is not closed: a
# list the API truncated is not a clean week.
#
# The restart column is what the host recorded, and `unknown` when it recorded
# nothing: --restarts takes the host's `/var/lib/homelab/update/restarts.tsv`
# (SDLC #1334), whose lines are `<date>\t<soft|full|none>`. A row takes the first
# recorded restart on or after its date -- that is the window which could have
# applied it, and it is not proof that this publish caused it. Without the file
# the report is the publish side alone, which is measurable without the host.
set -uo pipefail

usage() {
  printf 'usage: %s [--ensure-issue] --since <YYYY-MM-DD> [--host <host>]... [--restarts <file>] [--json]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'reboot-report: %s\n' "$*" >&2
  exit 2
}

mode=report
since=''
json=0
restarts_file=''
hosts=()
while (($#)); do
  case $1 in
    --since)
      [[ -n ${2:-} ]] || {
        usage
        die '--since needs a date'
      }
      since=$2
      shift 2
      ;;
    --host)
      case ${2:-} in
        server | edge | laptop | tang) ;;
        *)
          usage
          die "unknown host: ${2:-}"
          ;;
      esac
      hosts+=("$2")
      shift 2
      ;;
    --ensure-issue)
      mode=issue
      shift
      ;;
    --restarts)
      [[ -n ${2:-} ]] || {
        usage
        die '--restarts needs a file'
      }
      restarts_file=$2
      shift 2
      ;;
    --json)
      json=1
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      usage
      die "unknown argument: $1"
      ;;
  esac
done
[[ -n $since ]] || {
  usage
  die '--since is required'
}
[[ $since =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] ||
  die "--since takes a YYYY-MM-DD date, got: $since"
today=$(date -u +%F)
[[ $since > $today ]] && die "--since is in the future: $since (today is $today)"
if [[ -n $restarts_file ]] && ((${#hosts[@]} != 1)); then
  # The record is one host's: the file names the windows that host ran. One dump
  # applied to four hosts would lend the server's restarts to the laptop, which
  # stages and waits.
  die '--restarts names one host; pass --host with it'
fi
if ((json)) && [[ $mode == issue ]]; then
  usage
  die '--json and --ensure-issue are exclusive'
fi
((${#hosts[@]})) || hosts=(server edge laptop tang)

command -v gh >/dev/null || die 'gh is required'
command -v jq >/dev/null || die 'jq is required'
her=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
classifier=$her/check/publish-scope.sh
[[ -r $classifier ]] || die "missing classifier: $classifier"
repo=$(git rev-parse --show-toplevel 2>/dev/null) || die 'not a git checkout'
cd "$repo" || die "cannot enter $repo"
# The publish job is a reusable workflow, and `gh run view` names its job after
# the definition rather than the caller's key: read the name the definition
# gives it, so the report follows a rename instead of silently reading no job.
publish_job=$(awk '
  /^  publish:/ { in_job = 1; next }
  in_job && /^    name:/ { sub(/^    name:[ ]*/, ""); print; exit }
  in_job && /^  [A-Za-z0-9_-]+:/ { exit }
' .github/workflows/publish-bootc.yml)
[[ -n $publish_job ]] || publish_job=publish

tmp=$(mktemp -d) || die 'cannot create a temp dir'
trap 'rm -rf -- "$tmp"' EXIT HUP INT TERM

# week_of <day>: the Monday of the day's week, the key an issue title carries.
week_of() {
  local day=$1 dow
  dow=$(date -u -d "$day" +%u) || return 1
  date -u -d "$day -$((dow - 1)) days" +%F
}

# restarts: the host's own record, one line per window it labelled. `none` is a
# window that restarted nothing, so no publish is joined to it.
restarts=()
if [[ -n $restarts_file ]]; then
  [[ -r $restarts_file ]] || die "cannot read $restarts_file"
  while IFS=$'\t' read -r stamp what; do
    [[ ${stamp:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T ]] || continue
    case $what in
      soft | full) restarts+=("$stamp"$'\t'"$what") ;;
    esac
  done < <(LC_ALL=C sort "$restarts_file")
fi

# restart_for <timestamp>: the first recorded restart at or after the publish, so
# a publish that landed after the day's window is not joined to that window's
# restart -- the window ran before the publish existed.
restart_for() {
  local want=$1 entry stamp what
  for entry in "${restarts[@]}"; do
    stamp=${entry%%$'\t'*}
    what=${entry#*$'\t'}
    [[ $stamp < $want ]] && continue
    printf '%s\n' "$what"
    return 0
  done
  printf 'unknown\n'
}

# rows: week, date, host, sha, boot paths, runtime paths, boot display, restart, run
rows=$tmp/rows.tsv
: >"$rows"
publishes=0
offenders=0

for host in "${hosts[@]}"; do
  workflow=publish-$host-image.yml
  list=$tmp/runs-$host.json
  # One row per commit: the attempts arrive ordered by commit then attempt, so
  # the first one that got past the job check is the one taken.
  declare -A seen_sha=()
  limit=500
  gh run list --workflow "$workflow" --branch main --limit "$limit" \
    --json attempt,conclusion,createdAt,databaseId,event,headSha,url >"$list" ||
    die "gh run list failed for $workflow"
  if (($(jq 'length' "$list") >= limit)); then
    printf 'reboot-report: %s returned the %s-run limit; older runs are not read\n' \
      "$workflow" "$limit" >&2
  fi
  while IFS=$'\t' read -r id sha date url stamp; do
    [[ -n $id ]] || continue
    [[ -z ${seen_sha[$sha]:-} ]] || continue
    # A run whose publish job was skipped published nothing. The job is named
    # after the definition it calls, sometimes behind its caller's key
    # (`publish / build, push, sign, verify`), so the prefix is stripped before
    # the comparison.
    jobs=$tmp/jobs-$id.json
    gh run view "$id" --json jobs >"$jobs" || die "gh run view failed for $id"
    conclusion=$(jq -r --arg job "$publish_job" '
      def key: sub("^[^/]* / "; "");
      [.jobs[] | select((.name | key) == $job or (.name | key) == "publish")][0].conclusion
        // "missing"' "$jobs")
    case $conclusion in
      skipped | missing) continue ;;
    esac
    seen_sha[$sha]=1
    publishes=$((publishes + 1))
    boot='[]'
    runtime='[]'
    display='unknown'
    before=$(git rev-parse --verify --quiet "$sha^1" 2>/dev/null || true)
    [[ -n $before ]] || before=$(git merge-base origin/main "$sha" 2>/dev/null || true)
    if [[ -n $before ]]; then
      git diff --no-renames --name-only "$before" "$sha" >"$tmp/paths" ||
        die "git diff failed for $sha"
      "$classifier" --host "$host" --paths "$tmp/paths" --json >"$tmp/scope.json" ||
        die "the classifier failed for $sha"
      boot=$(jq -c '[.paths[] | select(.scope == "boot" or .scope == "both") | .path]' \
        "$tmp/scope.json")
      runtime=$(jq -c '[.paths[] | select(.scope == "runtime" or .scope == "both") | .path]' \
        "$tmp/scope.json")
      if (($(jq 'length' <<<"$boot") == 0)); then
        display='-'
        offenders=$((offenders + 1))
      else
        display=$(jq -r '.[0:3] | join(", ")' <<<"$boot")
        (($(jq 'length' <<<"$boot") > 3)) &&
          display+=" (+$(($(jq 'length' <<<"$boot") - 3)) more)"
      fi
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$(week_of "$date")" "$date" "$host" "$sha" "$boot" "$runtime" "$display" \
      "$(restart_for "$stamp")" "$url" "$stamp" >>"$rows"
  done < <(jq -r --arg since "$since" '
      [.[] | select(.event == "push" or .event == "workflow_dispatch")
        | select(.conclusion == "success" and .createdAt[0:10] >= $since)]
      | sort_by(.headSha, .attempt)
      | .[] | [.databaseId, .headSha, .createdAt[0:10], .url, .createdAt] | @tsv' "$list")
done

if ((json)); then
  jq -R -s '[split("\n")[] | select(length > 0) | split("\t") |
    {week: .[0], date: .[1], host: .[2], sha: .[3],
     boot: (.[4] | fromjson), runtime: (.[5] | fromjson),
     restart: .[7], url: .[8], published: .[9]}]
    | sort_by(.date, .host, .sha)' "$rows" >"$tmp/report.json" ||
    die 'cannot render the report'
  cat "$tmp/report.json"
  printf 'reboot-report: %d publish(es), %d with no boot path\n' "$publishes" "$offenders" >&2
else
  # The table is the report; the summary is the line a log reader greps.
  printf 'commit\tdate\thost\tboot path\trestart\trun\n'
  jq -R -s -r '[split("\n")[] | select(length > 0) | split("\t")] |
    sort_by(.[1], .[2], .[3]) | .[] |
    [.[3][0:8], .[1], .[2], .[6], .[7], .[8]] | @tsv' "$rows" >"$tmp/table" ||
    die 'cannot render the report'
  cat "$tmp/table"
  printf 'reboot-report: %d publish(es), %d with no boot path\n' "$publishes" "$offenders"
fi

if [[ $mode == issue ]]; then
  since_monday=$(week_of "$since") || die "cannot resolve the week of $since"
  this_monday=$(week_of "$today") || die 'cannot resolve this week'
  # The open issues this mode owns, keyed by the week in their title. A title is
  # not ownership: anyone can open one, so an issue another author opened is
  # theirs and is left alone. The search narrows the page -- the open list is
  # longer than one page, and a missed issue is a duplicate one.
  actor=$(gh api user --jq .login) || die "cannot resolve the token's actor"
  declare -A issue_of=()
  while IFS=$'\t' read -r number title; do
    [[ -n $number ]] || continue
    week=${title#*(week of }
    issue_of[${week%)}]=$number
  done < <(gh issue list --state open --limit 200 \
    --search 'in:title Reboot budget image published with no boot path' \
    --json number,title,author |
    jq -r --arg actor "$actor" '.[]
      | select(.author.login == $actor)
      | select(.title | startswith("Reboot budget: image published with no boot path (week of "))
      | [.number, .title] | @tsv')

  week=$since_monday
  while :; do
    total=$(awk -F'\t' -v w="$week" '$1 == w' "$rows" | wc -l)
    bare=$(awk -F'\t' -v w="$week" '$1 == w && $7 == "-"' "$rows" | wc -l)
    title="Reboot budget: image published with no boot path (week of $week)"
    number=${issue_of[$week]:-}
    if ((bare > 0)); then
      body=$tmp/body-$week.md
      {
        printf 'The weekly report found %d bootc image publish(es) in the week of %s that changed no boot path, so each moved the :latest tag and could reboot a host for a change that cannot affect what boots.\n\n' \
          "$bare" "$week"
        printf '| commit | date | host | boot path | run |\n| --- | --- | --- | --- | --- |\n'
        awk -F'\t' -v w="$week" '$1 == w && $7 == "-" { printf "| `%.8s` | %s | %s | - | %s |\n", $4, $2, $3, $9 }' \
          "$rows"
        printf '\n%d of the %d publish(es) that week changed a boot path and are not listed.\n\n' \
          "$((total - bare))" "$total"
        printf 'A publish with no boot path is a dispatch, which bypasses .github/workflows/classify-push.yml, or a run from before it. This issue is closed by the first run whose window covers the week with no offender.\n'
      } >"$body"
      if [[ -n $number ]]; then
        gh issue edit "$number" --body-file "$body" || die "cannot update #$number"
      else
        gh issue create --title "$title" --body-file "$body" || die "cannot file $week"
      fi
    elif [[ -n $number ]] && ((total > 0)); then
      # A week the window covers in part is not evidence that it was clean: a
      # run that lands on a Monday sees one day of the week before last, and
      # closing on that would drop the other six. The current week is the one
      # exception -- it is still running, so the window is all there is.
      covered=true
      [[ $week < $since ]] && covered=false
      [[ $week == "$this_monday" ]] && covered=true
      if $covered; then
        gh issue close "$number" \
          --comment "No publish in the week of $week lacked a boot path; the report closes this." ||
          die "cannot close #$number"
      fi
    fi
    [[ $week == "$this_monday" ]] && break
    week=$(date -u -d "$week +7 days" +%F) || die "cannot step a week from $week"
  done
fi
