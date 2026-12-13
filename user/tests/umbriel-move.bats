#!/usr/bin/env bats
# umbriel-move reorders tabs inside a group and falls through to the normal
# window move at the group edge, so tabs can move out and plain windows can
# move into a group.
load helpers

setup() {
    helper=$dotfiles_root/desktop-linux/.local/bin/umbriel-move
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    export JQ_BIN=/usr/bin/jq

    cat >"$fake/umbriel" <<'EOF'
#!/bin/sh
printf 'umbriel %s\n' "$*" >>"$CALLS"
case $1 in
    windows) [ -n "${FAKE_WINDOWS:-}" ] && printf '%s\n' "$FAKE_WINDOWS" ;;
esac
exit 0
EOF
    chmod +x "$fake/umbriel"
    export PATH=$fake:/usr/bin:/bin
}

@test "a middle tab moves one place up" {
    export FAKE_WINDOWS='[
        {"id":"tab1","workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false},
        {"id":"tab2","workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":true},
        {"id":"tab3","workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":false}
    ]'
    run "$helper" up
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg column-move-tab-previous'
    refute_line 'umbriel msg window-move-up'
}

@test "a middle tab moves one place down" {
    export FAKE_WINDOWS='[
        {"id":"tab1","workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false},
        {"id":"tab2","workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":true},
        {"id":"tab3","workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":false}
    ]'
    run "$helper" down
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg column-move-tab-next'
    refute_line 'umbriel msg window-move-down'
}

@test "the first tab moves out upward at the group edge" {
    export FAKE_WINDOWS='[
        {"id":"tab1","workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":true},
        {"id":"tab2","workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":false}
    ]'
    run "$helper" up
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-move-up'
    refute_line 'umbriel msg column-move-tab-previous'
}

@test "the last tab moves out downward at the group edge" {
    export FAKE_WINDOWS='[
        {"id":"tab1","workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false},
        {"id":"tab2","workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":true}
    ]'
    run "$helper" down
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-move-down'
    refute_line 'umbriel msg column-move-tab-next'
}

@test "a one-tab group uses the normal move" {
    export FAKE_WINDOWS='[
        {"id":"only","workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":true}
    ]'
    run "$helper" down
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-move-down'
}

@test "a plain stacked window uses the normal move" {
    export FAKE_WINDOWS='[
        {"id":"row2","workspace":"w","column":1,"tabbed":false,"tab_index":-1,"active":true}
    ]'
    run "$helper" up
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-move-up'
}

@test "a floating or stacking window falls back to the normal move" {
    export FAKE_WINDOWS='[
        {"id":"float","workspace":"w","column":-1,"tabbed":false,"tab_index":-1,"active":true}
    ]'
    run "$helper" down
    assert_success
    run cat "$CALLS"
    assert_line 'umbriel msg window-move-down'
}

@test "no focused window is a no-op" {
    export FAKE_WINDOWS='[
        {"id":"idle","workspace":"w","column":1,"tabbed":false,"tab_index":-1,"active":false,"focused":false}
    ]'
    run "$helper" up
    assert_success
    run cat "$CALLS"
    refute_line --partial 'umbriel msg'
}
