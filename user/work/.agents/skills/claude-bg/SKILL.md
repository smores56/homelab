---
name: claude-bg
description: Delegate work to Muse Spark Open on Baseten Grid instead of the Agent tool - a one-shot `claude-grid -p` for subagent-style tasks, or a background session with `claude-grid-bg`. Use whenever you would spawn a subagent, the user asks to start a background Claude or coding agent, run a Claude task asynchronously, delegate work to another local Claude session, or mentions `--bg`, even if they do not name this skill.
---

# Delegating to Grid

Delegated work runs on Baseten Grid (Muse Spark Open) through `claude-grid`, which is plain `claude` with a different settings file: the child reads the same `~/.claude` rules, skills, memory and hooks. It has no claude.ai connectors (Slack, Jira, Gmail, Drive, Datadog, Granola), and it does not inherit this conversation, so its prompt carries the goal, relevant paths, constraints, and expected result.

Use the Agent tool, which runs on Sonnet, only when the task needs a claude.ai connector or Grid fails (auth error, 5xx, model unavailable). Say so when falling back.

## One-shot task

The subagent replacement: it runs to completion and prints its final answer.

```bash
claude-grid -p --permission-mode auto "<complete task prompt>"
```

Run it from the intended project directory. A headless session cannot ask for permission, so without `--permission-mode auto` every gated tool call is refused. Set `run_in_background` on the Bash call when it may take more than a couple of minutes; you are notified when it exits.

## Background session

A real session that keeps working after the command returns and can be attached to. Run it as a normal foreground Bash call; it detaches and returns immediately. It cannot spawn subagents, and a hook blocks plain `claude --bg` and `claude respawn`.

```bash
claude-grid-bg --name "<short-name>" "<complete task prompt>"
```

For code changes, follow the repository's normal branch/worktree rules; add `--worktree <name>` when an isolated CLI-managed worktree is wanted. Capture and report the session ID printed by the command. A successful launch is not a completed task.

Example prompt:

```text
In the current repository, investigate why the parser drops empty lines. Read only; do not edit files or contact anyone. Return the root cause with file:line evidence, or state what remains unverified.
```

### Check and manage

```bash
claude agents --json          # active sessions
claude agents --json --all    # include completed sessions
claude logs <id>              # recent terminal output
claude stop <id>              # stop; keeps the conversation
```

Use `claude-grid-bg --resume <id> "<follow-up prompt>"` to continue a stopped session in the background.

Give the user `claude attach <id>` when interactive access would help; do not run the interactive attach command inside a tool call. Check logs when useful rather than repeatedly polling. Remove a session with `claude rm <id>` only when the user asks.
