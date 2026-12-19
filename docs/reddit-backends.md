# Reddit backends

Reddit actions (`search`, `subreddit`, `read`) try three routes in order. A route
without its key reports `NEED_SETUP` and the next one is tried, so nothing needs
configuring for the default behaviour.

| Order | Backend | Needs | Cost | Notes |
|---|---|---|---|---|
| 1 | `api` | The user's own Reddit "script" app keys | Free | Official OAuth API (`oauth.reddit.com`). Reddit has restricted creating new API apps, so this mainly suits people who already have keys. |
| 2 | `opencli` | Node, Chrome; a Reddit login for some paths | Free | The managed browser. Reddit's network-security filter can block its `.json` requests on some networks. |
| 3 | `firecrawl` | The user's Firecrawl API key | About 1 Firecrawl credit per call | Firecrawl's Alexandria data providers. Only reached after the free routes fail. One request per action, never retried. |

## Keys

Keys are optional and the user enters them in their own terminal (hidden prompt):

```bash
agent-reach configure reddit-client-id
agent-reach configure reddit-client-secret
agent-reach configure firecrawl-key
```

`FIRECRAWL_API_KEY`, `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` environment
variables work too. Keys live in `~/.agent-reach/config.yaml` (owner-only) and are
never printed. The Reddit API token is cached owner-only in
`~/.agent-reach/cache/reddit_token.json`.

## Usage

```bash
agent-reach reddit search "python asyncio tips" --limit 5
agent-reach reddit subreddit python --sort new --limit 10
agent-reach reddit read https://www.reddit.com/r/Python/comments/<id>/
agent-reach reddit subreddit python --backend firecrawl   # force one route
```

A Reddit rate limit on the official API pauses the channel as usual. A Firecrawl
error (bad key, no credits, its own rate limit) never pauses the Reddit channel.

## OpenCLI search fallback (optional local patch)

`scripts/patches/opencli-reddit-search-fallback.py` patches the OpenCLI 2.0.3 that
Agent Reach installs: when Reddit blocks `/by_id` post hydration with its
"blocked by network security" page, search returns the fields already on the
search page that loaded (title, subreddit, link, time, votes and comments) rather
than failing. It adds no requests and does not try to get around Reddit's checks.
`agent-reach update` reinstalls OpenCLI, so re-run it afterwards; `--revert` restores
the originals.

```bash
python3 scripts/patches/opencli-reddit-search-fallback.py
```

Agent Reach is read only on Reddit: no posting, voting or messaging, and it never
tries to bypass captchas or bot checks.

## Installing this fork

`scripts/install-fork.sh` installs Agent Reach from this fork (default `main`), refreshes the
skill in English, re-applies the OpenCLI patch above, links `agent-reach` into `/opt/homebrew/bin`
or `/usr/local/bin` so non-interactive shells (and every Claude Code session) find it, and installs
`claude-skills/agent-reach-local-setup` into `~/.claude/skills`. Re-run it after `agent-reach update`.

```bash
git clone https://github.com/DeepasriMPrasad/Agent-Reach ~/Downloads/Agent-Reach
bash ~/Downloads/Agent-Reach/scripts/install-fork.sh
```
