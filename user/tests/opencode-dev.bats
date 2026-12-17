#!/usr/bin/env bats
# OpenCode Dev is a client over three OpenCode services: this machine's agent server,
# smortress, and the assistant. The launcher disables the app-spawned server,
# seeds every listed server from its password file, and defaults Home to
# smortress. The app owns its database, so a running app is left alone.
load helpers

setup() {
    wrapper=$dotfiles_root/desktop-linux/.local/bin/opencode-dev
    home=$BATS_TEST_TMPDIR/home
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$home/.config/opencode" "$bin"
    # The wrapper folds the local and coding entries together on smortress;
    # the laptop is the host under test.
    cat >"$bin/uname" <<'EOF'
#!/bin/sh
case ${1:-} in
    -n) printf 'smorespro\n' ;;
    *) /usr/bin/uname "$@" ;;
esac
EOF
    chmod +x "$bin/uname"
    export PATH=$bin:$PATH HOME=$home XDG_CONFIG_HOME=$home/.config XDG_DATA_HOME=$home/.local/share
    unset OPENCODE_REMOTE_URL OPENCODE_ASSISTANT_REMOTE_URL OPENCODE_SERVER_URL \
        OPENCODE_SERVER_PASSWORD OPENCODE_DEV_DATA_DIR
    app=$BATS_TEST_TMPDIR/OpenCode-Dev.AppImage
    cat >"$app" <<'EOF'
#!/bin/sh
printf 'no_local=%s\nurl=%s\npassword=%s\n' \
    "${OPENCODE_NO_LOCAL_SERVER-}" "${OPENCODE_SERVER_URL-}" "${OPENCODE_SERVER_PASSWORD-}"
EOF
    chmod 755 "$app"
    password=$home/.config/opencode/remote-password
    assistant_password=$home/.config/opencode/assistant-password
    printf 'coding-pw\n' >"$password"
    chmod 600 "$password"
    printf 'assistant-pw\n' >"$assistant_password"
    chmod 600 "$assistant_password"
    data=$home/.local/share/rune-opencode
    db=$data/opencode.sqlite
    local_url=http://127.0.0.1:49374
    agent_url=https://agent.stonecat-jazz.ts.net
    assistant_url=https://assistant.stonecat-jazz.ts.net
}

# An OpenCode Dev store after its first open: the state table the app writes.
make_store() {
    mkdir -p "$data"
    python3 - "$db" <<'PY'
import sqlite3, sys

con = sqlite3.connect(sys.argv[1])
con.execute(
    "CREATE TABLE state (name TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
    "updated_at INTEGER NOT NULL, PRIMARY KEY (name, key)) WITHOUT ROWID"
)
con.commit()
PY
}

# put_state <key> <json>: one row as a seeded app would leave it.
put_state() {
    python3 - "$db" "$1" "$2" <<'PY'
import sqlite3, sys

con = sqlite3.connect(sys.argv[1])
con.execute(
    "INSERT INTO state(name, key, value, updated_at) VALUES('opencode.global.dat', ?, ?, 0) "
    "ON CONFLICT(name, key) DO UPDATE SET value = excluded.value",
    (sys.argv[2], sys.argv[3]),
)
con.commit()
PY
}

@test "a fresh store seeds laptop, server, and the assistant, defaulting to laptop" {
    run env OPENCODE_DEV_APPIMAGE="$app" OPENCODE_SERVER_URL=https://parent.test \
        OPENCODE_SERVER_PASSWORD=parent-pw sh "$wrapper"
    assert_success
    assert_line 'no_local=1'
    assert_line 'url='
    assert_line 'password='
    run test -f "$data/opencode.global.dat"
    assert_success
    run python3 - "$data/opencode.global.dat" "$local_url" "$agent_url" "$assistant_url" <<'PY'
import json, sys

doc = json.load(open(sys.argv[1]))
entries = {entry["http"]["url"]: entry for entry in doc["server"]["list"]}
assert list(entries) == sys.argv[2:5], entries
assert entries[sys.argv[2]]["displayName"] == "laptop", entries
assert entries[sys.argv[2]]["http"]["password"] == "coding-pw", entries
assert entries[sys.argv[3]]["displayName"] == "server", entries
assert entries[sys.argv[3]]["http"]["password"] == "coding-pw", entries
assert entries[sys.argv[4]]["displayName"] == "assistant", entries
assert entries[sys.argv[4]]["http"]["password"] == "assistant-pw", entries
assert doc["layout"]["home"]["selection"]["server"] == sys.argv[2], doc
PY
    assert_success
    run python3 -c 'import os,sys; [print(oct(os.stat(p).st_mode & 0o777)[2:]) for p in sys.argv[1:]]' \
        "$data" "$data/opencode.global.dat"
    assert_output "700
600"
}

@test "an existing store gains all three servers and defaults Home to this machine" {
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$local_url" "$agent_url" "$assistant_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])

def get(key):
    row = con.execute(
        "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = ?", (key,)
    ).fetchone()
    return json.loads(row[0]) if row else {}

server = get("server")
layout = get("layout")
entries = {entry["http"]["url"]: entry for entry in server["list"]}
assert list(entries) == sys.argv[2:5], entries
assert entries[sys.argv[2]]["http"]["password"] == "coding-pw", entries
assert entries[sys.argv[3]]["http"]["password"] == "coding-pw", entries
assert entries[sys.argv[4]]["http"]["password"] == "assistant-pw", entries
assert layout["home"]["selection"]["server"] == sys.argv[2], layout
PY
    assert_success
}

@test "a user's local or assistant Home selection is kept" {
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    put_state layout "{\"home\":{\"selection\":{\"server\":\"$assistant_url\"}}}"
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$assistant_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
row = con.execute(
    "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = 'layout'"
).fetchone()
assert json.loads(row[0])["home"]["selection"]["server"] == sys.argv[2]
PY
    assert_success

    put_state layout '{"home":{"selection":{"server":"sidecar"}}}'
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$local_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
row = con.execute(
    "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = 'layout'"
).fetchone()
assert json.loads(row[0])["home"]["selection"]["server"] == sys.argv[2]
PY
    assert_success
}

@test "a password rotation follows the password file on the next closed-app launch" {
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    printf 'rotated\n' >"$password"
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$agent_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
row = con.execute(
    "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = 'server'"
).fetchone()
entries = {entry["http"]["url"]: entry for entry in json.loads(row[0])["list"]}
assert entries[sys.argv[2]]["http"]["password"] == "rotated", entries
PY
    assert_success
}

@test "a missing assistant password seeds the two coding servers only" {
    rm -f "$assistant_password"
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$local_url" "$agent_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
row = con.execute(
    "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = 'server'"
).fetchone()
entries = {entry["http"]["url"]: entry for entry in json.loads(row[0])["list"]}
assert list(entries) == sys.argv[2:4], entries
PY
    assert_success
}

@test "smortress folds the coding server into its local agent service" {
    cat >"$bin/uname" <<'EOF'
#!/bin/sh
case ${1:-} in
    -n) printf 'smortress\n' ;;
    *) /usr/bin/uname "$@" ;;
esac
EOF
    chmod +x "$bin/uname"
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])

def get(key):
    row = con.execute(
        "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = ?", (key,)
    ).fetchone()
    return json.loads(row[0]) if row else {}

server = get("server")
layout = get("layout")
entries = [(entry["http"]["url"], entry["displayName"]) for entry in server["list"]]
assert entries == [
    ("http://127.0.0.1:49374", "server"),
    ("http://127.0.0.1:49376", "assistant"),
], entries
assert layout["home"]["selection"]["server"] == "http://127.0.0.1:49374", layout
PY
    assert_success
}

@test "an existing stable-channel store is the one seeded" {
    data=$home/.local/share/rune-opencode.stable
    db=$data/opencode.sqlite
    make_store
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_success
    run python3 - "$db" "$local_url" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
def get(key):
    row = con.execute(
        "SELECT value FROM state WHERE name = 'opencode.global.dat' AND key = ?", (key,)
    ).fetchone()
    return json.loads(row[0]) if row else {}

entries = {entry["http"]["url"]: entry for entry in get("server")["list"]}
assert "https://agent.stonecat-jazz.ts.net" in entries, entries
assert get("layout")["home"]["selection"]["server"] == sys.argv[2], get("layout")
PY
    assert_success
    run test ! -e "$home/.local/share/rune-opencode/opencode.sqlite"
    assert_success
}

@test "the wrapper refuses without an AppImage or the coding password" {
    run env OPENCODE_DEV_APPIMAGE="$BATS_TEST_TMPDIR/missing" sh "$wrapper"
    assert_failure
    assert_output --partial 'no AppImage'
    run test ! -e "$data"
    assert_success

    rm -f "$password"
    run env OPENCODE_DEV_APPIMAGE="$app" sh "$wrapper"
    assert_failure
    assert_output --partial 'no coding-server password'
    run test ! -e "$data"
    assert_success
}

@test "the OpenCode Dev entry is the only OpenCode app and handles opencode links" {
    entry=$dotfiles_root/desktop-linux/.local/share/applications/ai.opencode.desktop.dev.desktop
    for line in 'Name=OpenCode Dev' 'Exec=opencode-dev %U' 'TryExec=opencode-dev' \
        'Icon=opencode-dev' 'MimeType=x-scheme-handler/opencode;' \
        'StartupWMClass=ai.opencode.desktop.dev'; do
        run grep -qxF "$line" "$entry" || break
    done
    assert_success
    run test ! -e "$dotfiles_root/desktop-linux/.local/share/applications/ai.opencode.desktop"
    assert_success
    run test ! -e "$dotfiles_root/desktop-linux/.local/share/applications/dev.opencode.rune.desktop"
    assert_success
    run grep -qx 'x-scheme-handler/opencode=ai.opencode.desktop.dev.desktop' \
        "$dotfiles_root/desktop-linux/.config/mimeapps.list"
    assert_success
}

@test "the launcher and seed helper create owner-only state" {
    run grep -qxF 'umask 077' "$wrapper"
    assert_success
    helper=$dotfiles_root/desktop-linux/.local/bin/opencode-dev-seed
    run grep -qF 'os.chmod(tmp, 0o600)' "$helper"
    assert_success
    run grep -qF 'secure(db.parent, 0o700)' "$helper"
    assert_success
}
