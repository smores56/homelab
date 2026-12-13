#!/usr/bin/env bats
# bats file_tags=core
# The one-time Immich media split (#1213, T5): the plan, the move and the
# post-boot verification, without root, podman or a real mount.
load ../../../tests/helpers

setup() {
    export PHOTOS_ROOT=$BATS_TEST_TMPDIR/photos
    export MEDIA_ROOT=$BATS_TEST_TMPDIR/media
    mkdir -p "$PHOTOS_ROOT/library/admin/2024" "$MEDIA_ROOT" "$BATS_TEST_TMPDIR/bin"
    printf 'x' >"$PHOTOS_ROOT/library/admin/2024/a.jpg"
    mkdir -p "$PHOTOS_ROOT/thumbs"
    printf 'x' >"$PHOTOS_ROOT/thumbs/t.jpg"
    cat >"$BATS_TEST_TMPDIR/bin/mountpoint" <<'SH'
#!/bin/sh
exit 0
SH
    cat >"$BATS_TEST_TMPDIR/bin/systemctl" <<'SH'
#!/bin/sh
exit 3
SH
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'SH'
#!/bin/sh
case "$*" in
  *storageTemplate*) printf 'true\n' ;;
  *MediaLocation*) printf '/data/library\n' ;;
  *split_part*) printf '' ;;
  *from\ asset*) printf '2|0|2\n' ;;
  *) exit 1 ;;
esac
SH
    chmod +x "$BATS_TEST_TMPDIR/bin"/*
    export PATH="$BATS_TEST_TMPDIR/bin:$PATH"
    script=hosts/server/scripts/immich-media-split.sh
}

@test "the plan moves nothing" {
    run bash "$script" --dry-run
    assert_success
    assert_output --partial "move library/admin -> $PHOTOS_ROOT/admin"
    assert_output --partial "move thumbs -> $MEDIA_ROOT/thumbs"
    [ -e "$PHOTOS_ROOT/library/admin/2024/a.jpg" ]
}

@test "the apply splits the raw tree from the derived one" {
    run bash "$script" --apply
    assert_success
    [ -e "$PHOTOS_ROOT/admin/2024/a.jpg" ]
    [ ! -e "$PHOTOS_ROOT/library" ]
    [ -e "$MEDIA_ROOT/thumbs/t.jpg" ]
}

@test "the apply refuses when Immich would skip its rewrite" {
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'SH'
#!/bin/sh
printf '/data\n'
SH
    chmod +x "$BATS_TEST_TMPDIR/bin/podman"
    run bash "$script" --apply
    assert_failure
    assert_output --partial "would skip its own path rewrite"
    [ -e "$PHOTOS_ROOT/library/admin/2024/a.jpg" ]
}

@test "the preflight refuses a disabled storage template" {
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'SH'
#!/bin/sh
case "$*" in
  *storageTemplate*) printf 'false\n' ;;
  *MediaLocation*) printf '/data/library\n' ;;
  *) exit 1 ;;
esac
SH
    chmod +x "$BATS_TEST_TMPDIR/bin/podman"
    run bash "$script" --dry-run
    assert_failure
    assert_output --partial "storage template is not enabled"
}

@test "the verify reports a derived tree left in the raw dataset" {
    run bash "$script" --verify
    assert_failure
    assert_output --partial "unexpected $PHOTOS_ROOT/thumbs"
}

@test "the verify passes on the split tree" {
    run bash "$script" --apply
    assert_success
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'SH'
#!/bin/sh
case "$*" in
  *storageTemplate*) printf 'true\n' ;;
  *MediaLocation*) printf '/data\n' ;;
  *split_part*) printf '' ;;
  *from\ asset*) printf '2|0|2\n' ;;
  *) exit 1 ;;
esac
SH
    chmod +x "$BATS_TEST_TMPDIR/bin/podman"
    run bash "$script" --verify
    assert_success
    assert_output --partial "assets: 2 total, 2 under /data/library, 0 under /data/admin"
}

@test "the verify rejects a location rewritten twice" {
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'SH'
#!/bin/sh
case "$*" in
  *storageTemplate*) printf 'true\n' ;;
  *MediaLocation*) printf '/data\n' ;;
  *split_part*) printf '' ;;
  *from\ asset*) printf '2|2|0\n' ;;
  *) exit 1 ;;
esac
SH
    chmod +x "$BATS_TEST_TMPDIR/bin/podman"
    run bash "$script" --verify
    assert_failure
    assert_output --partial "rewritten twice"
}
