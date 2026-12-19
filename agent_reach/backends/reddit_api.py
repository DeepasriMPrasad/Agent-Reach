# -*- coding: utf-8 -*-
"""Reddit through its official OAuth API.

Uses an app-only token (client_credentials grant) from a "script" app the user
created at https://www.reddit.com/prefs/apps and saved with
`agent-reach configure reddit-client-id` / `reddit-client-secret`.
Read only: search, subreddit listings, a post with its top comments.

The token is cached owner-only in ~/.agent-reach/cache/reddit_token.json until
shortly before it expires. Nothing else is stored; keys are never printed.
"""

from __future__ import annotations

import json
import os
import re
import stat
import time
from pathlib import Path
from typing import List, Optional

from agent_reach.runtime.result import (
    BAD_INPUT,
    NEED_SETUP,
    NOT_FOUND,
    RATE_LIMITED,
    TIMEOUT,
    UPSTREAM_BROKEN,
    ReachError,
    make_item,
    unix_to_iso,
)
from agent_reach.utils.paths import home_dir

API = "https://oauth.reddit.com"
TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
# Reddit asks for a unique, descriptive User-Agent; no personal details here.
USER_AGENT = "agent-reach:reddit-api:1.0 (read-only)"
SETUP_HINT = ("Create a 'script' app at https://www.reddit.com/prefs/apps, then the user runs "
              "`agent-reach configure reddit-client-id` and `agent-reach configure reddit-client-secret` "
              "in their own terminal. Never ask for or type the values yourself.")
_ID_RE = re.compile(r"^[a-z0-9]{2,12}$", re.I)
_SUB_RE = re.compile(r"^[A-Za-z0-9_]{2,21}$")


def _token_file() -> Path:
    return home_dir() / ".agent-reach" / "cache" / "reddit_token.json"


def _credentials() -> tuple:
    from agent_reach.config import Config

    cfg = Config(read_only=True)
    cid, secret = cfg.get("reddit_client_id"), cfg.get("reddit_client_secret")
    if not cid or not secret:
        raise ReachError(NEED_SETUP, "Reddit API keys are not configured", hint=SETUP_HINT)
    return str(cid), str(secret)


def _cached_token(cid: str) -> Optional[str]:
    try:
        data = json.loads(_token_file().read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("client_id") == cid and float(data.get("expires_at", 0)) > time.time() + 60:
        return data.get("access_token")
    return None


def _save_token(cid: str, token: str, expires_in: float) -> None:
    path = _token_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"client_id": cid, "access_token": token, "expires_at": time.time() + float(expires_in)}, fh)
        os.replace(tmp, path)
    except OSError:
        pass  # caching is an optimisation only


def _http_error(resp, where: str) -> ReachError:
    status = resp.status_code
    if status == 429:
        return ReachError(RATE_LIMITED, f"Reddit API rate limited {where} (HTTP 429)")
    if status == 404:
        return ReachError(NOT_FOUND, f"Reddit API: {where} not found (HTTP 404)")
    if status in (401, 403) and "blocked by network security" in (resp.text or "").lower():
        return ReachError(UPSTREAM_BROKEN, f"Reddit's network-security filter blocked the API {where} (HTTP {status})")
    if status == 401:
        return ReachError(NEED_SETUP, "Reddit rejected the API credentials (HTTP 401)", hint=SETUP_HINT)
    if status == 403:
        return ReachError(UPSTREAM_BROKEN, f"Reddit API refused {where} (HTTP 403): private, banned or quarantined")
    return ReachError(UPSTREAM_BROKEN, f"Reddit API {where} returned HTTP {status}")


def _request(method: str, url: str, timeout: float, where: str, **kw):
    import requests

    headers = dict(kw.pop("headers", {}) or {})
    headers["User-Agent"] = USER_AGENT
    try:
        resp = requests.request(method, url, headers=headers, timeout=max(3.0, min(timeout, 30.0)), **kw)
    except requests.Timeout:
        raise ReachError(TIMEOUT, f"Reddit API {where} timed out") from None
    except requests.RequestException as exc:
        raise ReachError(UPSTREAM_BROKEN, f"Reddit API {where} failed: {type(exc).__name__}") from None
    if resp.status_code != 200:
        raise _http_error(resp, where)
    try:
        return resp.json()
    except ValueError:
        raise ReachError(UPSTREAM_BROKEN, f"Reddit API {where} did not return JSON") from None


def _token(timeout: float, fresh: bool = False) -> str:
    cid, secret = _credentials()
    if not fresh:
        cached = _cached_token(cid)
        if cached:
            return cached
    data = _request("POST", TOKEN_URL, timeout, "token request", auth=(cid, secret),
                    data={"grant_type": "client_credentials"})
    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        raise ReachError(NEED_SETUP, "Reddit did not issue an API token; check the app type is 'script'", hint=SETUP_HINT)
    _save_token(cid, token, data.get("expires_in", 3600))
    return token


def _get(path: str, params: dict, timeout: float, where: str):
    params = {**params, "raw_json": 1}
    try:
        return _request("GET", API + path, timeout, where, params=params,
                        headers={"Authorization": "bearer " + _token(timeout)})
    except ReachError as err:
        if err.code != NEED_SETUP or "credentials" not in err.message:
            raise
    # A cached token can be revoked early: fetch a new one once.
    return _request("GET", API + path, timeout, where, params=params,
                    headers={"Authorization": "bearer " + _token(timeout, fresh=True)})


def _post_item(d: dict, text: Optional[str] = None) -> dict:
    link = "https://www.reddit.com" + d.get("permalink", "") if d.get("permalink") else None
    body = d.get("selftext") or ""
    if not body and d.get("url") and not d.get("is_self"):
        body = d["url"]
    raw = {
        "id": d.get("id"), "subreddit": d.get("subreddit_name_prefixed"), "score": d.get("score"),
        "comments": d.get("num_comments"), "upvote_ratio": d.get("upvote_ratio"), "over_18": d.get("over_18"),
        "link_url": d.get("url"), "flair": d.get("link_flair_text"),
    }
    return make_item(title=d.get("title"), url=link, author=d.get("author"),
                     published_at=unix_to_iso(d.get("created_utc")), text=text if text is not None else body, raw=raw)


def _posts(listing) -> List[dict]:
    children = (listing or {}).get("data", {}).get("children", []) if isinstance(listing, dict) else []
    return [_post_item(c["data"]) for c in children if isinstance(c, dict) and c.get("kind") == "t3" and c.get("data")]


def search(query: str, limit: int, timeout: float) -> List[dict]:
    data = _get("/search", {"q": query, "limit": min(limit, 100), "sort": "relevance", "t": "all", "type": "link"},
                timeout, "search")
    return _posts(data)[:limit]


SORTS = ("hot", "new", "top", "rising")


def subreddit_name(name: str) -> str:
    sub = str(name).strip().removeprefix("/").removeprefix("r/").strip("/")
    if not _SUB_RE.match(sub):
        raise ReachError(BAD_INPUT, "subreddit must be a name like python (without r/)")
    return sub


def check_sort(sort: str) -> str:
    value = str(sort or "hot").strip().lower()
    if value not in SORTS:
        raise ReachError(BAD_INPUT, f"sort must be one of: {', '.join(SORTS)}")
    return value


def subreddit(name: str, limit: int, timeout: float, sort: str = "hot") -> List[dict]:
    sub, order = subreddit_name(name), check_sort(sort)
    return _posts(_get(f"/r/{sub}/{order}", {"limit": min(limit, 100)}, timeout, f"r/{sub}"))[:limit]


def post_id(target: str) -> str:
    t = str(target).strip()
    m = re.search(r"/comments/([a-z0-9]+)", t, re.I) or re.search(r"redd\.it/([a-z0-9]+)", t, re.I)
    if m:
        return m.group(1).lower()
    t = t.removeprefix("t3_")
    if _ID_RE.match(t):
        return t.lower()
    raise ReachError(BAD_INPUT, "target must be a reddit.com/.../comments/<id> link, a redd.it link or a post id")


def read(target: str, timeout: float, comments: int = 20) -> List[dict]:
    pid = post_id(target)
    data = _get(f"/comments/{pid}", {"limit": comments, "depth": 1, "sort": "top"}, timeout, f"post {pid}")
    if not isinstance(data, list) or not data:
        raise ReachError(NOT_FOUND, f"Reddit post {pid} not found")
    posts = (data[0].get("data", {}).get("children") or []) if isinstance(data[0], dict) else []
    if not posts:
        raise ReachError(NOT_FOUND, f"Reddit post {pid} not found")
    post = posts[0]["data"]
    lines = [post.get("selftext") or post.get("url") or ""]
    raw_comments = []
    for c in (data[1].get("data", {}).get("children") or []) if len(data) > 1 and isinstance(data[1], dict) else []:
        d = c.get("data") or {}
        if c.get("kind") == "t1" and d.get("body"):
            lines.append(f"\n@{d.get('author') or ''} ({d.get('score', 0)}): {d['body']}")
            raw_comments.append({"author": d.get("author"), "score": d.get("score"), "body": d.get("body"),
                                 "created_at": unix_to_iso(d.get("created_utc"))})
    item = _post_item(post, text="\n".join(lines).strip())
    item["raw"]["top_comments"] = raw_comments
    return [item]
