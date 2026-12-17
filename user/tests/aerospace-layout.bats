#!/usr/bin/env bats
# aerospace-layout rebuilds the standing layout: Zellij | the default browser on primary and
# the default mail app over the default calendar | Slack on secondary, from the
# first window of each app.
load helpers

setup() {
    helper=$dotfiles_root/desktop-macos/.local/bin/aerospace-layout
    fake=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake"
    export CALLS=$BATS_TEST_TMPDIR/calls
    : >"$CALLS"
    # Each workspace file holds its tiled windows left to right. Primary starts
    # with a stray window ahead of its apps, reversed, so ordering must walk.
    export WS=$BATS_TEST_TMPDIR/ws
    mkdir -p "$WS"
    printf '99\n21\n11\n' >"$WS/primary"
    printf '51\n41\n31\n' >"$WS/secondary"
    : >"$WS/other"
    # FAKE_MISSING drops one app for good, FAKE_CLOSED until it is launched.
    # Firefox lists its floating Bitwarden pop-out first; move rejects it.
    cat >"$fake/aerospace" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >>"$CALLS"
# rendezvous <name> <other>: wait for the other job, so a serial run is caught.
rendezvous() {
    : >"$BATS_TEST_TMPDIR/at-$1"
    n=30
    while [ ! -e "$BATS_TEST_TMPDIR/at-$2" ] && [ "$n" -gt 0 ]; do sleep 0.1; n=$((n - 1)); done
    [ -e "$BATS_TEST_TMPDIR/at-$2" ] || printf 'serial %s\n' "$1" >>"$CALLS"
}
if [ "$1" = flatten-workspace-tree ]; then
    case $3 in primary) rendezvous primary secondary ;; secondary) rendezvous secondary primary ;; esac
fi
# The two arrangements run at once; the real server serialises, so does this.
until mkdir "$BATS_TEST_TMPDIR/lock" 2>/dev/null; do sleep 0.01; done
trap 'rmdir "$BATS_TEST_TMPDIR/lock"' EXIT
case $1 in
list-windows)
    while read -r id bundle layout; do
        [ "$bundle" = "${FAKE_MISSING:-}" ] && continue
        case " ${FAKE_CLOSED:-} " in
            *" $bundle "*) [ -e "$BATS_TEST_TMPDIR/launched-$bundle" ] || continue ;;
        esac
        workspace=other
        for f in "$WS"/*; do grep -qx "$id" "$f" && workspace=${f##*/}; done
        printf '%s %s %s %s\n' "$id" "$bundle" "$layout" "$workspace"
    done <<'EOF'
11 dev.zellij.Zellij h_tiles
12 dev.zellij.Zellij h_tiles
29 app.zen-browser.zen floating
21 app.zen-browser.zen h_tiles
31 com.google.Chrome h_tiles
41 com.apple.iCal v_tiles
51 com.tinyspeck.slackmacgap h_tiles
99 com.example.stray h_tiles
EOF
    ;;
move-node-to-workspace)
    for f in "$WS"/*; do
        grep -vx "$3" "$f" >"$f.tmp" || :
        mv "$f.tmp" "$f"
    done
    printf '%s\n' "$3" >>"$WS/$4"
    ;;
move)
    # Swap with the left neighbour; past the edge, --boundaries-action fail fails.
    for f in "$WS"/*; do
        grep -qx "$3" "$f" || continue
        awk -v id="$3" '{ a[NR] = $0; if ($0 == id) i = NR }
            END { if (i <= 1) exit 1; t = a[i - 1]; a[i - 1] = a[i]; a[i] = t
                  for (n = 1; n <= NR; n++) print a[n] }' "$f" >"$f.tmp" || { rm -f "$f.tmp"; exit 1; }
        mv "$f.tmp" "$f"
        exit 0
    done
    exit 1
    ;;
esac
exit 0
SH
    chmod +x "$fake/aerospace"
    export AEROSPACE_BIN=$fake/aerospace
    # Launching an app makes its window appear.
    cat >"$fake/open" <<'SH'
#!/bin/sh
printf 'open %s\n' "$*" >>"$CALLS"
: >"$BATS_TEST_TMPDIR/launched-$2"
# open returns once the launch is accepted; two opens must overlap.
case $2 in
    com.apple.iCal) other=app.zen-browser.zen ;;
    app.zen-browser.zen) other=com.apple.iCal ;;
    *) exit 0 ;;
esac
n=30
while [ ! -e "$BATS_TEST_TMPDIR/launched-$other" ] && [ "$n" -gt 0 ]; do sleep 0.1; n=$((n - 1)); done
[ -e "$BATS_TEST_TMPDIR/launched-$other" ] || printf 'serial open %s\n' "$2" >>"$CALLS"
SH
    export HOME=$BATS_TEST_TMPDIR/home
    mkdir -p "$HOME/.local/bin"
    cat >"$HOME/.local/bin/zellij-terminal" <<'SH'
#!/bin/sh
printf 'zellij-terminal %s\n' "$*" >>"$CALLS"
: >"$BATS_TEST_TMPDIR/launched-dev.zellij.Zellij"
SH
    chmod +x "$fake/open" "$HOME/.local/bin/zellij-terminal"
    export OPEN_BIN=$fake/open
    # The handlers differ from the apps the script used to name, so a
    # hardcoded bundle shows up as a missing window.
    cat >"$fake/default-app" <<'SH'
#!/bin/sh
printf 'default-app %s\n' "$*" >>"$CALLS"
[ -z "${FAKE_UNRESOLVED:-}" ] || { echo "default-app: no handler for $FAKE_UNRESOLVED" >&2; exit 1; }
for scheme; do
    case $scheme in
        https) echo app.zen-browser.zen ;;
        mailto) echo com.google.Chrome ;;
        webcal) echo com.apple.iCal ;;
    esac
done
SH
    chmod +x "$fake/default-app"
    export DEFAULT_APP_BIN=$fake/default-app
    export AEROSPACE_LAYOUT_WAIT=1
}

@test "an app with no window is launched before the layout" {
    export FAKE_CLOSED="app.zen-browser.zen com.apple.iCal dev.zellij.Zellij"
    run "$helper"
    assert_success
    # Zellij launches in the background, so only the set is fixed.
    run sh -c "grep -E '^(open|zellij-terminal) ' '$CALLS' | sort"
    assert_output 'open -b app.zen-browser.zen
open -b com.apple.iCal
zellij-terminal main'
    # The launched windows are placed like any other.
    run cat "$WS/primary"
    assert_output $'11\n21\n99'
    run grep -qx 'join-with --window-id 41 left' "$CALLS"
    assert_success
}

@test "closed apps launch at once and both workspaces are arranged at once" {
    export FAKE_CLOSED="app.zen-browser.zen com.apple.iCal"
    run "$helper"
    assert_success
    run grep '^serial' "$CALLS"
    assert_failure
}

@test "running apps are not relaunched" {
    run "$helper"
    assert_success
    run grep -E '^(open|zellij-terminal) ' "$CALLS"
    assert_failure
}

@test "primary holds Zellij left of the default browser, strays after, split evenly" {
    run "$helper"
    assert_success
    run cat "$WS/primary"
    assert_output $'11\n21\n99'
    run grep -E '^(flatten|layout|balance).*primary' "$CALLS"
    assert_output 'flatten-workspace-tree --workspace primary
layout --workspace primary --root h_tiles
balance-sizes --workspace primary'
}

@test "the apps come from one lookup of the web, mail and calendar handlers" {
    run "$helper"
    assert_success
    run grep '^default-app' "$CALLS"
    assert_output 'default-app https mailto webcal'
}

@test "a handler that cannot be resolved stops the layout before it moves anything" {
    export FAKE_UNRESOLVED=mailto
    run "$helper"
    assert_failure
    assert_output --partial 'default-app: no handler for mailto'
    run grep -E '^(list-windows|move|open)' "$CALLS"
    assert_failure
}

@test "secondary stacks the mail app over Calendar left of Slack" {
    run "$helper"
    assert_success
    run cat "$WS/secondary"
    assert_output $'31\n41\n51'
    run grep -E '^(join-with|balance).*(41|secondary)' "$CALLS"
    assert_output 'join-with --window-id 41 left
balance-sizes --workspace secondary'
}

@test "windows from elsewhere are pulled onto their workspace" {
    printf '99\n' >"$WS/primary"
    printf '11\n51\n41\n31\n' >"$WS/secondary"
    printf '21\n' >"$WS/other"
    run "$helper"
    assert_success
    run cat "$WS/primary"
    assert_output $'11\n21\n99'
    run cat "$WS/secondary"
    assert_output $'31\n41\n51'
}

@test "a settled layout costs one listing and no workspace moves" {
    printf '11\n21\n99\n' >"$WS/primary"
    printf '31\n41\n51\n' >"$WS/secondary"
    run "$helper"
    assert_success
    run grep -c '^list-windows' "$CALLS"
    assert_output 1
    run grep -c '^move-node-to-workspace' "$CALLS"
    assert_output 0
    # Each walk passes the windows walked before it and stops at its first
    # failed move, never paying for the stray: 2x2 on primary, 3x3 on secondary.
    run grep -c '^move ' "$CALLS"
    assert_output 13
}

@test "only the first tiled window of an app is placed" {
    run "$helper"
    assert_success
    run grep -q -- '--window-id 12 ' "$CALLS"
    assert_failure
    run grep -q -- '--window-id 29 ' "$CALLS"
    assert_failure
}

@test "a missing app is reported and the rest still lands" {
    export FAKE_MISSING=com.apple.iCal
    run "$helper"
    assert_success
    assert_output --partial 'aerospace-layout: no com.apple.iCal window'
    run grep -c -- '--window-id 41 ' "$CALLS"
    assert_output 0
    run grep -qx 'balance-sizes --workspace secondary' "$CALLS"
    assert_success
}

@test "Calendar is not joined when there is no mail app to stack under" {
    export FAKE_MISSING=com.google.Chrome
    run "$helper"
    assert_success
    run grep -q '^join-with' "$CALLS"
    assert_failure
}
