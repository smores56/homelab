---
name: pr-review
description: Draft my review-request post for one or more work PRs as a Slack draft in #engg-pr, in the team's format, never sent. Use when I type /pr-review, ask to request reviews, or have just opened a work PR that needs reviewers.
argument-hint: "<PR URLs> [reviewer per PR, cc, urgency or context]"
---

# Draft a PR review request

Every work review request starts with a post in #engg-pr (`C08ULNVQFGW`). Draft it there as a **draft** and never send it.

## 1. Read the PRs

For each PR in `$ARGUMENTS` (or the PRs I just opened in this session):

```sh
gh pr view <url> --json title,url,additions,deletions,isDraft,headRefName,reviewRequests,body
```

- **Ticket**: the `ABK-1234` / `AINF-1234` key from the title or branch.
- **Size**: `(+additions/−deletions)`. Leave out a side that is zero: `(−142)`, `(+393)`.
- **Draft PRs**: list them for me so I undraft them before posting; reviewers ask "Draft PR?" otherwise. For `blitzy-platform` PRs, also warn me that undrafting auto-requests Sid.

## 2. Pick the reviewer

Use the reviewer I named for each PR. If I named none, use the PR's requested reviewers. If it has none, ask me; do not guess. Find each person's Slack ID with `slack_search_users`.

Never tag Sid or Peter White, in the post or in a cc. `blitzy-platform` PRs need Sid's approval last, after someone else approves. That ask is mine to make in the thread later, so leave it out of the draft.

## 3. Write it

Describe each PR in one plain-language line about what it changes in behavior, not its title copied over. No filler and no "small PR".

**One PR**, a single line:

```
<@REVIEWER> (cc: <@STAKEHOLDER>) please review: limit the APOC allowed procedures to exactly the 8 behaviors our code uses, nothing more (ABK-7674, +21/−2) https://github.com/blitzy-ai/archie-terraform/pull/1131
```

**Several PRs** (one ticket, or one push): a context line, one bullet per PR with its reviewer first, then a cc line:

```
Working on getting [ABK-7979](https://blitzy.atlassian.net/browse/ABK-7979) out ASAP, need some reviews please.
• <@REVIEWER_A> Refuse VM job submissions without Enterprise, jobs already running on a VM still finish (+685/−9) https://github.com/blitzy-ai/archie-service-job-manager/pull/406
• <@REVIEWER_A> Refuse job retriggers as well, stacked on the above (+214/−9) https://github.com/blitzy-ai/archie-service-job-manager/pull/407
• <@REVIEWER_B> Turn job-manager's new VM refusal into a 403 (+184/−6) https://github.com/blitzy-ai/archie-service-backend/pull/3560
cc <@STEVE>
```

- Say a PR is stacked on another when it is.
- Put urgency or context in the first line only when I gave it (for example "hotfix needed by tomorrow").
- cc means the ticket's stakeholder or Steve Small, only when I ask or the work is urgent.
- If a PR restarts or reconfigures a prod service (terraform, helm, a DB setting), say so in the line and remind me that it may need a scheduled downtime post in #engg-team.

## 4. Draft it

`slack_send_message_draft` with `channel_id: C08ULNVQFGW` and `message: <the text>`. Mentions stay as `<@U...>` so they resolve when I send it.

- `attached_draft_exists`: do not delete or overwrite it. Tell me to clear it and give me the text to paste.
- Any other error: give me the text and the error verbatim.

Then reply with the drafted text and anything I must do before sending (undraft, pick a reviewer, the Sid warning).
