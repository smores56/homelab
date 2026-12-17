#!/usr/bin/env bats
# work/.local/bin/claude-memory-consolidate: the daily launchd job that tidies
# each Claude Code project's auto memory with one headless Grid session. A stub
# claude-grid on PATH stands in for the model and records how it was called.
load helpers

setup() {
    home=$BATS_TEST_TMPDIR/home
    mem=$home/.claude/projects/-Users-me/memory
    mkdir -p "$mem" "$home/bin"
    printf -- '- [A](a.md) — a\n' >"$mem/MEMORY.md"
    printf 'fact a\n' >"$mem/a.md"
    calls=$BATS_TEST_TMPDIR/calls
    cat >"$home/bin/claude-grid" <<EOF
#!/bin/sh
printf '%s|%s|%s\n' "\$PWD" "\$CLAUDE_CODE_DISABLE_AUTO_MEMORY" "\$*" >>'$calls'
[ -z "\${STUB_EMPTY:-}" ] || : >"\$STUB_EMPTY"
exit "\${STUB_STATUS:-0}"
EOF
    chmod +x "$home/bin/claude-grid"
    job=$dotfiles_root/work/.local/bin/claude-memory-consolidate
    backups=$home/.local/state/claude-memory/backups
}

consolidate() {
    env -i HOME="$home" PATH="$home/bin:$PATH" ${STUB_EMPTY:+STUB_EMPTY=$STUB_EMPTY} \
        ${STUB_STATUS:+STUB_STATUS=$STUB_STATUS} sh "$job"
}

@test "each memory dir gets one Grid session with no shell tool" {
    run consolidate
    assert_success
    run cat "$calls"
    assert_output --partial "$mem|1|-p"
    assert_output --partial "--permission-mode acceptEdits"
    assert_output --partial "--tools Read,Edit,Write,Glob,Grep"
    assert_output --partial "--allowedTools Read Edit Write Glob Grep"
    refute_output --partial "Bash"
}

@test "the memory is backed up before the session" {
    run consolidate
    assert_success
    run sh -c "tar -tzf '$backups'/-Users-me/*.tar.gz"
    assert_output --partial "a.md"
}

@test "an unchanged memory dir is skipped on the next run" {
    consolidate
    run consolidate
    assert_success
    run grep -c "^$mem|" "$calls"
    assert_output 1
}

@test "a memory written after the last run is consolidated again" {
    consolidate
    sleep 1
    printf 'fact b\n' >"$mem/b.md"
    run consolidate
    run grep -c "^$mem|" "$calls"
    assert_output 2
}

@test "a memory the session emptied is deleted" {
    STUB_EMPTY=$mem/a.md run consolidate
    assert_success
    run test -e "$mem/a.md"
    assert_failure
}

@test "a failed session fails the job" {
    STUB_STATUS=3 run consolidate
    assert_failure
}

@test "a failed session is retried on the next run" {
    STUB_STATUS=3 consolidate || true
    run consolidate
    assert_success
    run grep -c "^$mem|" "$calls"
    assert_output 2
}

@test "a project whose name extends another's keeps its own marker" {
    other=$home/.claude/projects/-Users-me-x/memory
    mkdir -p "$other"
    printf 'x\n' >"$other/MEMORY.md"
    consolidate
    sleep 1
    printf 'fact b\n' >"$mem/b.md"
    sleep 1
    printf 'y\n' >>"$other/MEMORY.md"
    run consolidate
    run grep -c "^$mem|" "$calls"
    assert_output 2
}

@test "an emptied index restores the memory from its backup and fails" {
    STUB_EMPTY=$mem/MEMORY.md run consolidate
    assert_failure
    run cat "$mem/MEMORY.md"
    assert_output --partial "[A](a.md)"
}

@test "an idle project keeps its newest backup past the retention window" {
    consolidate
    touch -t 202512010000 "$mem"/*.md
    touch -t 202601010000 "$backups"/-Users-me/*.tar.gz
    run consolidate
    run sh -c "ls '$backups'/-Users-me/*.tar.gz | wc -l"
    assert_output --regexp '^ *1$'
    run grep -c "^$mem|" "$calls"
    assert_output 1
}

@test "the job is a daily launchd agent with a bounded log" {
    run python3 -c '
import sys, tomllib
a = tomllib.load(open(sys.argv[1], "rb"))["bootstrap"]["macos"]["launchd"]["agents"]["claude-memory-consolidate"]
args = " ".join(a["args"])
assert a["program"] == "/bin/sh", a
assert a["start_calendar_interval"] == [{"hour": 9, "minute": 0}], a
assert "claude-memory-consolidate" in args and "Library/Logs/claude-memory-consolidate.log" in args, args
' "$dotfiles_root/global/mise.work.toml"
    assert_success
}
