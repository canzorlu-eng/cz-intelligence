import httpx
import pytest

from app import net
from app.agent import llm
from app.social import people, sources
from app.social.query import parse

NOW = "2026-12-23T17:00:00Z"
BSKY = {"posts": [
    {"uri": "at://d/app.bsky.feed.post/1", "author": {"handle": "ali.bsky.social"}, "record": {"text": "Yeni OSINT aracı #Osint", "createdAt": NOW}, "likeCount": 5},
    {"uri": "at://d/app.bsky.feed.post/2", "author": {"handle": "gizli.bsky.social", "labels": [{"val": "!no-unauthenticated"}]}, "record": {"text": "osint", "createdAt": NOW}},
    {"uri": "at://d/app.bsky.feed.post/3", "author": {"handle": "veli.bsky.social"}, "record": {"text": "osint reklam", "createdAt": NOW}}]}
MASTO = [{"url": "https://m/1", "account": {"acct": "x"}, "content": "<p>osint &amp; veri</p>", "created_at": NOW, "favourites_count": 1, "reblogs_count": 2, "replies_count": 3}]
HN = {"hits": [{"objectID": "9", "author": "h", "comment_text": "about <i>osint</i>", "created_at": NOW}]}
RSS = b"<rss><channel><item><title>OSINT haberi</title><link>https://n/1</link><source>Gazete</source><pubDate>Wed, 23 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"
TG = '<div class="tgme_widget_message" data-post="kanal/5"><div class="tgme_widget_message_text">osint notu</div><time datetime="2026-12-23T10:00:00+00:00"></time></div>'


@pytest.fixture
def web(monkeypatch):
    def reply(method, url, **_):
        for key, value in {"searchPosts": BSKY, "timelines/tag": MASTO, "hn.algolia": HN, "trends/tags": [{"name": "a", "url": "u", "history": [{"uses": "3"}, {"uses": "4"}]}]}.items():
            if key in url:
                return httpx.Response(200, json=value, request=httpx.Request(method, url))
        body = RSS if "news.google" in url else TG
        return httpx.Response(200, content=body, request=httpx.Request(method, url))
    monkeypatch.setattr(net, "request", reply)
    monkeypatch.setattr(sources, "searx", lambda q, *a, **k: [{"url": "https://www.instagram.com/p/1", "title": "Ali", "content": "özet"}, {"url": "https://bad.example/instagram.com", "title": "x"}])


@pytest.mark.parametrize("raw, text, ok", [
    ("elma armut", "Armut ve ELMA", True), ("elma armut", "elma", False), ('"kırmızı elma"', "elma kırmızı", False), ('"kırmızı elma"', "bir Kırmızı Elma", True),
    ("elma OR -armut muz", "elma", False), ("istanbul", "İSTANBUL", True), ("ışık", "IŞIK", True), ('("elma" OR "armut") AND (muz OR "erik")', "armut erik", True), ('(elma OR armut) AND muz', "elma", False),
    ("elma -armut", "elma armut", False), ("elma OR armut", "armut", True), ("elma OR armut muz", "armut", False), ('elma -"çok eski"', "elma eski", True)])
def test_query_syntax(raw, text, ok):
    assert parse(raw).matches(text) is ok


def test_query_with_only_exclusions_is_rejected(client):
    assert client.post("/api/social/search", json={"query": "-elma", "networks": ["bluesky"]}).status_code == 400


def test_search_merges_sources_labels_and_summarizes(client, case, web, monkeypatch):
    monkeypatch.setattr(llm, "structured", lambda rules, data, *a, **k: {"labels": [{"id": d["id"], "sentiment": "positive"} for d in data] + [{"id": 99999, "sentiment": "negative"}]})
    nets = ["bluesky", "mastodon", "hackernews", "news", "telegram", "instagram"]
    res = client.post("/api/social/search", json={"query": "osint -reklam", "networks": nets, "channels": ["kanal"]}).json()
    assert res["errors"] == {}
    assert sorted(p["network"] for p in res["posts"]) == sorted(nets)
    assert not any("gizli" in p["author"] for p in res["posts"])
    assert res["stats"]["by_sentiment"] == [["positive", 6]] and res["stats"]["top_hashtags"] == [["osint", 1]]
    ids = [p["id"] for p in res["posts"]]
    assert "Gazete" in client.post("/api/social/csv", json={"ids": ids}).text
    assert client.post("/api/social/pin", json={"case_id": case, "post_id": ids[0]}).status_code == 200
    assert len(client.get(f"/api/cases/{case}/graph").json()["relations"]) == 1


def test_failing_source_and_llm_do_not_hide_other_results(client, monkeypatch):
    def reply(method, url, **_):
        ok = "searchPosts" in url
        return httpx.Response(200 if ok else 503, json=BSKY if ok else {}, request=httpx.Request(method, url))
    monkeypatch.setattr(net, "request", reply)
    monkeypatch.setattr(llm, "structured", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("down")))
    res = client.post("/api/social/search", json={"query": "osint", "networks": ["bluesky", "hackernews"]}).json()
    assert len(res["posts"]) == 2 and set(res["errors"]) == {"hackernews", "sentiment"}


def test_keyword_monitor_alerts_only_for_new_posts(client, case, web):
    mid = client.post("/api/monitors", json={"case_id": case, "kind": "keyword", "name": "k", "query": "osint", "networks": ["bluesky"]}).json()["id"]
    client.post(f"/api/monitors/{mid}/run")
    assert client.get("/api/monitors").json()[0]["unread"] == 0
    BSKY["posts"].append({"uri": "at://d/app.bsky.feed.post/4", "author": {"handle": "yeni"}, "record": {"text": "osint yeni", "createdAt": NOW}})
    try:
        assert client.post(f"/api/monitors/{mid}/run").json()["new"] == 1
        assert client.post(f"/api/monitors/{mid}/run").json()["new"] == 0
    finally:
        BSKY["posts"].pop()
    assert client.get("/api/monitors").json()[0]["unread"] == 1
    client.post("/api/alerts/read")
    assert client.get("/api/monitors").json()[0]["unread"] == 0
    client.delete(f"/api/monitors/{mid}")
    assert client.get("/api/monitors").json() == []


def test_trends_and_networks(client, web):
    assert client.get("/api/social/trends").json() == [{"tag": "a", "url": "u", "uses": 7}]
    assert "telegram" in client.get("/api/social/networks").json()["direct"]


def test_telegram_channel_name_is_validated():
    with pytest.raises(ValueError):
        sources.telegram("../../x", parse("a"), 5)


def test_people_search_reads_all_networks(client, monkeypatch):
    data = {"searchActors": {"actors": [{"handle": "a.b", "displayName": "A", "avatar": "https://i/a"}]},
            "api/v2/search": {"accounts": [{"acct": "m", "display_name": "M", "url": "https://m/m", "avatar": "https://i/m", "note": "<p>x</p>"}]},
            "search/users": {"items": [{"login": "g", "html_url": "https://github.com/g", "avatar_url": "https://i/g"}]}}
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(200, json=next(v for key, v in data.items() if key in u), request=httpx.Request(m, u)))
    monkeypatch.setattr(people, "searx", lambda *a: [{"url": "https://www.linkedin.com/in/ali-x/", "title": "Ali X", "thumbnail": "https://i/l"}, {"url": "https://unrelated.example/"}])
    res = client.post("/api/people/search", json={"name": "Ali"}).json()
    assert [p["network"] for p in res["profiles"]] == ["bluesky", "mastodon", "github", "linkedin"] and res["errors"] == []


def test_username_scan_separates_missing_from_unreachable(client, monkeypatch):
    make = lambda n: {"name": n, "uri_check": f"https://{n}/{{account}}", "e_code": 200, "e_string": "profil", "m_string": "yok", "m_code": 404, "cat": "social"}
    monkeypatch.setattr(people, "wmn_sites", lambda: tuple(make(n) for n in ("var", "yok", "tuzak", "down")))

    def reply(method, url, **_):
        if "down" in url:
            raise httpx.ConnectError("x")
        return httpx.Response(404 if "//yok" in url else 200, text="profil yok" if "tuzak" in url else "profil")
    monkeypatch.setattr(net, "request", reply)
    res = client.post("/api/people/username", json={"username": "ali_99"}).json()
    assert res == {"username": "ali_99", "checked": 4, "unreachable": 1, "found": [{"site": "var", "category": "social", "url": "https://var/ali_99"}]}
    assert client.post("/api/people/username", json={"username": "a/b"}).status_code == 422


def test_sensitive_site_categories_are_never_scanned(monkeypatch):
    people.wmn_sites.cache_clear()
    sites = [{"name": c, "cat": c} for c in ("social", "dating", "xx NSFW xx", "health", "political")]
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(200, json={"sites": sites}, request=httpx.Request(m, u)))
    assert [s["name"] for s in people.wmn_sites()] == ["social"]
    people.wmn_sites.cache_clear()


def test_or_query_asks_each_alternative(client, monkeypatch):
    asked = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: asked.append(k["params"]["q"]) or httpx.Response(200, json={"posts": []}, request=httpx.Request(m, u)))
    sources.search("elma OR armut taze", ["bluesky"])
    assert asked == ["elma taze", "armut taze"]


def test_failed_first_run_does_not_flood_alerts_later(client, case, web, monkeypatch):
    mid = client.post("/api/monitors", json={"case_id": case, "kind": "keyword", "name": "k", "query": "osint", "networks": ["bluesky"]}).json()["id"]
    working = net.request
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(500, request=httpx.Request(m, u)))
    client.post(f"/api/monitors/{mid}/run")
    monkeypatch.setattr(net, "request", working)
    client.post(f"/api/monitors/{mid}/run")
    row = client.get("/api/monitors").json()[0]
    assert row["last_error"] is None and row["unread"] == 0
