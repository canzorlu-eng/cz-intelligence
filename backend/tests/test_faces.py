import base64
from dataclasses import replace

import cv2
import httpx
import numpy as np
import pytest

from app import db, net
from app.faces import crawler, engine, index, providers, search
from app.social import monitor
from conftest import wait_for


def degrade(data: bytes) -> bytes:
    """A different copy of the same person: mirrored, smaller, darker, compressed."""
    img = cv2.convertScaleAbs(cv2.flip(engine.load(data), 1), alpha=0.8, beta=10)
    return cv2.imencode(".jpg", cv2.resize(img, None, fx=0.7, fy=0.7), [cv2.IMWRITE_JPEG_QUALITY, 60])[1].tobytes()


def do_search(client, case, data, **form):
    body = {"case_id": case, "basis": "self", "providers": "local", **form}
    return client.post("/api/faces/search", data=body, files=[("files", ("a.jpg", data, "image/jpeg"))])


def test_same_person_scores_high_and_others_low(people):
    scores = [[engine.to_score(float(engine.detect(degrade(a))[0].embedding @ f.embedding)) for _, f in people] for a, _ in people]
    for i, row in enumerate(scores):
        assert row[i] >= 80
        assert max(s for j, s in enumerate(row) if j != i) < 50


def test_search_finds_indexed_person_first(client, case, group_photo, people):
    added = client.post("/api/faces/index", files=[("files", ("g.jpg", group_photo, "image/jpeg"))], data={"source_url": "https://example.com/a"}).json()
    assert added["added"] >= 3
    assert client.post("/api/faces/index", files=[("files", ("g.jpg", group_photo, "image/jpeg"))]).json()["duplicates"] == 1
    res = do_search(client, case, degrade(people[0][0])).json()
    assert len(res["hits"]) == 1
    assert res["hits"][0]["score"] >= 80 and res["hits"][0]["domain"] == "example.com"
    hit = res["hits"][0]["id"]
    assert client.get(f"/api/faces/hits/{hit}/thumb").content[:2] == b"\xff\xd8"
    assert "example.com" in client.get(f"/api/faces/hits/{hit}/takedown").json()["text"]
    assert "example.com" in client.get(f"/api/faces/searches/{res['id']}/csv").text
    assert client.patch(f"/api/faces/hits/{hit}", json={"status": "hidden"}).status_code == 200
    # No person in the graph before confirmation; a relation with evidence after it
    assert client.get(f"/api/cases/{case}/graph").json()["entities"] == []
    assert client.post(f"/api/faces/hits/{hit}/confirm", json={"person": "Person A"}).status_code == 200
    graph = client.get(f"/api/cases/{case}/graph").json()
    assert {e["type"] for e in graph["entities"]} == {"Person", "Document"} and graph["relations"][0]["evidence_id"]
    assert client.get("/api/faces/searches", params={"case_id": case}).json()[0]["hits"] == 1
    assert client.delete(f"/api/faces/hits/{hit}/source").json()["removed"] == added["added"]
    assert client.get("/api/faces/options").json()["indexed"] == 0
    assert index.add_image(group_photo)["duplicate"] is True  # a crawl cannot bring it back
    assert index.add_image(group_photo, revive=True)["added"] == added["added"]  # the user may add it back
    db.rows("DELETE FROM images")
    assert client.get("/api/faces/searches", params={"case_id": case}).json()[0]["hits"] == 0


def test_detect_reports_each_face(client, group_photo):
    res = client.post("/api/faces/detect", files={"file": ("g.jpg", group_photo, "image/jpeg")}).json()
    assert len(res["faces"]) >= 5 and res["width"] > 0


@pytest.mark.parametrize("form, code", [
    ({"case_id": 999}, 404), ({"basis": "curiosity"}, 422), ({"basis": "legal"}, 400), ({"basis": "consent"}, 400), ({"providers": "yok"}, 400), ({"providers": "profiles"}, 400),
    ({"face_index": 5}, 422)])
def test_search_gates(client, case, people, form, code):
    assert do_search(client, case, people[0][0], **form).status_code == code


def test_bad_image_is_a_clear_error(client, case):
    assert do_search(client, case, b"resim degil").json() == {"detail": "Could not read the image"}


def test_huge_image_is_refused_before_decoding():
    import io

    from PIL import Image
    out = io.BytesIO()
    Image.new("1", (6000, 6000)).save(out, "PNG")
    with pytest.raises(engine.BadImage, match="megapixels"):
        engine.load(out.getvalue())


def test_minors_are_neither_searched_nor_indexed(client, case, people, monkeypatch):
    data, face = people[0]
    monkeypatch.setattr(engine, "detect", lambda _: [replace(face, age=20)])
    assert do_search(client, case, data).status_code == 422
    assert index.add_image(data) == {"added": 0, "minors": 1, "duplicate": False}
    assert db.one("SELECT count(*) AS n FROM faces")["n"] == 0


def test_different_people_in_one_search_are_refused(client, case, people):
    files = [("files", ("a.jpg", people[0][0], "image/jpeg")), ("files", ("b.jpg", people[1][0], "image/jpeg"))]
    res = client.post("/api/faces/search", data={"case_id": case, "basis": "self"}, files=files)
    assert res.status_code == 422 and "different people" in res.json()["detail"]


def test_optout_removes_and_blocks(client, case, group_photo, people):
    index.add_image(group_photo)
    sid = do_search(client, case, people[0][0]).json()["id"]
    before = db.one("SELECT count(*) AS n FROM faces")["n"]
    assert client.post("/api/faces/optout", files={"file": ("a.jpg", people[0][0], "image/jpeg")}).json()["removed"] == 1
    assert db.one("SELECT count(*) AS n FROM faces")["n"] == before - 1
    assert db.one("SELECT count(*) AS n FROM face_hits")["n"] == 0
    assert client.get(f"/api/faces/searches/{sid}").json()["active"] is False
    assert do_search(client, case, people[0][0]).status_code == 422
    assert index.add_image(people[0][0])["added"] == 0
    assert len(client.get("/api/faces/optout").json()) == 1
    assert do_search(client, case, people[1][0]).status_code == 200


def test_query_photo_is_purged_after_retention(client, case, people):
    sid = do_search(client, case, people[0][0]).json()["id"]
    assert search.purge() == 0
    db.rows("UPDATE face_searches SET created_at = now() - interval '49 hours'")
    assert search.purge() == 1
    assert client.get(f"/api/faces/searches/{sid}").json()["active"] is False
    with pytest.raises(search.SearchRefused):
        search.rerun_local(sid)


def test_face_alarm_only_for_self_or_consent(client, case, people, group_photo):
    body = {"case_id": case, "kind": "face", "name": "alert"}
    public = do_search(client, case, people[0][0], basis="public_figure", basis_note="well-known public figure").json()["id"]
    assert client.post("/api/monitors", json={**body, "search_id": public}).status_code == 403
    mine = do_search(client, case, people[0][0]).json()["id"]
    mid = client.post("/api/monitors", json={**body, "search_id": mine}).json()["id"]
    assert client.post(f"/api/monitors/{mid}/run").json()["new"] == 0
    index.add_image(group_photo, page_url="https://example.com/new")
    assert client.post(f"/api/monitors/{mid}/run").json()["new"] == 1
    assert client.get("/api/alerts").json()[0]["read"] is False


def test_facecheck_flow(monkeypatch):
    monkeypatch.setattr(providers, "settings", replace(providers.settings, facecheck_token="t"))
    monkeypatch.setattr(providers.time, "sleep", lambda _: None)
    item = {"guid": "g1", "score": 91, "url": "https://news.example/x", "base64": "data:image/webp;base64," + base64.b64encode(b"img").decode()}
    replies = iter([{"error": None, "id_search": "s1", "message": ""}, {"error": None, "output": None, "progress": 10}, {"error": None, "output": {"items": [item]}}])
    sent = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: sent.append(k) or httpx.Response(200, json=next(replies)))
    hit = providers.facecheck([b"x"])[0]
    assert (hit["score"], hit["thumb"], hit["category"], hit["meta"]) == (91.0, b"img", "news", {"test_mode": True})
    assert sent[1]["json"]["demo"] is True


def test_search4faces_flow_never_asks_for_hidden_profiles(monkeypatch):
    monkeypatch.setattr(providers, "settings", replace(providers.settings, search4faces_key="t"))
    profile = {"score": "94.70", "profile": "https://vk.com/id1", "photo": "p", "source": "https://x/y.jpg", "age": 35, "first_name": "A", "last_name": "B", "city": "C", "country": "D"}
    replies = iter([{"result": {"image": "i", "faces": [{"x": 1}]}}, {"result": {"profiles": [profile]}}])
    sent = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: sent.append(k["json"]) or httpx.Response(200, json=next(replies)))
    hit = providers.search4faces(b"x")[0]
    assert (hit["score"], hit["title"], hit["meta"]["city"]) == (94.7, "A B", "C")
    assert sent[1]["params"]["hidden"] is False


def test_missing_keys_become_warnings_not_crashes(client, case, people):
    res = do_search(client, case, people[0][0], providers="local,facecheck,search4faces").json()
    assert len(res["warnings"]) == 2 and "FACECHECK_API_TOKEN" in res["warnings"][0]


def test_profile_match_compares_avatars(client, case, people, monkeypatch):
    make = lambda n: {"network": "github", "handle": n, "name": n, "url": f"https://github.com/{n}", "avatar": f"https://cdn/{n}.jpg", "bio": ""}
    photos = {"https://cdn/right.jpg": degrade(people[0][0]), "https://cdn/wrong.jpg": people[1][0]}
    monkeypatch.setattr(search.people, "search", lambda _: ([make("right"), make("wrong"), {**make("none"), "avatar": None}], ["web: down"]))
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(200, content=photos[u]))
    res = do_search(client, case, people[0][0], providers="profiles", name="Person").json()
    assert [h["title"] for h in res["hits"]] == ["right"]
    assert "web: down" in res["warnings"]


def site(pages: dict, monkeypatch):
    def reply(method, url, **_):
        found = pages.get(url)
        if found is None:
            return httpx.Response(404)
        kind = "text/plain" if url.endswith(".txt") else "image/jpeg" if isinstance(found, bytes) else "text/html"
        return httpx.Response(200, headers={"content-type": kind}, content=found)
    monkeypatch.setattr(net, "request", reply)
    monkeypatch.setattr(net, "public_ip", lambda *_: "8.8.8.8")
    monkeypatch.setattr(crawler, "DELAY_S", 0)


def test_crawler_follows_site_and_respects_robots(client, case, people, monkeypatch):
    site({"https://s.example/robots.txt": "User-agent: *\nDisallow: /private",
          "https://s.example/": '<title>Home</title><img src="/a.jpg"><a href="/two">2</a><a href="/private/x">g</a><a href="https://other.example/">b</a>',
          "https://s.example/two": '<img src="/b.jpg"><img src="/private/c.jpg">',
          "https://s.example/a.jpg": people[0][0], "https://s.example/b.jpg": people[1][0], "https://s.example/private/c.jpg": people[2][0]}, monkeypatch)
    client.post("/api/faces/crawl", json={"case_id": case, "url": "https://s.example/", "max_pages": 10})
    job = wait_for(lambda: next((j for j in client.get("/api/faces/crawl", params={"case_id": case}).json() if j["status"] in ("done", "failed")), None), 60)
    assert (job["status"], job["pages"], job["faces"]) == ("done", 2, 2)


def test_crawler_refuses_social_blocked_and_broken_sites(client, case, monkeypatch):
    assert client.post("/api/faces/crawl", json={"case_id": case, "url": "https://www.instagram.com/x"}).status_code == 400
    site({"https://k.example/robots.txt": "User-agent: *\nDisallow: /"}, monkeypatch)
    with pytest.raises(crawler.CrawlError):
        crawler.crawl("https://k.example/", 5)
    site({}, monkeypatch)
    with pytest.raises(crawler.CrawlError):
        crawler.crawl("https://yok.example/", 5)


def test_score_is_monotonic():
    values = [engine.to_score(c) for c in np.linspace(-1, 1, 50)]
    assert values == sorted(values) and values[0] == 0 and values[-1] == 100


def test_monitor_error_is_recorded(client, case, monkeypatch):
    mid = client.post("/api/monitors", json={"case_id": case, "kind": "keyword", "name": "k", "query": "osint", "networks": ["bluesky"]}).json()["id"]
    monkeypatch.setattr(net, "request", lambda *a, **k: httpx.Response(500, request=httpx.Request("GET", "https://x")))
    monitor.run_due()
    row = client.get("/api/monitors").json()[0]
    assert row["id"] == mid and row["last_error"] and row["last_run"]
