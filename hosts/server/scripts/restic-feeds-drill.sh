#!/usr/bin/env bash
# shellcheck disable=SC2016  # jq filters are single-quoted: $p and $f are jq args
# Prove a restored `feeds` unit still says why a page is gone, and still holds
# the page.
#
#   restic-feeds-drill <restored-feeds-target> [--folder <name>]
#
# <restored-feeds-target> is the directory a restore of the `feeds` unit wrote,
# e.g.
#   /var/lib/restic/ssd/drill/feeds
# so the operator restores the `feeds` unit with restic-restore-drill
# first and points this at the result. The unit is three datasets (SDLC #1267):
# the mail pages at <target>/email, the calendar pages at <target>/calendar, and
# the ledgers at <target>/lib/agent/feeds. The drill is the second half of that
# procedure: the restore command proves the bytes landed, this proves the marks
# that make the provider's silence readable survived beside them, and that the
# ledger still names the page the raw datasets hold.
#
# The feed is the only copy of the four API sources, so a restore is only a
# restore if it kept:
#
#   a) at least one page the provider stopped listing is still present, with its
#      `absent_since`, one of the three `absence_reason` values, and the bytes
#      the ledger recorded;
#   b) for one mail folder, that folder's ledger and `mail/state.json` agree on
#      `objects` and `uid` (and `uidvalidity`), because one ledger speaks for its
#      folder and the mailbox document is what speaks for the mailbox; and
#   c) that folder's page bytes are in raw/email: the row names the address the
#      page lives at, so a message the provider re-files between folders is still
#      one file, and the drill resolves it through the ledger rather than through
#      the folder's name.
#
# Exits 0 after printing the evidence it read, non-zero at the first
# disagreement. It never writes to the tree.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: restic-feeds-drill <restored-feeds-target> [--folder <name>]

  <restored-feeds-target>  the directory the `feeds` unit restored into
                           (e.g. <target> from "restore-drill ssd feeds")
  --folder <name>          the mail folder to check (default: the first the
                           mailbox document lists)

The caller restores the unit first, e.g.
  restic-restore-drill ssd feeds --target "$drill"
  restic-feeds-drill "$drill"/feeds
EOF
}

say() { printf '%s\n' "$*"; }
die() {
  printf '%s: %s\n' "${0##*/}" "$*" >&2
  exit 1
}

target=''
folder=''
while (($#)); do
  case $1 in
    --folder)
      folder=${2-}
      [[ -n $folder ]] || {
        usage
        exit 2
      }
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    -*)
      usage
      exit 2
      ;;
    *)
      [[ -z $target ]] || {
        usage
        exit 2
      }
      target=$1
      shift
      ;;
  esac
done
[[ -n $target ]] || {
  usage
  exit 2
}
[[ -d $target ]] || die "$target is not a restored feeds target"

# A pre-service restore target keeps /email, /calendar and /lib/agent/feeds; the
# service plane records /raw/... and /state/.... Accept both until the reader
# migration (T7) drops the legacy family.
if [[ -d $target/raw && -d $target/state ]]; then
  state_root=$target/state/agent/feeds
  email_root=$target/raw/email
  calendar_root=$target/raw/calendar
else
  state_root=$target/lib/agent/feeds
  email_root=$target/email
  calendar_root=$target/calendar
fi
[[ -d $state_root ]] || die "$state_root is not the restored feed ledger tree"

jq_bin=${JQ_BIN:-jq}
sha_bin=${SHA256_BIN:-sha256sum}
python_bin=${PYTHON_BIN:-python3}
command -v "$jq_bin" >/dev/null 2>&1 || die "$jq_bin is not on PATH"
command -v "$sha_bin" >/dev/null 2>&1 || die "$sha_bin is not on PATH"

# (a) One carried page the three provider feeds may hold. A page is carried when
# it is still present but the pass stopped enumerating it, which the ledger
# records as absent_since plus a reason that is not deletion evidence. The page
# is the raw dataset's: calendar keeps its pages in raw/calendar, and the other
# two API feeds keep theirs under the feed tree beside their ledger.
feed=''
page=''
for name in calendar finance browsing; do
  ledger=$state_root/$name/state.json
  [[ -f $ledger ]] || continue
  page=$(
    "$jq_bin" -r '
            .pages
            | to_entries[]
            | select(.value.present == true
                     and .value.absent_since != null
                     and .value.absence_reason != null)
            | .key' "$ledger" | head -n 1
  )
  [[ -n $page ]] || continue
  feed=$name
  break
done
[[ -n $page ]] || die "no feed under $state_root carries a page with absent_since and absence_reason; the restored tree lost the absence ledger"

ledger=$state_root/$feed/state.json
"$jq_bin" -e --arg p "$page" '
    .pages[$p]
    | .present == true
      and (.absent_since | type == "string" and length > 0)
      and (.absence_reason
           | . == "provider-window"
             or . == "provider-supplies-no-tombstone"
             or . == "provider-retention-expiry")
' "$ledger" >/dev/null || die "$feed/$page is not a carried page the drill can trust"

case $feed in
  calendar)
    [[ -d $calendar_root ]] || die "$calendar_root is not the restored raw/calendar tree"
    pages_root=$calendar_root
    ;;
  *) pages_root=$state_root/$feed ;;
esac

page_path=$pages_root/$page
[[ -f $page_path ]] || die "carried page $feed/$page has no bytes in $pages_root"
recorded_sha=$("$jq_bin" -r --arg p "$page" '.pages[$p].sha256' "$ledger")
recorded_size=$("$jq_bin" -r --arg p "$page" '.pages[$p].size' "$ledger")
actual_sha=$("$sha_bin" "$page_path" | cut -d' ' -f1)
actual_size=$(wc -c <"$page_path" | tr -d '[:space:]')
[[ $actual_sha == "$recorded_sha" && $actual_size == "$recorded_size" ]] ||
  die "carried page $feed/$page does not match the ledger ($actual_size/$actual_sha, recorded $recorded_size/$recorded_sha)"

say "$feed/$page: present, absent_since $("$jq_bin" -r --arg p "$page" '.pages[$p].absent_since' "$ledger"), reason $("$jq_bin" -r --arg p "$page" '.pages[$p].absence_reason' "$ledger"), bytes $actual_size sha256 ${actual_sha:0:12}"

# (b) One mail folder. The mailbox document names folders the way the provider
# does; the raw dataset directory is folder_key's name for it, exactly as the
# stream wrote it (data_plane.collectors.stream.imap.folder_key).
mailbox=$state_root/mail/state.json
[[ -f $mailbox ]] || die "$state_root/mail/state.json is missing; the mailbox document did not restore"
if [[ -z $folder ]]; then
  folder=$("$jq_bin" -r '.folders | keys | first // empty' "$mailbox")
fi
[[ -n $folder ]] || die "the mailbox document lists no folder to check"

case $folder in
  */* | *:* | *%*)
    command -v "$python_bin" >/dev/null 2>&1 || die "$python_bin is not on PATH"
    folder_dir=$("$python_bin" -c '
import sys
import urllib.parse

name = sys.argv[1]
print("%" + urllib.parse.quote(name, safe=""))
' "$folder") || die "$python_bin could not encode the folder name $folder"
    ;;
  *) folder_dir=$folder ;;
esac

folder_ledger=$state_root/mail/$folder_dir/state.json
[[ -f $folder_ledger ]] || die "the mailbox document names $folder, but $folder_ledger did not restore"

ledger_objects=$("$jq_bin" -r '.counts.objects' "$folder_ledger")
ledger_uid=$("$jq_bin" -r '.watermark.uid // empty' "$folder_ledger")
ledger_epoch=$("$jq_bin" -r '.watermark.uidvalidity // empty' "$folder_ledger")
mailbox_objects=$("$jq_bin" -r --arg f "$folder" '.folders[$f].objects // empty' "$mailbox")
mailbox_uid=$("$jq_bin" -r --arg f "$folder" '.folders[$f].uid // empty' "$mailbox")
mailbox_epoch=$("$jq_bin" -r --arg f "$folder" '.folders[$f].uidvalidity // empty' "$mailbox")

[[ -n $mailbox_objects ]] || die "the mailbox document does not describe $folder"
[[ $ledger_objects == "$mailbox_objects" ]] ||
  die "$folder: folder ledger counts.objects $ledger_objects, mailbox document $mailbox_objects"
[[ $ledger_uid == "$mailbox_uid" ]] ||
  die "$folder: folder ledger watermark.uid $ledger_uid, mailbox document $mailbox_uid"
[[ $ledger_epoch == "$mailbox_epoch" ]] ||
  die "$folder: folder ledger watermark.uidvalidity $ledger_epoch, mailbox document $mailbox_epoch"

say "mail/$folder: folder ledger and mailbox document agree on objects $ledger_objects, uid $ledger_uid, uidvalidity $ledger_epoch"

# (c) The folder's pages are raw/email's. The ledger speaks for pages by the
# provider's own key and records the address each one lives at, so the key has to
# resolve to that address in the page dataset with the bytes the ledger stored; a
# ledger that outlived its pages is the state that looks like a restore and reads
# like a deletion.
# The first live page in one jq read: a pipe into head would end jq with EPIPE and
# this script is set -o pipefail.
page_key=$("$jq_bin" -r '
    [.pages | to_entries[] | select(.value.present == true) | .key][0] // empty' "$folder_ledger")
[[ -n $page_key ]] || die "$folder: the folder ledger records no live page to check"
[[ -d $email_root ]] || die "$email_root is not the restored raw/email tree"
folder_page=$("$jq_bin" -r --arg p "$page_key" '.pages[$p].address // empty' "$folder_ledger")
if [[ -n $folder_page ]]; then
  page_path=$email_root/$folder_page
else
  # A ledger written before pages were stored by content names the page inside
  # its own folder; a restore of that snapshot still drills, at its own layout.
  folder_page=$folder_dir/$page_key
  page_path=$email_root/$folder_page
fi
[[ -f $page_path ]] || die "mail/$folder/$folder_page has no bytes in $email_root; the raw email dataset did not restore"
recorded_sha=$("$jq_bin" -r --arg p "$page_key" '.pages[$p].sha256' "$folder_ledger")
recorded_size=$("$jq_bin" -r --arg p "$page_key" '.pages[$p].size' "$folder_ledger")
actual_sha=$("$sha_bin" "$page_path" | cut -d' ' -f1)
actual_size=$(wc -c <"$page_path" | tr -d '[:space:]')
[[ $actual_sha == "$recorded_sha" && $actual_size == "$recorded_size" ]] ||
  die "mail/$folder/$folder_page does not match the folder ledger ($actual_size/$actual_sha, recorded $recorded_size/$recorded_sha)"
say "mail/$folder/$folder_page: bytes $actual_size sha256 ${actual_sha:0:12} matches the folder ledger"

say "the restored feeds tree keeps its absence markers"
