---
name: agent-reach-local-setup
description: >
  How Agent Reach is set up on this Mac and how to repair it. Use when `agent-reach` is missing or
  "command not found", after `agent-reach update`, when Reddit search/subreddit/read or X/Twitter
  search fails or reports NEED_SETUP / NEED_LOGIN / "blocked by network security", or when the user
  asks to update, reinstall or fix Agent Reach.
---

# Agent Reach on this Mac

Use the `agent-reach` skill for normal use. This skill covers what is specific to this machine.

## What is installed

- Agent Reach runs from the user's GitHub fork, not the upstream release:
  `DeepasriMPrasad/Agent-Reach`, branch `main` (local clone: `~/Downloads/Agent-Reach`).
  Never install the PyPI package named `agent-reach`; it is a different project.
- The command is `~/.local/bin/agent-reach`, linked at `/opt/homebrew/bin/agent-reach` so non-interactive
  shells find it. If it is "not found", call it by the full path and re-create the link.
- Reddit backends, tried in order: `api` (no keys; Reddit no longer issues them, so NEED_SETUP is normal),
  `opencli` (browser, free; signed in), `firecrawl` (the user's saved Firecrawl key; about 1 credit per call).
  Reddit blocks subreddit listings from this network, so those succeed through `firecrawl` after the
  browser attempt fails. That fallback is expected, not an error.
- X/Twitter and Reddit are signed in with the user's own accounts in Agent Reach's dedicated browser.
- If `firecrawl` reports NEED_SETUP (no key saved) and the session has the Firecrawl connector, its
  `scrapecreators` provider (`reddit/subreddit-posts`, `reddit/search-posts`, `reddit/post-comments`)
  is a fallback; it bills the same credits, so make one call per need.

## Rules

- Never type, ask for, print or move the user's passwords or API keys. They run
  `agent-reach login <channel>` or `agent-reach configure <key>` themselves; you may open the prompt for them.
- Never solve, bypass or evade captchas or bot checks. If a site blocks a route, use another supported
  route or tell the user.
- Read only: no posting, voting or messaging.
- Firecrawl calls cost the user credits: one call per need, no loops, no re-runs to re-read a result.
- After a failed call Agent Reach pauses that backend for about 2 minutes (1 hour after a rate limit).
  Wait; do not retry in a loop.

## After `agent-reach update` (or if Reddit's extra backends disappear)

`update` reinstalls the upstream release and drops the fork's code. Restore everything with the
fork's install script (it reinstalls from `main`, refreshes the skill, re-applies the OpenCLI Reddit
search patch, links the command and installs this skill):

```bash
bash ~/Downloads/Agent-Reach/scripts/install-fork.sh
```

Without the clone: `git clone https://github.com/DeepasriMPrasad/Agent-Reach ~/Downloads/Agent-Reach` first.
Keys and logins survive updates and reinstalls.

## Quick health check

```bash
agent-reach reddit subreddit python --sort new --limit 3    # expect backend: firecrawl
agent-reach reddit search "python asyncio tips" --limit 3   # expect backend: opencli
agent-reach twitter search "claude code" --limit 3          # NEED_LOGIN -> user runs `agent-reach login twitter`
```
