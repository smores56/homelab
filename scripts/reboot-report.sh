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
#   scripts/reboot-report.sh --since <YYYY-MM-DD> [--host <host>]... [--json]
#   scripts/reboot-report.sh --ensure-issue --since <YYYY-MM-DD> [--host <host>]...
#
# The report reads the image workflow's push runs on `main` and classifies each
# run's push range with scripts/check/publish-scope.sh. A run is a publish when
# its `publish` job ran: a run whose job was skipped (the classifier said no) or
# that failed published nothing. A rerun of the same commit is one publish, taken
# from the first attempt that succeeded.
#
# The push range is `sha^1..sha`, which is what `github.event.before` holds for a
# push to `main`: a merge commit's first parent is the tip the push started from.
# A commit with no parent (the tree's first) is reported as `unknown`, never as a
# leak.
#
# --ensure-issue owns one issue per offending week: it creates or rewrites the
# week's issue when a publish in it had no boot path, and closes the issue of a
# week in the window that had none. The title is the key, so a rerun edits rather
# than duplicates. A week with no publish at all in the window is not closed: a
# list the API truncated is not a clean week.
#
# The restart column is `unknown` until the host reports what it did (#1334): the
# publish side is measurable without the host.
set -uo pipefail

usage() {
  printf 'usage: %s [--ensure-issue] --since <YYYY-MM-DD> [--host <host>]... [--json]\n' \
    "${0##*/}" >&2
}

die() {
  printf 'reboot-report: %s\n' "$*" >&2
  exit 2
}

mode=report
since=''
json=0
hosts=()
while (($#)); do
  case $1 in
    --since)
      [[ -n ${2:-} ]] || { usage; die '--since needs a date'; }
      since=$2
      shift 2
      ;;
    --host)
      case ${2:-} in
        server | edge | laptop | tang) ;;
        *) usage; die "unknown host: ${2:-}" ;;
      esac
      hosts+=("$2")
      shift 2
      ;;
    --ensure-issue)
      mode=issue
      shift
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
[[ -n $since ]] || { usage; die '--since is required'; }
[[ $since =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] ||
  die "--since takes a YYYY-MM-DD date, got: $since"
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

# rows: week, date, host, sha, boot paths, runtime paths, boot display, restart, run
rows=$tmp/rows.tsv
: >"$rows"
publishes=0
offenders=0

for host in "${hosts[@]}"; do
  workflow=publish-$host-image.yml
  list=$tmp/runs-$host.json
  limit=500
  gh run list --workflow "$workflow" --branch main --limit "$limit" \
    --json attempt,conclusion,createdAt,databaseId,event,headSha,url >"$list" ||
    die "gh run list failed for $workflow"
  if (($(jq 'length' "$list") >= limit)); then
    printf 'reboot-report: %s returned the %s-run limit; older runs are not read\n' \
      "$workflow" "$limit" >&2
  fi
  while IFS=$'\t' read -r id sha date url; do
    [[ -n $id ]] || continue
    # A run whose publish job was skipped published nothing. The key and the
    # display name are both accepted: a run from before the definition named it
    # reports the key.
    jobs=$tmp/jobs-$id.json
    gh run view "$id" --json jobs >"$jobs" || die "gh run view failed for $id"
    conclusion=$(jq -r --arg job "$publish_job" \
      '[.jobs[] | select(.name == $job or .name == "publish")][0].conclusion // "missing"' \
      "$jobs")
    case $conclusion in
      skipped | missing) continue ;;
    esac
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
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$(week_of "$date")" "$date" "$host" "$sha" "$boot" "$runtime" "$display" \
      unknown "$url" >>"$rows"
  done < <(jq -r --arg since "$since" '
      [.[] | select(.event == "push" and .conclusion == "success" and .createdAt[0:10] >= $since)]
      | group_by(.headSha) | map(min_by(.attempt)) | sort_by(.createdAt)
      | .[] | [.databaseId, .headSha, .createdAt[0:10], .url] | @tsv' "$list")
done

if ((json)); then
  jq -R -s '[split("\n")[] | select(length > 0) | split("\t") |
    {week: .[0], date: .[1], host: .[2], sha: .[3],
     boot: (.[4] | fromjson), runtime: (.[5] | fromjson),
     restart: null, url: .[8]}]
    | sort_by(.date, .host, .sha)' "$rows"
  printf 'reboot-report: %d publish(es), %d with no boot path\n' "$publishes" "$offenders" >&2
else
  # The table is the report; the summary is the line a log reader greps.
  printf 'commit\tdate\thost\tboot path\trestart\trun\n'
  jq -R -s -r '[split("\n")[] | select(length > 0) | split("\t")] |
    sort_by(.[1], .[2], .[3]) | .[] |
    [.[3][0:8], .[1], .[2], .[6], .[7], .[8]] | @tsv' "$rows"
  printf 'reboot-report: %d publish(es), %d with no boot path\n' "$publishes" "$offenders"
fi

if [[ $mode == issue ]]; then
  since_monday=$(week_of "$since") || die "cannot resolve the week of $since"
  this_monday=$(week_of "$(date -u +%F)") || die 'cannot resolve this week'
  # The open issues this mode owns, keyed by the week in their title.
  declare -A issue_of=()
  while IFS=$'\t' read -r number title; do
    [[ -n $number ]] || continue
    week=${title#*(week of }
    issue_of[${week%)}]=$number
  # The search narrows the page: the open list is longer than any limit this
  # token would read in one go, and a missed issue is a duplicate one.
  done < <(gh issue list --state open --limit 200 \
    --search 'in:title Reboot budget image published with no boot path' \
    --json number,title |
    jq -r '.[] | select(.title | startswith("Reboot budget: image published with no boot path (week of ")) | [.number, .title] | @tsv')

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
        gh issue edit "$number" --body-file "$body"
      else
        gh issue create --title "$title" --body-file "$body"
      fi
    elif [[ -n $number ]] && ((total > 0)); then
      gh issue close "$number" \
        --comment "No publish in the week of $week lacked a boot path; the report closes this."
    fi
    [[ $week == "$this_monday" ]] && break
    week=$(date -u -d "$week +7 days" +%F) || die "cannot step a week from $week"
  done
fi
