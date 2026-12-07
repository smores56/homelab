#!/usr/bin/env bats
# bats file_tags=core
# The cache migration (SDLC #1380 T2): the documented order, an idempotent
# second run, a refusal when both sides hold data, the post-boot verify and the
# reverse move. The suite roots every path under $BATS_TEST_TMPDIR and disables
# the real dataset creation, so no pool, mount or systemd is touched.
#
#   bats tests/core/cache-migration.bats
load ../helpers

script=hosts/server/scripts/migrate-cache.sh

setup() {
    [ -r "$script" ]
    root=$BATS_TEST_TMPDIR
    export CACHE_ROOT=$root/cache
    export CACHE_DATASET=tank/cache
    export MIGRATE_DATASET=0
    export MIGRATE_ALLOW_ACTIVE=1
    export TENANT_USER=nobody
    export MODEL_SOURCE=$root/old/model
    export IMMICH_MEDIA_SOURCE=$root/old/media
    export VALKEY_SOURCE=$root/old/valkey
    export ML_CACHE_SOURCE=$root/old/ml-cache
    export TENANT_HOME=$root/tenanthome
    export TENANT_STORAGE_SOURCE=$root/old/containers
    mkdir -p "$MODEL_SOURCE" "$IMMICH_MEDIA_SOURCE/thumbs" \
        "$VALKEY_SOURCE/appendonlydir" "$ML_CACHE_SOURCE/hub" \
        "$TENANT_STORAGE_SOURCE/overlay" "$TENANT_HOME/.config/containers"
    printf 'model\n' >"$MODEL_SOURCE/model.gguf"
    printf 'thumb\n' >"$IMMICH_MEDIA_SOURCE/thumbs/t.jpg"
    printf 'aof\n' >"$VALKEY_SOURCE/appendonlydir/appendonly.aof"
    printf 'cache\n' >"$ML_CACHE_SOURCE/hub/blob"
    printf 'layer\n' >"$TENANT_STORAGE_SOURCE/overlay/layer"
    printf '[storage]\ngraphroot = "/var/lib/cache/apps/containers"\n' \
        >"$TENANT_HOME/.config/containers/storage.conf"
}

@test "the plan names the moves in order and changes nothing" {
    run bash "$script" --dry-run
    assert_success
    assert_output --partial "plan: model $MODEL_SOURCE -> $CACHE_ROOT/agent/model"
    assert_output --partial "plan: immich-media $IMMICH_MEDIA_SOURCE -> $CACHE_ROOT/immich/media"
    assert_output --partial "plan: valkey $VALKEY_SOURCE -> $CACHE_ROOT/immich/valkey"
    assert_output --partial "plan: ml-cache $ML_CACHE_SOURCE -> $CACHE_ROOT/immich/ml-cache"
    assert_output --partial "plan: containers $TENANT_STORAGE_SOURCE -> $CACHE_ROOT/apps/containers"
    [ -f "$MODEL_SOURCE/model.gguf" ]
    [ ! -e "$CACHE_ROOT" ]
}

@test "apply moves every tree to the cache root" {
    run bash "$script" --apply
    assert_success
    [ -f "$CACHE_ROOT/agent/model/model.gguf" ]
    [ -f "$CACHE_ROOT/immich/media/thumbs/t.jpg" ]
    [ -f "$CACHE_ROOT/immich/valkey/appendonlydir/appendonly.aof" ]
    [ -f "$CACHE_ROOT/immich/ml-cache/hub/blob" ]
    [ -f "$CACHE_ROOT/apps/containers/overlay/layer" ]
    [ -d "$MODEL_SOURCE" ] && [ -z "$(ls -A "$MODEL_SOURCE")" ]
    [ -d "$TENANT_STORAGE_SOURCE" ] && [ -z "$(ls -A "$TENANT_STORAGE_SOURCE")" ]
}

@test "a second apply is a no-op" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --apply
    assert_success
    assert_output --partial "model: source is empty"
    [ -f "$CACHE_ROOT/agent/model/model.gguf" ]
}

@test "a destination with different bytes is refused" {
    mkdir -p "$CACHE_ROOT/immich/media/thumbs"
    printf 'other\n' >"$CACHE_ROOT/immich/media/thumbs/t.jpg"
    run bash "$script" --apply
    assert_failure
    assert_output --partial "both $IMMICH_MEDIA_SOURCE and $CACHE_ROOT/immich/media hold data"
    [ -f "$IMMICH_MEDIA_SOURCE/thumbs/t.jpg" ]
    [ -f "$MODEL_SOURCE/model.gguf" ]
    [ ! -e "$CACHE_ROOT/agent/model/model.gguf" ]
}

@test "verify fails while a source still holds data" {
    run bash "$script" --verify
    assert_failure
    assert_output --partial "source still holds data"
}

@test "verify passes after the move" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --verify
    assert_success
    assert_output --partial "migrate-cache: verify passed"
}

@test "rollback moves every tree back and removes the tenant storage config" {
    run bash "$script" --apply
    assert_success
    run bash "$script" --rollback
    assert_success
    [ -f "$MODEL_SOURCE/model.gguf" ]
    [ -f "$IMMICH_MEDIA_SOURCE/thumbs/t.jpg" ]
    [ -f "$VALKEY_SOURCE/appendonlydir/appendonly.aof" ]
    [ -f "$ML_CACHE_SOURCE/hub/blob" ]
    [ -f "$TENANT_STORAGE_SOURCE/overlay/layer" ]
    [ ! -e "$TENANT_HOME/.config/containers/storage.conf" ]
    assert_output --partial "rollback move complete"
}

@test "apply creates the dataset when it is absent" {
    fake=$root/zfs
    cat >"$fake" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >>"$ZFS_LOG"
case $1 in
  list) exit 1 ;;
  create | mount) exit 0 ;;
  *) exit 0 ;;
esac
SH
    chmod +x "$fake"
    export ZFS_LOG=$root/zfs.log
    run env MIGRATE_DATASET=1 ZFS="$fake" bash "$script" --apply
    assert_success
    grep -q '^create -o canmount=on -o mountpoint=.* tank/cache$' "$ZFS_LOG"
}
