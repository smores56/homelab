#!/bin/sh
# PreToolUse gate for Slack writes. A deny rule would hide a tool and a hook allow cannot
# override deny/ask rules, so this hook is the only gate: it allows listed targets and denies
# every other call, including input it cannot parse.
# Sam's DM to himself: U0C6SJS6LQ2 (user id), D0C6LGMPJD9 (IM id).
SEND_ALLOWED="U0C6SJS6LQ2 D0C6LGMPJD9"
# The "Claude drafts" canvas.
CANVAS_ALLOWED="F0CT413FBL3"

# draft_id deletes a draft that may live in any channel, so a send carrying it is never allowed.
# A mention in a canvas notifies the person, so canvas edits must name people as plain text.
target=$(jq -r '
  if .tool_name == "mcp__claude_ai_Slack__slack_send_message" then
    if .tool_input.draft_id then empty else "send:" + (.tool_input.channel_id // "") end
  elif .tool_name == "mcp__claude_ai_Slack__slack_update_canvas" then
    if any(.tool_input | .. | strings; test("<[@!]|\\]\\([@!]")) then empty
    else "canvas:" + (.tool_input.canvas_id // "") end
  else empty end' 2>/dev/null)

for id in $SEND_ALLOWED; do allowed="$allowed send:$id"; done
for id in $CANVAS_ALLOWED; do allowed="$allowed canvas:$id"; done
for t in $allowed; do
  if [ -n "$target" ] && [ "$target" = "$t" ]; then
    jq -n --arg t "$target" '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "allow",
      permissionDecisionReason: ("Slack write allowlist: " + $t)}}' && exit 0
  fi
done

echo "Slack write denied (${target:-unparsed or carrying a mention}). Allowed: slack_send_message to [$SEND_ALLOWED] without draft_id; slack_update_canvas on [$CANVAS_ALLOWED] with people as plain '@Name' text, never <@U…> or ![](@U…) mentions. Put drafts in the Claude drafts canvas and let Sam send them." >&2
exit 2
