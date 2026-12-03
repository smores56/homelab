#!/usr/bin/env bash
# Move the mail and calendar pages out of the feed dataset and into the raw
# datasets, leaving the collector's ledgers behind (#1267, T3).
#
# The collector keeps pages and state in one tree today. After T2 it can split
# them: pages under raw/email (Maildir) and raw/calendar (vdir), state still
# under state/agent-feeds. This is the one-time move between the two layouts.
#
# Stop the mail stream and the calendar timer first: the old collector would
# write into the old tree while this runs, and the new one refuses a ledger whose
# page file is not in the page tree yet. The script refuses to run while the
# mail stream is active unless MIGRATE_ALLOW_ACTIVE=1 is set for a fixture.
#
#   migrate-agent-pages.sh            # plan only
#   migrate-agent-pages.sh --apply    # move the pages
#
# A destination that already holds different bytes is refused; a destination with
# the same bytes is the previous run and the source is removed. The state files
# (state.json, recent.jsonl, the per-folder ledgers) are never moved.
set -euo pipefail

feeds=${FEEDS_ROOT:-/var/lib/agent/feeds}
email=${EMAIL_ROOT:-/var/srv/email}
calendar=${CALENDAR_ROOT:-/var/srv/calendar}
owner=${PAGE_OWNER:-1000:1000}

apply=0
for arg in "$@"; do
  case $arg in
    --apply) apply=1 ;;
    --dry-run | -n) apply=0 ;;
    -h | --help)
      printf 'usage: %s [--apply]\n' "${0##*/}"
      exit 0
      ;;
    *)
      printf 'migrate-agent-pages: unknown argument: %s\n' "$arg" >&2
      exit 2
      ;;
  esac
done

die() {
  printf 'migrate-agent-pages: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

[[ -d $feeds ]] || die "no feed dataset at $feeds"
[[ -d $email ]] || die "no email dataset at $email"
[[ -d $calendar ]] || die "no calendar dataset at $calendar"
if [[ $apply == 1 && ${MIGRATE_ALLOW_ACTIVE:-0} != 1 ]] && command -v systemctl >/dev/null; then
  if systemctl is-active --quiet smortress-agent-mail-stream.service 2>/dev/null; then
    die "the mail stream is active; stop it (and the calendar timer) before migrating"
  fi
fi
if [[ $apply == 1 ]]; then
  find "$email" "$calendar" -type f -name '*.migrate.*' -delete 2>/dev/null || true
fi

moved=0
skipped=0
planned=0

move_one() { # source destination
  local source=$1 destination=$2
  if [[ -e $destination ]]; then
    if cmp -s -- "$source" "$destination"; then
      if [[ $apply == 1 ]]; then
        rm -f -- "$source"
      fi
      skipped=$((skipped + 1))
      return
    fi
    die "refusing to overwrite $destination with different bytes"
  fi
  if [[ $apply == 0 ]]; then
    planned=$((planned + 1))
    if ((planned <= 5)); then
      say "would move $source -> $destination"
    fi
    return
  fi
  local owner_args=()
  if [[ $(id -u) == 0 ]]; then
    owner_args=(-o "${owner%:*}" -g "${owner#*:}")
  fi
  install -d -m 0755 "${owner_args[@]}" -- "$(dirname -- "$destination")"
  local staging="$destination.migrate.$$"
  cp -a -- "$source" "$staging"
  mv -f -- "$staging" "$destination"
  rm -f -- "$source"
  moved=$((moved + 1))
  if ((moved % 500 == 0)); then
    say "moved $moved pages"
  fi
}

count=0
while IFS= read -r -d '' source; do
  relative=${source#"$feeds/mail/"}
  move_one "$source" "$email/$relative"
  count=$((count + 1))
done < <(find "$feeds/mail" -type f -path '*/cur/*.eml' -print0 2>/dev/null)

cal_count=0
while IFS= read -r -d '' source; do
  relative=${source#"$feeds/calendar/"}
  move_one "$source" "$calendar/$relative"
  cal_count=$((cal_count + 1))
done < <(find "$feeds/calendar/events" -type f -name '*.ics' -print0 2>/dev/null)

if [[ $apply == 0 ]]; then
  say "plan: $count mail pages, $cal_count calendar pages; $planned would move, $skipped already moved"
  say "run with --apply to move them"
else
  say "moved $moved, skipped $skipped (already present); $count mail pages, $cal_count calendar pages seen"
fi
