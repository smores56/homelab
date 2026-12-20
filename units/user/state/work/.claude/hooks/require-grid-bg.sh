#!/bin/sh
# PreToolUse(Bash): background sessions must start through claude-grid-bg so they use Grid.
cmd=$(jq -r '.tool_input.command // ""')
if printf '%s\n' "$cmd" | grep -Eq '(^|[;&|(`[:space:]])claude([[:space:]][^;&|]*)?[[:space:]](--bg|--background|respawn)([[:space:]=]|$)'; then
  jq -n '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny",
    permissionDecisionReason: "Background sessions run on Baseten Grid: use `claude-grid-bg [--name N] [--worktree W] \"<prompt>\"` (same flags as claude --bg, minus --bg). `claude respawn` is blocked because it would drop the Grid settings; use `claude-grid-bg --resume <id> \"<prompt>\"`."}}'
fi
exit 0
