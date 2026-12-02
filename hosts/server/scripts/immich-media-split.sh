#!/usr/bin/env bash
# One-time split of Immich's media location (#1213, T5).
#
# /srv/photos was the whole media location: the originals under library/ plus
# every tree Immich derived from them. The raw dataset becomes the library
# directory itself and every derived tree moves to state/immich-media. Immich
# rewrites its own database paths on the first boot with the new media root, so
# this script never touches the database; it refuses to run when the saved
# media location is not the old one, because Immich would then skip the rewrite.
#
#   immich-media-split.sh --dry-run   # default: the plan, nothing moved
#   immich-media-split.sh --apply     # stop Immich first
#   immich-media-split.sh --verify    # after the first boot with the new unit
#
# Run from the checkout as root (podman and the dataset mounts are root's).
set -euo pipefail

photos=${PHOTOS_ROOT:-/srv/photos}
media=${MEDIA_ROOT:-/var/lib/immich/media}
podman_bin=${PODMAN_BIN:-podman}
pg_container=${PG_CONTAINER:-smortress-immich-postgres}
immich_unit=${IMMICH_UNIT:-immich-server.service}
old_location=${OLD_MEDIA_LOCATION:-/data/library}
new_location=${NEW_MEDIA_LOCATION:-/data}
derived=(thumbs encoded-video upload profile backups)

die() {
  printf 'immich-media-split: %s\n' "$*" >&2
  exit 1
}
say() { printf '%s\n' "$*"; }

saved_media_location() {
  "$podman_bin" exec "$pg_container" psql -U immich -d immich -tAc \
    "select value->>'location' from system_metadata where key='MediaLocation'" | tr -d '[:space:]'
}

storage_template_enabled() {
  "$podman_bin" exec "$pg_container" psql -U immich -d immich -tAc \
    "select coalesce(value #>> '{storageTemplate,enabled}', 'false') from system_metadata where key='system-config'" |
    tr -d '[:space:]'
}

originals_dirs() { # storage-label directories still under library/
  local d
  for d in "$photos"/library/*; do [[ -d $d ]] && printf '%s\n' "$d"; done
  return 0
}

preflight() {
  [[ -d $photos ]] || die "$photos is not a directory"
  [[ -d $media ]] || die "$media is not a directory; is state/immich-media mounted?"
  mountpoint -q "$photos" || die "$photos is not a mountpoint"
  mountpoint -q "$media" || die "$media is not a mountpoint"
  local saved
  saved=$(saved_media_location) || die "cannot read the saved media location"
  [[ $saved == "$old_location" ]] ||
    die "saved media location is '${saved:-<empty>}', want $old_location; Immich would skip its own path rewrite"
  [[ $(storage_template_enabled) == true ]] ||
    die "the storage template is not enabled; new uploads would stay in $media instead of $photos (enable it in Administration > Settings > Storage Template)"
  if systemctl is-active --quiet "$immich_unit"; then
    die "$immich_unit is running; stop it first"
  fi
}

plan() {
  local d count=0
  while IFS= read -r d; do
    say "move library/${d##*/} -> $photos/${d##*/}"
    count=1
  done < <(originals_dirs)
  for d in "${derived[@]}"; do
    [[ -e $photos/$d ]] || continue
    say "move $d -> $media/$d (derived)"
    count=1
  done
  ((count == 1)) || say "nothing to move"
}

apply() {
  local d name
  for d in "${derived[@]}"; do
    [[ -e $photos/$d ]] || continue
    [[ -e $media/$d ]] && die "$media/$d already exists; move it aside first"
    mv -- "$photos/$d" "$media/$d"
    say "moved $d to $media"
  done
  while IFS= read -r d; do
    name=${d##*/}
    [[ -e $photos/$name ]] && die "$photos/$name already exists; move it aside first"
    mv -- "$d" "$photos/$name"
    say "moved library/$name to $photos/$name"
  done < <(originals_dirs)
  [[ -d $photos/library ]] && rmdir -- "$photos/library"
  return 0
}

verify() {
  local d bad=0 counts total doubled located saved roots
  for d in "${derived[@]}" library; do
    if [[ -e $photos/$d ]]; then
      say "unexpected $photos/$d"
      bad=1
    fi
  done
  # The boot rewrites the saved media location with the paths. A value still
  # naming the old root means the service skipped its own rewrite.
  saved=$(saved_media_location) || die "cannot read the saved media location"
  say "media location: $saved"
  [[ $saved == "$new_location" ]] || {
    say "saved media location is '${saved:-<empty>}', want $new_location; the boot did not rewrite the paths"
    bad=1
  }
  [[ $(storage_template_enabled) == true ]] || {
    say "the storage template is not enabled; new uploads would stay in $media"
    bad=1
  }
  # The rewrite replaces the old media root with the new one, so a path that
  # keeps its library level lands under $old_location and a derived tree lands
  # under the new root. A path that lost the level (/data/admin/...) is the
  # double rewrite this check exists to catch.
  counts=$("$podman_bin" exec "$pg_container" psql -U immich -d immich -tAc \
    "select count(*),
            count(*) filter (where \"originalPath\" like '/data/admin/%'),
            count(*) filter (where \"originalPath\" like '$old_location/%')
     from asset" |
    tr -d '[:space:]') || die "cannot read the asset counts"
  total=${counts%%|*}
  counts=${counts#*|}
  doubled=${counts%%|*}
  located=${counts##*|}
  say "assets: $total total, $located under $old_location, $doubled under /data/admin"
  if ((${doubled:-0} > 0)); then
    say "the media location was rewritten twice: $doubled paths lost their library level"
    bad=1
  fi
  # Some rows already named a derived tree (encoded-video, upload) before the
  # split. The rewrite moves their prefix like every other path, so they still
  # leave the library tree; they are reported, not failed (SDLC #1219).
  roots=$("$podman_bin" exec "$pg_container" psql -U immich -d immich -tAc \
    "select root || '=' || n from (
       select split_part(\"originalPath\", '/', 3) as root, count(*) as n
       from asset where \"originalPath\" not like '$old_location/%'
       group by 1
     ) s order by root" |
    tr '\n' ' ') || die "cannot read the derived-path rows"
  roots=${roots% }
  [[ -z $roots ]] || say "pre-existing paths in derived trees: $roots"
  ((bad == 0))
}

case ${1:---dry-run} in
  --dry-run)
    preflight
    plan
    ;;
  --apply)
    preflight
    apply
    ;;
  --verify) verify ;;
  *) die 'usage: immich-media-split.sh [--dry-run|--apply|--verify]' ;;
esac
