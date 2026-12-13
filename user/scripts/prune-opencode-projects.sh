#!/bin/sh
# Make each OpenCode server carry one project: its owner's home, with a stable
# display name. The server's project list lives in its SQLite database, so the
# HTTP API can rename a project but cannot delete one; see
# scripts/opencode-projects.py for the database side.
#
# This runs locally on the machines that own the servers. smortress owns the
# coding server (user database) and the assistant (root-owned state dataset);
# smorespro owns its local coding server. The assistant's dataset is mode 0750
# core:core, so its cleanup needs root and is printed rather than attempted.
set -eu

case $0 in
    */*) self=$0 ;;
    *) self=$(command -v -- "$0" 2>/dev/null || printf '%s\n' "$0") ;;
esac
self=$(readlink -f -- "$self" 2>/dev/null || printf '%s\n' "$self")
dir=$(CDPATH='' cd -- "$(dirname -- "$self")" && pwd -P)
helper=$dir/opencode-projects.py
opencode=$HOME/.opencode/bin/opencode
host=$(uname -n)
assistant_password=$HOME/.config/opencode/assistant-password
assistant_db=${OPENCODE_ASSISTANT_DB:-/var/lib/state/agent/local/.local/share/opencode/opencode.db}

home=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$HOME")
status=0

name_api() {
    url=$1
    password_file=$2
    directory=$3
    name=$4

    [ -r "$password_file" ] && [ -x "$opencode" ] || return 0
    id=$(python3 -c 'import hashlib, sys; print(hashlib.sha1(("directory:" + sys.argv[1]).encode()).hexdigest())' "$directory")
    OPENCODE_PASSWORD=$(cat "$password_file") "$opencode" --server "$url" \
        api project.update --param "projectID=$id" --data "{\"name\":\"$name\"}" >/dev/null 2>&1 || {
        printf 'opencode-projects: could not name %s on %s (server down or project missing)\n' "$name" "$url" >&2
        status=1
        return 0
    }
    printf 'opencode-projects: %s project named %s\n' "$url" "$name"
}

assistant_project_count() {
    [ -r "$assistant_password" ] && [ -x "$opencode" ] || return 0
    OPENCODE_PASSWORD=$(cat "$assistant_password") "$opencode" --server http://127.0.0.1:49376 \
        api get /api/project 2>/dev/null \
        | python3 -c 'import json, sys; print(len(json.load(sys.stdin)))' 2>/dev/null
}

prune_db() {
    database=$1
    directory=$2
    name=$3

    if [ ! -f "$database" ]; then
        printf 'opencode-projects: no database at %s; skipped %s\n' "$database" "$name" >&2
        return 0
    fi
    if python3 "$helper" --db "$database" --home "$directory" --name "$name" --delete-extras; then
        return 0
    fi
    status=1
    return 0
}

case $host in
    smortress)
        prune_db "$HOME/.local/share/opencode/opencode.db" "$home" agent
        name_api http://127.0.0.1:49376 "$assistant_password" /opt/data assistant
        if [ -f "$assistant_db" ] && [ -r "$assistant_db" ] && [ -w "$assistant_db" ]; then
            prune_db "$assistant_db" /opt/data assistant
        else
            # The dataset is core:core, so a user run cannot touch it. Do not
            # print the command once the API already lists only the home project.
            count=$(assistant_project_count || true)
            if [ "$count" != "1" ]; then
                printf 'opencode-projects: run this once as core to remove the assistant\047s other projects:\n' >&2
                printf '  sudo install -m 644 %s /tmp/opencode-projects.py\n' "$helper" >&2
                printf '  sudo -u core /usr/bin/python3 /tmp/opencode-projects.py --db %s --home /opt/data --name assistant --delete-extras\n' "$assistant_db" >&2
            fi
        fi
        ;;
    smorespro)
        prune_db "$HOME/.local/share/opencode/opencode.db" "$home" laptop
        name_api https://agent.stonecat-jazz.ts.net "$HOME/.config/opencode/remote-password" "$home" agent
        name_api https://assistant.stonecat-jazz.ts.net "$HOME/.config/opencode/assistant-password" /opt/data assistant
        ;;
    *)
        printf 'opencode-projects: no projects mapped for %s\n' "$host" >&2
        ;;
esac

exit "$status"
