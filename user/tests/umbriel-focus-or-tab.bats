#!/usr/bin/env bats
# umbriel-focus-or-tab walks the focused tab group before leaving it for the
# neighbouring column or output. It reads the same `windows` listing the native
# tab actions see, then sends one action. Umbriel closes a one-shot connection
# after its reply, so the mock below does too; a helper that reuses the query
# socket fails these tests.
load helpers

setup_file() {
    source=$dotfiles_root/scripts/umbriel-focus-or-tab.cpp
    include=${NLOHMANN_JSON_INCLUDE:-}
    if [ -z "$include" ] && [ -f /usr/include/nlohmann/json.hpp ]; then
        include=/usr/include
    fi
    if [ -z "$include" ] && [ -f /usr/local/include/nlohmann/json.hpp ]; then
        include=/usr/local/include
    fi
    if [ -z "$include" ]; then
        printf '%s\n' "nlohmann/json is not installed" >"$BATS_FILE_TMPDIR/unavailable"
        return 0
    fi

    helper=$BATS_FILE_TMPDIR/umbriel-focus-or-tab
    if command -v c++ >/dev/null 2>&1; then
        c++ -O2 -std=c++23 -Wall -Wextra -Wshadow -Wpedantic -Werror \
            -I"$include" "$source" -o "$helper" || return 1
    elif command -v zig >/dev/null 2>&1; then
        zig c++ -O2 -std=c++23 -Wall -Wextra -Wshadow -Wpedantic -Werror \
            -I"$include" "$source" -o "$helper" || return 1
    else
        printf '%s\n' "no C++ compiler is installed" >"$BATS_FILE_TMPDIR/unavailable"
        return 0
    fi
    export HELPER=$helper

    cat >"$BATS_FILE_TMPDIR/mock.py" <<'PY'
import json
import os
import socket
import sys

path, windows_path, actions_path = sys.argv[1:4]
payload = json.load(open(windows_path))
windows = payload["ok"] if isinstance(payload, dict) else payload

try:
    os.unlink(path)
except FileNotFoundError:
    pass
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(path)
server.listen()
with open(actions_path, "w") as actions:
    while True:
        connection, _ = server.accept()
        buffer = b""
        while b"\n" not in buffer:
            data = connection.recv(4096)
            if not data:
                break
            buffer += data
        if b"\n" in buffer:
            line, _ = buffer.split(b"\n", 1)
            request = json.loads(line)
            if request["cmd"] == "windows":
                reply = {"ok": windows}
            elif request["cmd"] == "action":
                actions.write(request["action"] + "\n")
                actions.flush()
                reply = {"ok": None}
            else:
                reply = {"err": "unknown command"}
            connection.sendall((json.dumps(reply) + "\n").encode())
        connection.close()
PY
    export MOCK=$BATS_FILE_TMPDIR/mock.py
}

setup() {
    if [ -f "$BATS_FILE_TMPDIR/unavailable" ]; then
        skip "$(cat "$BATS_FILE_TMPDIR/unavailable")"
    fi
    export UMBRIEL_SOCKET=$BATS_TEST_TMPDIR/umbriel.sock
    export ACTIONS=$BATS_TEST_TMPDIR/actions
    export WINDOWS=$BATS_TEST_TMPDIR/windows.json
    SERVER_PID=
}

teardown() {
    stop_server
}

start_server() {
    printf '%s\n' "$1" >"$WINDOWS"
    python3 "$MOCK" "$UMBRIEL_SOCKET" "$WINDOWS" "$ACTIONS" \
        >"$BATS_TEST_TMPDIR/server.log" 2>&1 &
    SERVER_PID=$!
    for _ in $(seq 100); do
        [ -S "$UMBRIEL_SOCKET" ] && return 0
        sleep 0.01
    done
    cat "$BATS_TEST_TMPDIR/server.log" >&2
    return 1
}

stop_server() {
    [ -n "${SERVER_PID:-}" ] || return 0
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
    SERVER_PID=
}

@test "right and left move through a tab group" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":true},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":false}
    ]}'
    run "$HELPER" right
    assert_success
    run "$HELPER" left
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_line --index 0 "column-focus-tab-next"
    assert_line --index 1 "column-focus-tab-previous"
}

@test "the last tab falls through to the column or output right" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":false},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":true},
        {"workspace":"w","column":2,"tabbed":false,"tab_index":-1,"active":false}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-right"
}

@test "the first tab falls through to the column or output left" {
    start_server '{"ok":[
        {"workspace":"w","column":0,"tabbed":false,"tab_index":-1,"active":false},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":true},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":false}
    ]}'
    run "$HELPER" left
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-left"
}

@test "a plain window uses the column or output action" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":false,"tab_index":-1,"active":true}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-right"
}

@test "a floating window uses the column or output action" {
    start_server '{"ok":[
        {"workspace":"w","column":-1,"tabbed":false,"tab_index":-1,"active":true}
    ]}'
    run "$HELPER" left
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-left"
}

@test "a one-tab group uses the column or output action" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":true}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-right"
}

@test "the workspace focus is used when no window holds the seat" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false,"focused":false},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":false,"focused":true},
        {"workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":false,"focused":false}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "column-focus-tab-next"
}

@test "a tab in another workspace does not join the group" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":true},
        {"workspace":"other","column":1,"tabbed":true,"tab_index":1,"active":false},
        {"workspace":"w","column":2,"tabbed":true,"tab_index":0,"active":false}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "window-focus-or-output-right"
}

@test "nested values and escaped titles do not confuse the reader" {
    start_server '{"ok":[
        {"title":"say \"workspace\": \"other\"","workspace":"w","column":1,
         "tabbed":true,"tab_index":0,"active":false,
         "border_effect":{"name":"border","pool":"effects"},
         "window_effect":{"name":"window","overlay":"x"}},
        {"title":"middle","workspace":"w","column":1,"tabbed":true,"tab_index":1,"active":true,
         "border_effect":{"name":"border","pool":"effects"}},
        {"title":"last","workspace":"w","column":1,"tabbed":true,"tab_index":2,"active":false}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output "column-focus-tab-next"
}

@test "no focused window is a no-op" {
    start_server '{"ok":[
        {"workspace":"w","column":1,"tabbed":true,"tab_index":0,"active":false,"focused":false}
    ]}'
    run "$HELPER" right
    assert_success
    stop_server
    run cat "$ACTIONS"
    assert_output ""
}

@test "a direction other than left or right is a usage error" {
    run "$HELPER" up
    assert_failure 2
}

@test "a missing socket fails without an action" {
    export UMBRIEL_SOCKET=$BATS_TEST_TMPDIR/does-not-exist.sock
    run "$HELPER" right
    assert_failure 1
}
