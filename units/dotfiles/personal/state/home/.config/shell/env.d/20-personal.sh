# shellcheck shell=sh
# Personal machines reach the terminal and both OpenCode servers over the
# tailnet; the work Mac has neither. The terminal path is the session name, so
# it tracks smortress's `hostname -s`. smortress is the coding server itself,
# so its shim stays on the local service.
export ZELLIJ_REMOTE_URL=https://terminal.stonecat-jazz.ts.net/smortress
export OPENCODE_REMOTE_URL=https://agent.stonecat-jazz.ts.net
export OPENCODE_ASSISTANT_REMOTE_URL=https://assistant.stonecat-jazz.ts.net
