# -*- coding: utf-8 -*-
"""Reddit through Firecrawl's Alexandria data providers (paid, last resort).

Used after the free routes (official API, browser) fail, e.g. when Reddit's
network-security filter blocks this machine. Needs the user's own Firecrawl
API key (`agent-reach configure firecrawl-key`, or FIRECRAWL_API_KEY). Each
call is billed to that Firecrawl account (about 1 credit), so one request is
made per action and nothing is retried. Read only.

API: POST https://api.firecrawl.dev/v2/scrape with an `alexandria` body; the
result is under data.alexandria[0].data
(https://docs.firecrawl.dev/features/alexandria).
"""

from __future__ import annotations

from typing import List, Optional

from agent_reach.backends import reddit_api
from agent_reach.runtime.result import (
    NEED_SETUP,
    NOT_FOUND,
    TIMEOUT,
    UPSTREAM_BROKEN,
    ReachError,
    make_item,
    unix_to_iso,
)

SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
PROVIDER = "scrapecreators"
SETUP_HINT = ("The user gets an API key at https://www.firecrawl.dev/app/api-keys and runs "
              "`agent-reach configure firecrawl-key` in their own terminal. Calls are billed to their "
              "Firecrawl credits. Never ask for or type the key yourself.")


def _key() -> str:
    from agent_reach.config import Config

    key = Config(read_only=True).get("firecrawl_api_key")
    if not key:
        raise ReachError(NEED_SETUP, "Firecrawl API key is not configured", hint=SETUP_HINT)
    return str(key)


def _error_text(payload) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            err = err.get("message") or err.get("code")
        return str(err or payload.get("message") or payload.get("code") or "")[:200]
    return ""


def _call(capability: str, options: dict, timeout: float) -> dict:
    """Run one capability once and return its data object."""
    import requests

    key = _key()
    try:
        resp = requests.post(
            SCRAPE_URL,
            headers={"Authorization": "Bearer " + key},
            json={"alexandria": {"provider": PROVIDER, "capability": capability, "options": options}},
            timeout=max(5.0, min(timeout, 60.0)),
        )
    except requests.Timeout:
        raise ReachError(TIMEOUT, f"Firecrawl {capability} timed out") from None
    except requests.RequestException as exc:
        raise ReachError(UPSTREAM_BROKEN, f"Firecrawl {capability} failed: {type(exc).__name__}") from None
    try:
        payload = resp.json()
    except ValueError:
        payload = None
    if resp.status_code == 401:
        raise ReachError(NEED_SETUP, "Firecrawl rejected the API key (HTTP 401)", hint=SETUP_HINT)
    if resp.status_code != 200 or not isinstance(payload, dict):
        # 402 = out of credits, 403 = plan or provider terms, 429 = Firecrawl's own rate limit.
        # None of these is a Reddit rate limit, so the channel is not put on cooldown.
        detail = _error_text(payload)
        raise ReachError(UPSTREAM_BROKEN, f"Firecrawl {capability} returned HTTP {resp.status_code}"
                         + (f": {detail}" if detail else ""))
    body = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    results = body.get("alexandria") if isinstance(body, dict) else None
    first = results[0] if isinstance(results, list) and results else results
    if not isinstance(first, dict):
        raise ReachError(UPSTREAM_BROKEN, f"Firecrawl {capability} returned no result: {_error_text(payload)}")
    if first.get("error"):
        raise ReachError(UPSTREAM_BROKEN, f"Firecrawl {capability} failed: {_error_text(first)}")
    data = first.get("data")
    if not isinstance(data, dict):
        raise ReachError(UPSTREAM_BROKEN, f"Firecrawl {capability} returned an unexpected result")
    return data


def _post_item(d: dict, text: Optional[str] = None) -> dict:
    link = d.get("url") or ""
    if d.get("permalink") and "/comments/" not in link:
        link = "https://www.reddit.com" + d["permalink"]
    sub = d.get("subreddit")
    raw = {
        "id": d.get("id"), "subreddit": f"r/{sub}" if sub else None, "score": d.get("score"),
        "comments": d.get("num_comments"), "upvote_ratio": d.get("upvote_ratio"), "flair": d.get("link_flair_text"),
    }
    return make_item(title=d.get("title"), url=link or None, author=d.get("author"),
                     published_at=unix_to_iso(d.get("created_utc")),
                     text=text if text is not None else (d.get("selftext") or ""), raw=raw)


def _posts(data: dict, limit: int) -> List[dict]:
    rows = data.get("posts")
    return [_post_item(r) for r in rows if isinstance(r, dict)][:limit] if isinstance(rows, list) else []


def search(query: str, limit: int, timeout: float) -> List[dict]:
    return _posts(_call("reddit/search-posts", {"query": query, "sort": "relevance", "trim": True}, timeout), limit)


def subreddit(name: str, limit: int, timeout: float, sort: str = "hot") -> List[dict]:
    sub, order = reddit_api.subreddit_name(name), reddit_api.check_sort(sort)
    return _posts(_call("reddit/subreddit-posts", {"subreddit": sub, "sort": order, "trim": True}, timeout), limit)


def read(target: str, timeout: float, comments: int = 20) -> List[dict]:
    pid = reddit_api.post_id(target)
    t = str(target).strip()
    url = t.split("?")[0] if "reddit.com/" in t and "/comments/" in t else f"https://www.reddit.com/comments/{pid}/"
    data = _call("reddit/post-comments", {"url": url, "trim": True}, timeout)
    post = data.get("post")
    if not isinstance(post, dict) or not (post.get("title") or post.get("selftext")):
        raise ReachError(NOT_FOUND, f"Reddit post {pid} not found")
    lines = [post.get("selftext") or post.get("url") or ""]
    raw_comments = []
    rows = data.get("comments") if isinstance(data.get("comments"), list) else []
    for c in rows[:comments]:
        if isinstance(c, dict) and c.get("body"):
            lines.append(f"\n@{c.get('author') or ''} ({c.get('score', 0)}): {c['body']}")
            raw_comments.append({"author": c.get("author"), "score": c.get("score"), "body": c.get("body"),
                                 "created_at": c.get("created_at_iso") or unix_to_iso(c.get("created_utc"))})
    item = _post_item(post, text="\n".join(lines).strip())
    if not item.get("url"):
        item["url"] = url
    item["raw"]["top_comments"] = raw_comments
    return [item]
