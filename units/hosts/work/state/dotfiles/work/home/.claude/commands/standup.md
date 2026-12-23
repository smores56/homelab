---
name: standup
description: Draft my daily standup reply in the latest "Daily Standup Thread" in #engg-backend from what I did in Slack, Jira, GitHub, Calendar and Granola, saved as a Slack draft in that thread and never sent. Use when I type /standup or ask to write, draft or prep my standup update.
argument-hint: "[notes to include, or a thread link to use instead of the latest]"
---

# Draft my standup

Write my reply to the newest Daily Standup Thread in #engg-backend and save it as a **draft** in that thread. Never send it, never edit Jira or GitHub, never @-mention anyone.

## Slack budget (hard limit)

My Slack access was revoked once for scraping. Per run, at most:

- 1 search to find the standup parent (skip it when `$ARGUMENTS` holds a thread link)
- 3 pages of one search for my own messages, plus 1 search for my replies in #engg-backend
- 2 `slack_read_thread` calls, only where one of my messages is unintelligible without its thread
- 1 `slack_send_message_draft`

No `slack_read_channel`, no searching other people's messages, no reading channels I did not post in. When the budget runs out, write from what you have.

## 1. Find the thread

A workflow bot posts `:thread: Standup thread for next business day` (no date in it) at 15:00 ET every business day. `slack_search_public_and_private` with `filters: "in:<#C0ABFJ4PM7U> after:<today - 7 days>"`, `keywords: ["\"Standup thread for next business day\""]`, `include_bots: true`, `sort: timestamp`, `limit: 5`, `include_context: false`. Take the newest result; its `Message_ts` is the `thread_ts`.

- **Work day** = the date the parent was posted, in America/New_York. The update reports on that day: run on Monday morning, it answers Friday's thread.
- **Next day** = the next business day after the work day (Friday → Monday).
- **Due** = 8:50 ET on the next day; a bot then builds the backend sync agenda from each reply's blockers line. If the due time has passed (say, run at 2 PM before today's thread is up), stop and tell me which thread you found and that it is stale.

If no parent is found, stop and say so; do not draft anywhere else.

## 2. Gather (run the sources in parallel)

**Window** = the work day, 00:00 to 24:00 ET. Work after it belongs in the plan, not in the work-day list. Slack's `after:`/`before:` dates are exclusive.

**My Slack messages.** `slack_search_public_and_private`, `filters: "from:<@U0C6SJS6LQ2> after:<work day - 1> before:<work day + 1>"`, `sort: timestamp`, `limit: 20`, `response_format: concise`. Page with `cursor` while pages are full, up to 3; much of it is social chatter, so skim and keep only work. DMs are context only: never quote them or name what was private.

**Already replied?** `from:<@U0C6SJS6LQ2> in:<#C0ABFJ4PM7U> after:<work day - 1>`, `limit: 20`, `response_format: detailed`, `include_context: false` (concise results carry no permalink). Only a hit posted after the parent can be a reply to it; if such a hit's permalink carries `thread_ts=<the standup thread_ts>`, stop and show me that reply. My morning reply to the previous thread is not one.

**GitHub.** `@me` across both orgs, PRs I opened or reviewed in the window (`state` says merged, open or closed):

```sh
for q in --author=@me --reviewed-by=@me; do
  gh search prs $q --owner=blitzy-ai --owner=blitzy-platform \
    --updated=">=<work day>" --limit 30 --json repository,number,title,url,state,isDraft
done
```

A `--reviewed-by` hit counts as a review that day only if `gh pr view <url> --json reviews` shows my review in the window; skip the check for my own PRs.

**Jira** (acli first; Rovo `searchJiraIssuesUsingJql` with cloudId `0fafbe3e-02d5-4552-911c-d756134897a9` only if acli fails):

```sh
acli jira workitem search --json --limit 30 --fields key,summary,status,issuetype \
  --jql '(assignee = currentUser() OR reporter = currentUser()) AND updated >= "<work day>" ORDER BY updated DESC'
acli jira workitem search --json --limit 20 --fields key,summary,status \
  --jql 'assignee = currentUser() AND statusCategory = "In Progress" ORDER BY priority DESC'
```

`updated` changes when anyone touches a ticket, so a ticket from the first query is an item only if another source shows I worked on it (my PR, my Slack message, a meeting) or I created it that day. The second query feeds the plan. Links are `https://blitzy.atlassian.net/browse/<KEY>`.

**Calendar.** `list_events` for the work day and the next day, `pageSize: 25`. Titles only; skip lunch, focus blocks, OOO and personal events.

**Granola.** `search_meetings` with `attended_only: true` over the work day. For work meetings, `get_meetings` on those IDs for the summary and action items assigned to me (they feed the plan). Do not pull transcripts. An empty result is normal (I rarely capture notes); do not widen past `attended_only`, which only adds other people's meetings.

## 3. Keep only my job

Keep: work in `blitzy-ai` / `blitzy-platform` repos, Blitzy Jira tickets, PR reviews for teammates, incidents, customer issues, and work meetings with an outcome.

Drop: dotfiles, homelab, personal repos (`smores56/*`), my own Claude Code skills, agents and settings, Slack/Claude tooling I built for myself, and anything with no Blitzy org repo or ticket behind it. When unsure, leave it out of the draft and list it for me under it.

Merge evidence about one piece of work into one bullet: a ticket, its PR and the Slack thread about it are one item.

## 4. Write it

Three blocks, italic weekday headings, flat bullets, no emoji:

```
No blockers.

_Friday_
• [Neo4j tenant isolation](https://blitzy.atlassian.net/browse/ABK-7674): merged the tenancy-mode rollout across [terraform](https://github.com/blitzy-ai/archie-terraform/pull/1104), [admin](https://github.com/blitzy-ai/archie-service-admin/pull/1056) and [harness](https://github.com/blitzy-platform/archie-harness/pull/77)
• [Expire unused BiP approval reservations](https://blitzy.atlassian.net/browse/ABK-7867): merged
• Reviewed [Fail closed on builder content policy](https://github.com/blitzy-platform/archie-shared/pull/729)

_Monday_
• Switch dev `NEO4J_TENANCY_MODE` to enforce and re-run the isolation test
• Get [Allow only the APOC procedures the code graph uses](https://github.com/blitzy-ai/archie-terraform/pull/1131) ready for review
```

Each bullet leads with the piece of work, then a colon and what moved. Avoid what makes long replies hard to read: nested `◦ ▪︎` levels, a bullet per PR action ("approved", "added comment"), pasted bare URLs, status essays.

- **Line 1** is `No blockers.` unless I am *really* blocked: work stopped on something the group can help with or should know about (an outage, a missing access grant nobody owns, a cross-team dependency). Waiting on one person's review is not a blocker; that goes to them, not the group. If a blocker qualifies, write `Blocked: <what>, need <who/what>` instead. When unsure, write `No blockers.` and tell me about the candidate under the draft.
- **Day headings** are `_<weekday of the work day>_` and `_<weekday of the next day>_`, so they read right whether the reply goes out that afternoon or the next morning.
- **Links**: the link text is the ticket's or PR's *name* (its summary or title, shortened to a few words), never the bare key or `repo#N`. Slack drafts take markdown: `[name](url)`. When one ticket has several PRs, link the ticket by name and the PRs by repo short name, as in the example.
- **Bullets** say what moved: opened, merged, reviewed, debugged, decided, shipped to qa/prod. Three to six bullets, one line each, past tense for the work day, plain verbs for the plan. No filler, no adjectives, no restating the ticket.
- **Plan** comes from in-progress tickets, my open PRs' next step, Granola action items, work done after the window, and next-day meetings that matter. Two to four bullets.
- **People**: plain names, never `<@U...>`. Never mention Sid by handle; plain "Sid" only if he is part of the work.

## 5. Draft it

`slack_send_message_draft` with `channel_id: C0ABFJ4PM7U`, `thread_ts: <parent ts>`, `message: <the text>`. The draft always goes in the standup thread, never my self-DM or anywhere else, whatever my usual habit for other Slack drafts.

- `attached_draft_exists`: a draft is already open in that channel. Do not delete or overwrite it; tell me to clear it and give me the text to paste.
- Any other error: give me the text and the error verbatim.

Then reply with the thread link, the due time, the drafted text, and a short **Left out** list (items dropped as personal or unsure, and any blocker candidate), so I can add them back before sending.
