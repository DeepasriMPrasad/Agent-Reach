# -*- coding: utf-8 -*-
"""Reddit browser actions supplement public web search and reading.

Public posts and some comments can be available through an agent's existing
web tools without Reddit login. A blocked anonymous JSON endpoint does not
establish a site-wide login requirement. These actions use managed browser
sessions; request authentication only when the selected path requires it.

Backends, in order:
  api        Reddit's official OAuth API, when the user saved their own app keys.
  opencli    the managed browser session (free; the default route).
  firecrawl  Firecrawl's data providers, when the user saved a Firecrawl key.
             Paid per call, so it is only reached after the free routes fail.
A backend without its key reports NEED_SETUP and the next one is tried.
"""

from agent_reach.backends import firecrawl_reddit, reddit_api
from agent_reach.backends.opencli import opencli_call, opencli_items
from agent_reach.runtime.result import BAD_INPUT, UPSTREAM_BROKEN, ReachError

from .base import Action, Channel, Param

_REDDIT_LOGIN_HINT = (
    "Ask the user to log in to reddit.com in the Agent Reach dedicated browser. Never log in on their behalf."
)


def _reddit(args, timeout: float) -> list:
    items = opencli_items(opencli_call("reddit", list(args), timeout=timeout, login_hint=_REDDIT_LOGIN_HINT))
    if not items:
        raise ReachError(UPSTREAM_BROKEN, "OpenCLI finished but returned no items")
    return items


class RedditChannel(Channel):
    name = "reddit"
    description = "Reddit 帖子和评论"

    level = "optional"
    login_url = "https://www.reddit.com/login/"
    tools = ("opencli",)
    prereqs = ("node", "chrome")

    def setup_problems(self):
        from agent_reach.runtime.browser_binding import setup_problems

        return setup_problems(self.name)

    actions = (
        Action(
            "search",
            "Search public posts first; --backend opencli uses site search",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("api", "_api_search"), ("opencli", "_opencli_search"), ("firecrawl", "_firecrawl_search")),
            live_test={"query": "python", "limit": 2},
            public_web=("reddit.com/r/",),
        ),
        Action(
            "read",
            "Read public page text first; --backend opencli requests the post and top comments",
            (Param("target", "post link or id"),),
            (("api", "_api_read"), ("opencli", "_opencli_read"), ("firecrawl", "_firecrawl_read")),
            public_web=("reddit.com/r/", "redd.it/"),
        ),
        Action(
            "subreddit",
            "Posts in a subreddit (--sort hot, new, top or rising; default hot)",
            (
                Param("name", "subreddit name without r/, e.g. python"),
                Param("limit", "max posts", required=False, type=int, default=5),
                Param("sort", "hot, new, top or rising", required=False, default="hot"),
            ),
            (("api", "_api_subreddit"), ("opencli", "_opencli_subreddit"), ("firecrawl", "_firecrawl_subreddit")),
            live_test={"name": "python", "limit": 2},
        ),
    )

    def can_handle(self, url: str) -> bool:
        from agent_reach.utils.url import host_matches

        return host_matches(url, "reddit.com", "redd.it")

    def validate_params(self, action: str, params: dict) -> None:
        if action == "subreddit":
            params["sort"] = reddit_api.check_sort(params.get("sort") or "hot")

    # ── unified entry backends ──

    def _opencli_search(self, *, query: str, limit: int, timeout: float) -> list:
        return _reddit(["search", query, "--limit", str(limit)], timeout)[:limit]


    def _opencli_read(self, *, target: str, timeout: float) -> list:
        t = str(target).strip()
        if not (self.can_handle(t) or t.isalnum()):
            raise ReachError(BAD_INPUT, "target must be a reddit.com post link or post id")
        items = _reddit(["read", t, "--limit", "20"], timeout)
        post, comments = items[0], items[1:]
        # OpenCLI's read row carries no title or link: use the requested link and the text's first line.
        if not post.get("url") and self.can_handle(t):
            post["url"] = t
        if not post.get("title") and post.get("text"):
            post["title"] = post["text"].strip().split("\n", 1)[0][:300]
        if comments:
            lines = [post["text"] or ""] + [f"\n@{c['author'] or ''}: {c['text'] or ''}" for c in comments]
            post["text"] = "\n".join(lines).strip()
            post["raw"] = {"post": post["raw"], "comments": [c["raw"] for c in comments]}
        return [post]

    def _opencli_subreddit(self, *, name: str, limit: int, timeout: float, sort: str = "hot") -> list:
        return _reddit(["subreddit", name.removeprefix("r/"), "--sort", sort, "--limit", str(limit)], timeout)[:limit]

    # ── official Reddit API (the user's own app keys) ──

    def _api_search(self, *, query: str, limit: int, timeout: float) -> list:
        return reddit_api.search(query, limit, timeout)

    def _api_read(self, *, target: str, timeout: float) -> list:
        return reddit_api.read(target, timeout)

    def _api_subreddit(self, *, name: str, limit: int, timeout: float, sort: str = "hot") -> list:
        return reddit_api.subreddit(name, limit, timeout, sort)

    # ── Firecrawl data providers (the user's own key; billed per call) ──

    def _firecrawl_search(self, *, query: str, limit: int, timeout: float) -> list:
        return firecrawl_reddit.search(query, limit, timeout)

    def _firecrawl_read(self, *, target: str, timeout: float) -> list:
        return firecrawl_reddit.read(target, timeout)

    def _firecrawl_subreddit(self, *, name: str, limit: int, timeout: float, sort: str = "hot") -> list:
        return firecrawl_reddit.subreddit(name, limit, timeout, sort)
