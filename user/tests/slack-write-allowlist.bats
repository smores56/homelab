#!/usr/bin/env bats
# The Slack write gate: the only check between Claude and a Slack send or canvas
# edit, so every target off its lists, and every input it cannot read, is denied.
load helpers

setup() {
    hook=$dotfiles_root/work/.claude/hooks/slack-write-allowlist.sh
    send=mcp__claude_ai_Slack__slack_send_message
    canvas=mcp__claude_ai_Slack__slack_update_canvas
}

# gate <json>: the hook as settings.json runs it, where a crash also denies.
gate() { printf '%s' "$1" | sh -c "\"$hook\" || exit 2"; }

@test "sends to Sam's self-DM are allowed under either id, threads included" {
    for input in "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"U0C6SJS6LQ2\"}}" \
        "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"D0C6LGMPJD9\",\"thread_ts\":\"1.2\"}}"; do
        run gate "$input"
        assert_success
        assert_output --partial '"permissionDecision": "allow"'
    done
}

@test "edits to the drafts canvas are allowed" {
    run gate "{\"tool_name\":\"$canvas\",\"tool_input\":{\"canvas_id\":\"F0CT413FBL3\"}}"
    assert_success
    assert_output --partial '"permissionDecision": "allow"'
}

@test "every other target, a draft deletion, and unreadable input are denied" {
    for input in "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"C0123\"}}" \
        "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"U0C6SJS6LQ2\",\"draft_id\":\"x\"}}" \
        "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"U0C6SJS6LQ2 C0123\"}}" \
        "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"F0CT413FBL3\"}}" \
        "{\"tool_name\":\"$canvas\",\"tool_input\":{\"canvas_id\":\"F0OTHER\"}}" \
        "{\"tool_name\":\"$canvas\",\"tool_input\":{\"canvas_id\":\"U0C6SJS6LQ2\"}}" \
        "{\"tool_name\":\"$canvas\",\"tool_input\":{}}" \
        '{"tool_input":{"channel_id":"U0C6SJS6LQ2"}}' \
        'garbage' ''; do
        run gate "$input"
        assert_failure 2
    done
}

@test "a canvas edit carrying a real mention is denied, since a canvas mention notifies" {
    for mention in '![](@U0B65N9B318) hi' '<@U0B65N9B318> hi' '![](!subteam^S0CJAAY7GNP)' '<!subteam^S0CJAAY7GNP>' '<!here>'; do
        input=$(jq -nc --arg t "$canvas" --arg m "$mention" \
            '{tool_name: $t, tool_input: {canvas_id: "F0CT413FBL3", sections: [{edit_type: "append", section_id: "s", content: $m}]}}')
        run gate "$input"
        assert_failure 2
    done
    run gate "{\"tool_name\":\"$canvas\",\"tool_input\":{\"canvas_id\":\"F0CT413FBL3\",\"content\":\"<@U0B65N9B318>\"}}"
    assert_failure 2
    run gate "{\"tool_name\":\"$canvas\",\"tool_input\":{\"canvas_id\":\"F0CT413FBL3\",\"sections\":[{\"content\":\"\`@Jarrod Wong\` hi\"}]}}"
    assert_success
}

@test "a missing hook denies instead of passing the call through" {
    hook=$BATS_TEST_TMPDIR/absent.sh
    run gate "{\"tool_name\":\"$send\",\"tool_input\":{\"channel_id\":\"U0C6SJS6LQ2\"}}"
    assert_failure 2
}
