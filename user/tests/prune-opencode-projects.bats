#!/usr/bin/env bats
# The server project cleanup: name the home project, delete every other project
# with its sessions, and refuse to touch a database whose home project is not
# there. The helper is the only part of the dotfiles that writes an OpenCode
# server database.
load helpers

setup() {
    helper=$dotfiles_root/scripts/opencode-projects.py
    # The wrapper runs python3 under the fixture HOME. The mise shim would read
    # that HOME's untrusted config and fail, so use the interpreter this test
    # resolved.
    real_python=$(python3 -c 'import sys; print(sys.executable)' 2>/dev/null || true)
    db=$BATS_TEST_TMPDIR/opencode.db
    python3 - "$db" <<'PY'
import sqlite3, sys

con = sqlite3.connect(sys.argv[1])
con.executescript(
    """
    CREATE TABLE project (
        id text PRIMARY KEY,
        worktree text NOT NULL,
        name text,
        time_created integer NOT NULL,
        time_updated integer NOT NULL
    );
    CREATE TABLE session_v2 (
        id text PRIMARY KEY,
        project_id text NOT NULL REFERENCES project(id) ON DELETE CASCADE
    );
    CREATE TABLE automation (
        id text PRIMARY KEY,
        project_id text NOT NULL,
        session_id text
    );
    CREATE TABLE artifact (
        id text PRIMARY KEY,
        project_id text NOT NULL,
        session_id text
    );
    CREATE TABLE job (
        id text PRIMARY KEY,
        session_id text,
        child_session_id text
    );
    INSERT INTO project(id, worktree, name, time_created, time_updated) VALUES
        ('home', '/home/owner', NULL, 1, 1),
        ('config', '/home/owner/.config/opencode', NULL, 1, 1);
    INSERT INTO session_v2(id, project_id) VALUES
        ('session-home', 'home'),
        ('session-config', 'config');
    INSERT INTO automation(id, project_id, session_id) VALUES
        ('home-automation', 'home', 'session-home'),
        ('extra-automation', 'config', 'session-config'),
        ('project-automation', 'config', 'session-home'),
        ('session-automation', 'home', 'session-config');
    INSERT INTO artifact(id, project_id, session_id) VALUES
        ('home-artifact', 'home', 'session-home'),
        ('extra-artifact', 'config', 'session-config'),
        ('project-artifact', 'config', 'session-home'),
        ('session-artifact', 'home', 'session-config');
    INSERT INTO job(id, session_id, child_session_id) VALUES
        ('home-job', 'session-home', NULL),
        ('extra-job', 'session-config', NULL),
        ('child-job', 'session-home', 'session-config');
    """
)
con.commit()
con.close()
PY
}

read_rows() {
    python3 - "$db" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
print(json.dumps({
    "projects": [list(row) for row in con.execute("SELECT id, worktree, name FROM project ORDER BY id")],
    "sessions": [list(row) for row in con.execute("SELECT id, project_id FROM session_v2 ORDER BY id")],
}, separators=(",", ":")))
PY
}

@test "names the home project and deletes every other project and its sessions" {
    run python3 "$helper" --db "$db" --home /home/owner --name laptop --delete-extras
    assert_success

    run read_rows
    assert_success
    assert_output '{"projects":[["home","/home/owner","laptop"]],"sessions":[["session-home","home"]]}'
}

@test "project- and session-scoped rows without foreign keys are deleted" {
    run python3 "$helper" --db "$db" --home /home/owner --name laptop --delete-extras
    assert_success

    run python3 - "$db" <<'PY'
import json, sqlite3, sys

con = sqlite3.connect(sys.argv[1])
print(json.dumps({
    "automation": [list(row) for row in con.execute("SELECT id, project_id, session_id FROM automation ORDER BY id")],
    "artifact": [list(row) for row in con.execute("SELECT id, project_id, session_id FROM artifact ORDER BY id")],
    "job": [list(row) for row in con.execute("SELECT id, session_id, child_session_id FROM job ORDER BY id")],
}, separators=(",", ":")))
PY
    assert_success
    assert_output '{"automation":[["home-automation","home","session-home"]],"artifact":[["home-artifact","home","session-home"]],"job":[["home-job","session-home",null]]}'
}

@test "a second run keeps one project" {
    python3 "$helper" --db "$db" --home /home/owner --name laptop --delete-extras >/dev/null
    run python3 "$helper" --db "$db" --home /home/owner --name laptop --delete-extras
    assert_success

    run read_rows
    assert_success
    assert_output '{"projects":[["home","/home/owner","laptop"]],"sessions":[["session-home","home"]]}'
}

@test "a missing home project refuses to delete the other projects" {
    run python3 "$helper" --db "$db" --home /home/other --name laptop --delete-extras
    assert_failure
    assert_output --partial 'has no project for /home/other'

    run read_rows
    assert_success
    assert_output '{"projects":[["config","/home/owner/.config/opencode",null],["home","/home/owner",null]],"sessions":[["session-config","config"],["session-home","home"]]}'
}

@test "dry-run reports the names and deletes nothing" {
    run python3 "$helper" --db "$db" --home /home/owner --name laptop --delete-extras --dry-run
    assert_success
    assert_output --partial '"name":"laptop"'
    assert_output --partial '"sessions_removed":1'

    run read_rows
    assert_success
    assert_output '{"projects":[["config","/home/owner/.config/opencode",null],["home","/home/owner",null]],"sessions":[["session-config","config"],["session-home","home"]]}'
}

@test "a database without OpenCode tables is refused" {
    wrong=$BATS_TEST_TMPDIR/wrong.db
    printf 'not a database' >"$wrong"
    run python3 "$helper" --db "$wrong" --home /home/owner --name laptop
    assert_failure
    assert_output --partial 'not a database'
}

# The host wrapper: the database path is $HOME/.local/share/opencode, and the
# hostname alone decides which server's project this machine owns.
host_db() {
    home=$BATS_TEST_TMPDIR/home
    mkdir -p "$home/.local/share/opencode"
    db=$home/.local/share/opencode/opencode.db
    python3 - "$db" "$(realpath "$home")" <<'PY'
import sqlite3, sys

con = sqlite3.connect(sys.argv[1])
con.executescript(
    """
    CREATE TABLE project (
        id text PRIMARY KEY,
        worktree text NOT NULL,
        name text,
        time_created integer NOT NULL,
        time_updated integer NOT NULL
    );
    CREATE TABLE session_v2 (
        id text PRIMARY KEY,
        project_id text NOT NULL REFERENCES project(id) ON DELETE CASCADE
    );
    """
)
con.execute("INSERT INTO project VALUES ('home', ?, NULL, 1, 1)", (sys.argv[2],))
con.execute("INSERT INTO project VALUES ('config', ?, NULL, 1, 1)", (sys.argv[2] + "/.config/opencode",))
con.commit()
con.close()
PY
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$bin"
    [ -n "$real_python" ] && ln -sf "$real_python" "$bin/python3"
    cat >"$bin/uname" <<EOF
#!/bin/sh
case \$1 in
    -n) printf '%s\n' '$host' ;;
    *) /usr/bin/uname "\$@" ;;
esac
EOF
    chmod +x "$bin/uname"
    export PATH=$bin:$PATH HOME=$home
}

@test "the host wrapper names and prunes the laptop server" {
    host=smorespro
    host_db
    run sh "$dotfiles_root/scripts/prune-opencode-projects.sh"
    assert_success

    run read_rows
    assert_success
    assert_output --partial ',"laptop"]'
    assert_output --partial '"sessions":[]'
}

@test "the host wrapper names the smortress agent and prints the assistant's core command" {
    host=smortress
    host_db
    export OPENCODE_ASSISTANT_DB=$BATS_TEST_TMPDIR/assistant.db
    run sh "$dotfiles_root/scripts/prune-opencode-projects.sh"
    assert_success
    assert_output --partial 'run this once as core'
    assert_output --partial 'sudo install'
    assert_output --partial 'sudo -u core'

    run read_rows
    assert_success
    assert_output --partial ',"agent"]'
}
