"""Name each OpenCode server's home project and optionally delete every other.

``--db PATH --home DIR --name NAME`` operates on one server's SQLite database;
with no database arguments the host wrapper prunes the local and remote
servers this machine owns.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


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
    tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    missing = {"project", "session_v2"} - tables
    if missing:
        con.close()
        raise sqlite3.OperationalError(
            f"not an OpenCode server database (missing {', '.join(sorted(missing))})"
        )
    return con


def helper_main(argv: list[str]) -> int:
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
    parser.add_argument(
        "--dry-run", action="store_true", help="report what would change without writing"
    )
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
            "home": {"id": home_id, "worktree": args.home, "name": args.name},
            "extras": [
                {"id": row["id"], "worktree": row["worktree"], "name": row["name"]}
                for row in extras
            ],
            "sessions_removed": sessions,
        }
        if args.dry_run:
            print(json.dumps(report, separators=(",", ":")))
            return 0

        now = int(time.time() * 1000)
        with con:
            con.execute(
                "UPDATE project SET name = ?, time_updated = ? WHERE id = ?",
                (args.name, now, home_id),
            )
            if args.delete_extras and extra_ids:
                delete_ids(con, "automation", "project_id", extra_ids)
                delete_ids(con, "automation", "session_id", extra_sessions)
                delete_ids(con, "artifact", "project_id", extra_ids)
                delete_ids(con, "artifact", "session_id", extra_sessions)
                delete_ids(con, "job", "session_id", extra_sessions)
                delete_ids(con, "job", "child_session_id", extra_sessions)
                delete_ids(con, "blob_v2", "session_id", extra_sessions)
                con.execute(
                    f"DELETE FROM session_v2 WHERE project_id IN ({placeholders})", extra_ids
                )
                con.execute(f"DELETE FROM project WHERE id IN ({placeholders})", extra_ids)

        print(json.dumps(report, separators=(",", ":")))
    except (OSError, sqlite3.Error) as error:
        return fail(f"{args.db}: {error}")
    finally:
        con.close()

    return 0


def _run_capture(
    args: list[str], *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(args, capture_output=True, text=True, env=merged, check=False)


def _hostname() -> str:
    return _run_capture(["uname", "-n"]).stdout.strip()


def _project_id(directory: str) -> str:
    return hashlib.sha1(f"directory:{directory}".encode()).hexdigest()


def _home_path() -> Path:
    return Path(os.environ.get("HOME", str(Path.home())))


def _opencode_bin() -> Path:
    home = _home_path()
    for candidate in (
        home / ".local" / "share" / "mise" / "shims" / "opencode",
        home / ".opencode" / "bin" / "opencode",
    ):
        if os.access(candidate, os.X_OK):
            return candidate
    return home / ".local" / "share" / "mise" / "shims" / "opencode"


def _name_api(url: str, password_file: Path, directory: str, name: str) -> int:
    opencode = _opencode_bin()
    if not (os.access(password_file, os.R_OK) and os.access(opencode, os.X_OK)):
        return 0
    password = password_file.read_text(encoding="utf-8").rstrip("\r\n")
    project_id = _project_id(directory)
    result = _run_capture(
        [
            str(opencode),
            "--server",
            url,
            "api",
            "project.update",
            "--param",
            f"projectID={project_id}",
            "--data",
            json.dumps({"name": name}, separators=(",", ":")),
        ],
        env={"OPENCODE_PASSWORD": password},
    )
    if result.returncode != 0:
        print(
            f"opencode-projects: could not name {name} on {url} (server down or project missing)",
            file=sys.stderr,
        )
        return 1
    print(f"opencode-projects: {url} project named {name}")
    return 0


def _assistant_project_count() -> str | None:
    password_file = _home_path() / ".config" / "opencode" / "assistant-password"
    opencode = _opencode_bin()
    if not (os.access(password_file, os.R_OK) and os.access(opencode, os.X_OK)):
        return None
    password = password_file.read_text(encoding="utf-8").rstrip("\r\n")
    result = _run_capture(
        [
            str(opencode),
            "--server",
            "http://127.0.0.1:49376",
            "api",
            "get",
            "/api/project",
        ],
        env={"OPENCODE_PASSWORD": password},
    )
    if result.returncode != 0:
        return None
    try:
        payload = json.loads(result.stdout)
        return str(len(payload))
    except (ValueError, TypeError):
        return None


def _prune_db(database: Path, directory: str, name: str) -> int:
    if not database.is_file():
        print(
            f"opencode-projects: no database at {database}; skipped {name}",
            file=sys.stderr,
        )
        return 0
    result = _run_capture(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--db",
            str(database),
            "--home",
            directory,
            "--name",
            name,
            "--delete-extras",
        ]
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    return 0 if result.returncode == 0 else 1


def _prune_main() -> int:
    home = _home_path()
    host = _hostname()
    assistant_password = home / ".config" / "opencode" / "assistant-password"
    remote_password = home / ".config" / "opencode" / "remote-password"
    assistant_db = Path(
        os.environ.get(
            "OPENCODE_ASSISTANT_DB",
            "/var/lib/state/agent/local/.local/share/opencode/opencode.db",
        )
    )
    resolved_home = str(home.resolve())
    status = 0
    if host == "smortress":
        status = max(
            status,
            _prune_db(
                home / ".local" / "share" / "opencode" / "opencode.db", resolved_home, "agent"
            ),
        )
        status = max(
            status,
            _name_api("http://127.0.0.1:49376", assistant_password, "/opt/data", "assistant"),
        )
        if (
            assistant_db.is_file()
            and os.access(assistant_db, os.R_OK)
            and os.access(assistant_db, os.W_OK)
        ):
            status = max(status, _prune_db(assistant_db, "/opt/data", "assistant"))
        else:
            count = _assistant_project_count()
            if count != "1":
                helper = str(Path(__file__).resolve())
                print(
                    "opencode-projects: run this once as core to remove the assistant's other projects:",
                    file=sys.stderr,
                )
                print(f"  sudo install -m 644 {helper} /tmp/opencode-projects.py", file=sys.stderr)
                print(
                    "  sudo -u core /usr/bin/python3 /tmp/opencode-projects.py "
                    f"--db {assistant_db} --home /opt/data --name assistant --delete-extras",
                    file=sys.stderr,
                )
    elif host == "smorespro":
        status = max(
            status,
            _prune_db(
                home / ".local" / "share" / "opencode" / "opencode.db", resolved_home, "laptop"
            ),
        )
        status = max(
            status,
            _name_api(
                "https://agent.stonecat-jazz.ts.net",
                remote_password,
                resolved_home,
                "agent",
            ),
        )
        status = max(
            status,
            _name_api(
                "https://assistant.stonecat-jazz.ts.net",
                assistant_password,
                "/opt/data",
                "assistant",
            ),
        )
    else:
        print(f"opencode-projects: no projects mapped for {host}", file=sys.stderr)
    return status


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if any(
        arg.startswith("--db") or arg in {"--home", "--name", "--delete-extras", "--dry-run"}
        for arg in args
    ):
        return helper_main(args)
    return _prune_main()


if __name__ == "__main__":
    raise SystemExit(main())
