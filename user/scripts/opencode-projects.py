#!/usr/bin/env python3
"""Name a server's home project and optionally delete every other project.

The project display name and the project list are server state, not config:
OpenCode stores both in the server's SQLite database. The HTTP API can rename a
project but has no archive or delete route, so this helper is the supported way
to make a server carry exactly one project: it sets the home project's name and
deletes every other project row. Foreign keys are enabled so the project's
directories, worktrees, permissions and sessions go with it.

Run it while the server is idle, or before the desktop app starts. A running
server reads the project list from the database, but it does not emit a
project.updated event for a direct database write.

usage:
  scripts/opencode-projects.py --db PATH --home DIR --name NAME
  scripts/opencode-projects.py --db PATH --home DIR --name NAME --delete-extras
  scripts/opencode-projects.py --db PATH --home DIR --name NAME --delete-extras --dry-run
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time


def fail(message: str) -> int:
    print(f"opencode-projects: {message}", file=sys.stderr)
    return 1


def delete_ids(con: sqlite3.Connection, table: str, column: str, ids: list[str]) -> int:
    """Delete rows in an optional table that has no foreign key to project or session."""
    if not ids:
        return 0
    columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        return 0
    placeholders = ",".join("?" for _ in ids)
    return con.execute(f"DELETE FROM {table} WHERE {column} IN ({placeholders})", ids).rowcount


def open_database(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=rw", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 5000")
    con.execute("PRAGMA foreign_keys = ON")
    if con.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        con.close()
        raise sqlite3.OperationalError("foreign keys could not be enabled")
    tables = {
        row[0]
        for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    missing = {"project", "session_v2"} - tables
    if missing:
        con.close()
        raise sqlite3.OperationalError(f"not an OpenCode server database (missing {', '.join(sorted(missing))})")
    return con


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Name a server's home project and optionally delete every other project."
    )
    parser.add_argument("--db", required=True, help="path to the server's opencode.db")
    parser.add_argument("--home", required=True, help="canonical directory of the project to keep")
    parser.add_argument("--name", required=True, help="display name for the home project")
    parser.add_argument(
        "--delete-extras",
        action="store_true",
        help="delete every project except the home project, including its sessions",
    )
    parser.add_argument("--dry-run", action="store_true", help="report what would change without writing")
    args = parser.parse_args(argv)

    try:
        con = open_database(args.db)
    except (OSError, sqlite3.Error) as error:
        return fail(f"{args.db}: {error}")

    try:
        home = con.execute(
            "SELECT id, worktree, name FROM project WHERE worktree = ?", (args.home,)
        ).fetchall()
        if not home:
            return fail(f"{args.db} has no project for {args.home}; open a session there first")
        if len(home) > 1:
            return fail(f"{args.db} has {len(home)} projects for {args.home}; refusing to guess")

        home_id = home[0]["id"]
        extras = con.execute(
            "SELECT id, worktree, name FROM project WHERE id != ? ORDER BY worktree",
            (home_id,),
        ).fetchall()
        extra_ids = [row["id"] for row in extras]
        placeholders = ",".join("?" for _ in extra_ids)
        extra_sessions = (
            [
                row[0]
                for row in con.execute(
                    f"SELECT id FROM session_v2 WHERE project_id IN ({placeholders})",
                    extra_ids,
                )
            ]
            if extra_ids
            else []
        )
        sessions = len(extra_sessions)

        report = {
            "database": args.db,
            "home": {
                "id": home_id,
                "worktree": args.home,
                "name": args.name,
            },
            "extras": [
                {"id": row["id"], "worktree": row["worktree"], "name": row["name"]} for row in extras
            ],
            "sessions_removed": sessions,
        }
        if args.dry_run:
            print(json.dumps(report, separators=(",", ":")))
            return 0

        now = int(time.time() * 1000)
        with con:
            con.execute("UPDATE project SET name = ?, time_updated = ? WHERE id = ?", (args.name, now, home_id))
            if args.delete_extras and extra_ids:
                # These tables carry project_id or session_id but no foreign key,
                # so the project/session cascade would leave them pointing at rows
                # that no longer exist. Delete them before their parents.
                delete_ids(con, "automation", "project_id", extra_ids)
                delete_ids(con, "automation", "session_id", extra_sessions)
                delete_ids(con, "artifact", "project_id", extra_ids)
                delete_ids(con, "artifact", "session_id", extra_sessions)
                delete_ids(con, "job", "session_id", extra_sessions)
                delete_ids(con, "job", "child_session_id", extra_sessions)
                delete_ids(con, "blob_v2", "session_id", extra_sessions)
                # Delete the sessions explicitly so the report names what the
                # cascade removes even if a future schema drops ON DELETE CASCADE.
                con.execute(f"DELETE FROM session_v2 WHERE project_id IN ({placeholders})", extra_ids)
                con.execute(f"DELETE FROM project WHERE id IN ({placeholders})", extra_ids)

        print(json.dumps(report, separators=(",", ":")))
    except (OSError, sqlite3.Error) as error:
        return fail(f"{args.db}: {error}")
    finally:
        con.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
