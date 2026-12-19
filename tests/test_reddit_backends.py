# -*- coding: utf-8 -*-
"""Reddit's official-API and Firecrawl backends: parsing, errors and fallback order."""

from unittest.mock import Mock

import pytest

from agent_reach.backends import firecrawl_reddit, reddit_api
from agent_reach.channels.reddit import RedditChannel
from agent_reach.runtime.result import (
    BAD_INPUT,
    NEED_SETUP,
    NOT_FOUND,
    RATE_LIMITED,
    UPSTREAM_BROKEN,
    ReachError,
)

POST = {"kind": "t3", "data": {
    "id": "abc12", "title": "Hello", "permalink": "/r/python/comments/abc12/hello/", "author": "alice",
    "created_utc": 1797534354, "selftext": "body text", "is_self": True,
    "subreddit_name_prefixed": "r/python", "score": 42, "num_comments": 3}}
COMMENT = {"kind": "t1", "data": {"author": "bob", "score": 7, "body": "nice post", "created_utc": 1797534400}}


class _Resp:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


@pytest.fixture
def no_keys(monkeypatch, tmp_path):
    from agent_reach import config

    monkeypatch.setattr(config.Config, "CONFIG_FILE", tmp_path / "config.yaml")
    for var in ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "FIRECRAWL_API_KEY"):
        monkeypatch.delenv(var, raising=False)


# ── official API ──

@pytest.fixture
def api(monkeypatch):
    calls = []

    def fake(method, url, timeout, where, **kw):
        calls.append((url, kw.get("params")))
        if "/comments/" in url:
            return [{"data": {"children": [POST]}}, {"data": {"children": [COMMENT, {"kind": "more", "data": {}}]}}]
        return {"data": {"children": [POST, {"kind": "t5", "data": {}}]}}

    monkeypatch.setattr(reddit_api, "_token", lambda timeout, fresh=False: "tok")
    monkeypatch.setattr(reddit_api, "_request", fake)
    return calls


def test_api_search_maps_posts_only(api):
    items = reddit_api.search("q", 5, 10)
    assert len(items) == 1
    assert items[0]["title"] == "Hello" and items[0]["author"] == "alice"
    assert items[0]["url"] == "https://www.reddit.com/r/python/comments/abc12/hello/"
    assert items[0]["published_at"] == "2026-12-17T19:05:54Z" and items[0]["raw"]["score"] == 42


def test_api_subreddit_uses_sort_and_strips_prefix(api):
    reddit_api.subreddit("r/python", 2, 10, "new")
    assert api[-1][0] == "https://oauth.reddit.com/r/python/new"


def test_api_read_joins_top_comments(api):
    item = reddit_api.read("https://redd.it/abc12", 10)[0]
    assert item["text"] == "body text\n\n@bob (7): nice post"
    assert item["raw"]["top_comments"][0]["author"] == "bob"


@pytest.mark.parametrize("target,expected", [
    ("https://www.reddit.com/r/x/comments/1AbC2/title/", "1abc2"), ("t3_abc12", "abc12"), ("abc12", "abc12")])
def test_post_id_forms(target, expected):
    assert reddit_api.post_id(target) == expected


@pytest.mark.parametrize("bad", ["bad name!", "", "a"])
def test_bad_subreddit_and_sort_are_bad_input(bad):
    with pytest.raises(ReachError) as err:
        reddit_api.subreddit_name(bad)
    assert err.value.code == BAD_INPUT
    with pytest.raises(ReachError) as err:
        reddit_api.check_sort("sideways")
    assert err.value.code == BAD_INPUT


@pytest.mark.parametrize("status,text,code", [
    (401, "", NEED_SETUP), (429, "", RATE_LIMITED), (404, "", NOT_FOUND), (403, "forbidden", UPSTREAM_BROKEN),
    (403, "<html>You've been blocked by network security</html>", UPSTREAM_BROKEN)])
def test_api_http_errors(status, text, code):
    assert reddit_api._http_error(_Resp(status, text=text), "search").code == code


def test_api_without_keys_needs_setup_and_never_calls_out(no_keys, monkeypatch):
    import requests

    monkeypatch.setattr(requests, "request", Mock(side_effect=AssertionError("no network without keys")))
    with pytest.raises(ReachError) as err:
        reddit_api.search("q", 1, 5)
    assert err.value.code == NEED_SETUP and "configure reddit-client-id" in (err.value.hint or "")


# ── Firecrawl ──

def _firecrawl(monkeypatch, response):
    import requests

    post = Mock(return_value=response)
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(firecrawl_reddit, "_key", lambda: "fc-test")
    return post


def _ok(data):
    return _Resp(200, {"success": True, "data": {"alexandria": [{"provider": "scrapecreators", "data": data}]}})


FC_POST = {"id": "abc12", "author": "alice", "subreddit": "Python", "title": "Hello", "selftext": "body text",
           "score": 42, "num_comments": 3, "created_utc": 1797534354,
           "url": "https://www.reddit.com/r/Python/comments/abc12/hello/"}


def test_firecrawl_subreddit_sends_one_billed_call(monkeypatch):
    post = _firecrawl(monkeypatch, _ok({"success": True, "posts": [FC_POST, FC_POST, "junk"]}))
    items = firecrawl_reddit.subreddit("r/Python", 1, 20, "new")
    assert post.call_count == 1
    body = post.call_args.kwargs["json"]["alexandria"]
    assert body == {"provider": "scrapecreators", "capability": "reddit/subreddit-posts",
                    "options": {"subreddit": "Python", "sort": "new", "trim": True}}
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer fc-test"}
    assert len(items) == 1 and items[0]["title"] == "Hello" and items[0]["raw"]["subreddit"] == "r/Python"
    assert items[0]["url"].endswith("/comments/abc12/hello/") and items[0]["published_at"] == "2026-12-17T19:05:54Z"


def test_firecrawl_read_includes_comments(monkeypatch):
    post = _firecrawl(monkeypatch, _ok({"post": FC_POST, "comments": [
        {"author": "bob", "score": 7, "body": "nice post", "created_at_iso": "2026-12-17T19:06:40Z"}, {"author": "x"}]}))
    item = firecrawl_reddit.read("abc12", 20)[0]
    assert post.call_args.kwargs["json"]["alexandria"]["options"]["url"] == "https://www.reddit.com/comments/abc12/"
    assert item["text"] == "body text\n\n@bob (7): nice post" and len(item["raw"]["top_comments"]) == 1


@pytest.mark.parametrize("response,code", [
    (_Resp(401, {"error": "Unauthorized"}), NEED_SETUP),
    (_Resp(402, {"error": "Insufficient credits"}), UPSTREAM_BROKEN),
    (_Resp(429, {"error": "Rate limit"}), UPSTREAM_BROKEN),  # Firecrawl's limit must not cool down the Reddit channel
    (_Resp(200, {"success": True, "data": {"alexandria": [{"error": {"message": "provider failed"}}]}}), UPSTREAM_BROKEN),
    (_Resp(200, {"success": True, "data": {"alexandria": []}}), UPSTREAM_BROKEN),
    (_Resp(502, None), UPSTREAM_BROKEN)])
def test_firecrawl_errors(monkeypatch, response, code):
    _firecrawl(monkeypatch, response)
    with pytest.raises(ReachError) as err:
        firecrawl_reddit.search("q", 3, 20)
    assert err.value.code == code


def test_firecrawl_missing_post_is_not_found(monkeypatch):
    _firecrawl(monkeypatch, _ok({"post": {}, "comments": []}))
    with pytest.raises(ReachError) as err:
        firecrawl_reddit.read("abc12", 20)
    assert err.value.code == NOT_FOUND


def test_firecrawl_without_key_needs_setup(no_keys, monkeypatch):
    import requests

    monkeypatch.setattr(requests, "post", Mock(side_effect=AssertionError("no network without a key")))
    with pytest.raises(ReachError) as err:
        firecrawl_reddit.search("q", 1, 5)
    assert err.value.code == NEED_SETUP and "configure firecrawl-key" in (err.value.hint or "")


# ── channel wiring ──

def test_backend_order_keeps_paid_route_last():
    for action in RedditChannel.actions:
        assert [label for label, _ in action.backends] == ["api", "opencli", "firecrawl"], action.name


def test_subreddit_sort_is_validated_before_any_backend():
    from agent_reach.runtime.dispatch import validate_action

    _, clean = validate_action(RedditChannel(), "subreddit", {"name": "python"})
    assert clean["sort"] == "hot"
    with pytest.raises(ReachError) as err:
        validate_action(RedditChannel(), "subreddit", {"name": "python", "sort": "sideways"})
    assert err.value.code == BAD_INPUT


def test_configure_accepts_the_new_keys(monkeypatch, tmp_path):
    from agent_reach import config
    from agent_reach.runtime import manage

    monkeypatch.setattr(config.Config, "CONFIG_FILE", tmp_path / "config.yaml")
    for key in ("reddit-client-id", "reddit-client-secret", "firecrawl-key"):
        assert manage.configure(key, "value")["saved"] is True
    saved = config.Config(read_only=True).data
    assert set(saved) == {"reddit_client_id", "reddit_client_secret", "firecrawl_api_key"}


def test_opencli_read_fills_title_and_link(monkeypatch):
    from agent_reach.channels import reddit

    rows = [{"type": "POST", "author": "alice", "text": "The title\n\nbody"}, {"author": "bob", "text": "hi"}]
    monkeypatch.setattr(reddit, "opencli_call", Mock(return_value=rows))
    url = "https://www.reddit.com/r/python/comments/abc12/"
    item = RedditChannel()._opencli_read(target=url, timeout=5)[0]
    assert item["title"] == "The title" and item["url"] == url
