#!/usr/bin/env bash
# shellcheck disable=SC2016  # jq filters are single-quoted: $p and $f are jq args
# Prove a restored `feeds` tree still says why a page is gone.
#
#   smortress-restic-feeds-drill <restored-feed-root> [--folder <name>]
#
# <restored-feed-root> is the `feeds` directory a restore wrote, e.g.
#   /var/lib/restic/ssd/drill/feeds/lib/agent/feeds
# so the operator restores the `feeds` unit with smortress-restic-restore-drill
# first and points this at the result. The drill is the second half of that
# procedure: the restore command proves the bytes landed, this proves the marks
# that make the provider's silence readable survived beside them.
#
# The feed is the only copy of the four API sources, so a restore is only a
# restore if it kept:
#
#   a) at least one page the provider stopped listing is still present, with its
#      `absent_since`, one of the three `absence_reason` values, and the bytes
#      the ledger recorded; and
#   b) for one mail folder, that folder's ledger and `mail/state.json` agree on
#      `objects` and `uid` (and `uidvalidity`), because one ledger speaks for its
#      folder and the mailbox document is what speaks for the mailbox.
#
# Exits 0 after printing the evidence it read, non-zero at the first
# disagreement. It never writes to the tree.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage: smortress-restic-feeds-drill <restored-feed-root> [--folder <name>]

  <restored-feed-root>  the `feeds` directory a restore wrote
                        (e.g. <target>/lib/agent/feeds)
  --folder <name>       the mail folder to check (default: the first the
                        mailbox document lists)

The caller restores the unit first, e.g.
  smortress-restic-restore-drill ssd feeds --target "$drill/feeds"
  smortress-restic-feeds-drill "$drill/feeds/lib/agent/feeds"
EOF
}

say() { printf '%s\n' "$*"; }
die() {
  printf '%s: %s\n' "${0##*/}" "$*" >&2
  exit 1
}

feed_root=''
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
      [[ -z $feed_root ]] || {
        usage
        exit 2
      }
      feed_root=$1
      shift
      ;;
  esac
done
[[ -n $feed_root ]] || {
  usage
  exit 2
}
[[ -d $feed_root ]] || die "$feed_root is not a restored feeds tree"

jq_bin=${JQ_BIN:-jq}
sha_bin=${SHA256_BIN:-sha256sum}
python_bin=${PYTHON_BIN:-python3}
command -v "$jq_bin" >/dev/null 2>&1 || die "$jq_bin is not on PATH"
command -v "$sha_bin" >/dev/null 2>&1 || die "$sha_bin is not on PATH"

# (a) One carried page the three provider feeds may hold. A page is carried when
# it is still present but the pass stopped enumerating it, which the ledger
# records as absent_since plus a reason that is not deletion evidence.
feed=''
page=''
for name in calendar finance brave; do
  ledger=$feed_root/$name/state.json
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
[[ -n $page ]] || die "no feed under $feed_root carries a page with absent_since and absence_reason; the restored tree lost the absence ledger"

ledger=$feed_root/$feed/state.json
"$jq_bin" -e --arg p "$page" '
    .pages[$p]
    | .present == true
      and (.absent_since | type == "string" and length > 0)
      and (.absence_reason
           | . == "provider-window"
             or . == "provider-supplies-no-tombstone"
             or . == "provider-retention-expiry")
' "$ledger" >/dev/null || die "$feed/$page is not a carried page the drill can trust"

page_path=$feed_root/$feed/$page
[[ -f $page_path ]] || die "carried page $feed/$page has no bytes in the restored tree"
recorded_sha=$("$jq_bin" -r --arg p "$page" '.pages[$p].sha256' "$ledger")
recorded_size=$("$jq_bin" -r --arg p "$page" '.pages[$p].size' "$ledger")
actual_sha=$("$sha_bin" "$page_path" | cut -d' ' -f1)
actual_size=$(wc -c <"$page_path" | tr -d '[:space:]')
[[ $actual_sha == "$recorded_sha" && $actual_size == "$recorded_size" ]] ||
  die "carried page $feed/$page does not match the ledger ($actual_size/$actual_sha, recorded $recorded_size/$recorded_sha)"

say "$feed/$page: present, absent_since $("$jq_bin" -r --arg p "$page" '.pages[$p].absent_since' "$ledger"), reason $("$jq_bin" -r --arg p "$page" '.pages[$p].absence_reason' "$ledger"), bytes $actual_size sha256 ${actual_sha:0:12}"

# (b) One mail folder. The mailbox document names folders the way the provider
# does; the feed directory is folder_key's name for it, exactly as the stream
# wrote it (data_plane.collectors.stream.imap.folder_key).
mailbox=$feed_root/mail/state.json
[[ -f $mailbox ]] || die "$feed_root/mail/state.json is missing; the mailbox document did not restore"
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

folder_ledger=$feed_root/mail/$folder_dir/state.json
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
say "the restored feeds tree keeps its absence markers"
