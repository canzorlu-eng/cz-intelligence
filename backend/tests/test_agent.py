import pytest

from app import db
from app.agent import llm, runner, tools
from conftest import wait_for

GOAL = {"objective": "o", "target": "t", "permitted_effects": ["read_internal", "query_external"], "prohibited_effects": []}


def script(monkeypatch, *replies):
    """Returns LLM replies in order and records the data sent."""
    queue, seen = list(replies), []

    def fake(rules, data, name, schema, fast=False):
        seen.append(data)
        item = queue.pop(0)
        return item(data) if callable(item) else item
    monkeypatch.setattr(llm, "structured", fake)
    return seen


def start(client, case, text="research osint"):
    return client.post("/api/agent/runs", json={"case_id": case, "request": text}).json()["id"]


def reach(client, run, *states):
    return wait_for(lambda: (r := client.get(f"/api/agent/runs/{run}").json())["status"] in states and r)


def test_external_step_waits_for_approval_then_answers_with_evidence(client, case, monkeypatch):
    def answer(data):
        ev = next(e["id"] for e in data["evidence"] if e["source"] == "web")
        rel = {"type": "works_for", "src_type": "Person", "src_name": "Ali", "dst_type": "Organization", "dst_name": "Acme", "evidence_id": ev}
        return {"answer": f"Ali works at Acme [E{ev}] and invented [E9999]", "relations": [rel, {**rel, "evidence_id": 9999}, {**rel, "type": "owns_account"}]}
    script(monkeypatch, {"goal": GOAL, "steps": [{"tool": "graph_search", "reason": "r", "args": {"text": ""}}, {"tool": "web_search", "reason": "r", "args": {"query": "ali"}}]}, answer)
    monkeypatch.setitem(tools.RUN, "web_search", lambda case_id, query: [("web", "Ali", "Ali works at Acme", "https://x/1")])
    run = start(client, case)
    waiting = reach(client, run, "awaiting_approval")
    assert [s["needs_approval"] for s in waiting["steps"]] == [False, True]
    assert db.one("SELECT count(*) AS n FROM evidence")["n"] == 0
    assert client.post(f"/api/agent/runs/{run}/approve", json={"steps": [1]}).status_code == 200
    done = reach(client, run, "done", "failed")
    assert done["status"] == "done" and "[no evidence]" in done["answer"] and "9999" not in done["answer"]
    assert len(done["proposals"]) == 1
    assert client.get(f"/api/cases/{case}/graph").json()["relations"] == []
    assert client.post(f"/api/agent/runs/{run}/proposals/0/accept").status_code == 200
    assert client.get(f"/api/cases/{case}/graph").json()["relations"][0]["type"] == "works_for"
    assert client.post(f"/api/agent/runs/{run}/approve", json={"steps": [1]}).status_code == 409
    assert client.post(f"/api/agent/runs/{run}/proposals/5/accept").status_code == 400


def test_unapproved_step_never_runs(client, case, monkeypatch):
    script(monkeypatch, {"goal": GOAL, "steps": [{"tool": "web_search", "reason": "r", "args": {"query": "a"}}]})
    monkeypatch.setitem(tools.RUN, "web_search", lambda **_: pytest.fail("ran without approval"))
    run = start(client, case)
    reach(client, run, "awaiting_approval")
    client.post(f"/api/agent/runs/{run}/approve", json={"steps": []})
    assert reach(client, run, "failed")["steps"][0]["status"] == "skipped"


def test_invalid_plan_gets_one_repair_then_rejection(client, case, monkeypatch):
    bad = {"goal": GOAL, "steps": [{"tool": "formation_analysis", "reason": "r", "args": {"kind": "air"}}]}
    seen = script(monkeypatch, bad, bad)
    res = reach(client, start(client, case), "rejected")
    assert "tracking_snapshot" in res["violations"][0] and seen[1]["violations"]


def test_repaired_internal_plan_runs_without_approval(client, case, monkeypatch):
    bad = {"goal": GOAL, "steps": [{"tool": "formation_analysis", "reason": "r", "args": {"kind": "air"}}]}
    good = {"goal": GOAL, "steps": [{"tool": "tracking_snapshot", "reason": "r", "args": {"military_only": False}}, *bad["steps"]]}
    script(monkeypatch, bad, good, {"answer": "empty", "relations": []})
    res = reach(client, start(client, case), "done", "failed")
    assert res["status"] == "done" and all(s["status"] == "done" for s in res["steps"])


def test_refusal_and_failures_are_reported(client, case, monkeypatch):
    script(monkeypatch, {"goal": {**GOAL, "objective": "Not possible"}, "steps": []})
    assert reach(client, start(client, case), "rejected")["error"] == "Not possible"
    monkeypatch.setattr(llm, "structured", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("invalid key")))
    assert reach(client, start(client, case), "failed")["error"] == "invalid key"


def test_failed_step_blocks_dependents_but_not_run(case, monkeypatch):
    monkeypatch.setitem(tools.RUN, "tracking_snapshot", lambda *a, **k: 1 / 0)
    steps = [{"tool": t, "args": a, "needs_approval": False} for t, a in (("tracking_snapshot", {"military_only": True}), ("formation_analysis", {"kind": "air"}), ("graph_search", {"text": "%"}))]
    run = db.one("INSERT INTO agent_runs (case_id, request, goal, steps) VALUES (%s,'x','{}',%s) RETURNING id", (case, db.js(steps)))["id"]
    script(monkeypatch, {"answer": "a", "relations": []})
    runner.execute(run, [])
    assert [s["status"] for s in db.one("SELECT steps FROM agent_runs WHERE id = %s", (run,))["steps"]] == ["failed", "skipped", "done"]


def test_tools_turn_results_into_evidence(case, monkeypatch):
    monkeypatch.setattr(tools.sources, "search", lambda *a, **k: ([{"network": "bluesky", "author": "a", "text": "t", "url": "u", "published_at": None}], {"news": "503"}))
    assert [i[0] for i in tools.social_search(case, "q")] == ["bluesky", "system"]
    monkeypatch.setattr(tools.sources, "searx", lambda *a: [{"title": "b", "content": "<b>c</b>", "url": "u"}])
    assert tools.web_search(case, "q") == [("web", "b", "c", "u")]
    monkeypatch.setattr(tools.people, "search", lambda n: ([{"network": "github", "name": "n", "handle": "h", "bio": "", "url": "u"}], []))
    assert tools.profile_search(case, "n")[0][2] == "no bio"
    monkeypatch.setattr(tools.people, "scan_username", lambda u: {"checked": 3, "unreachable": 1, "found": [{"site": "s", "category": "c", "url": "u"}]})
    assert "1 unreachable" in tools.username_scan(case, "u")[0][2]
    monkeypatch.setattr(tools, "start_crawl", lambda *a: 4)
    assert "#4" in tools.index_site(case, "https://x")[0][1]
    monkeypatch.setattr(tools.face_search, "rerun_local", lambda s: [])
    assert "No match" in tools.run_face_search(case, 1)[0][1]
    assert set(tools.RUN) == set(runner.TOOLS)


def test_case_workflow(client, case, monkeypatch):
    ev = client.post(f"/api/cases/{case}/notes", json={"title": "Note", "content": "Body"}).json()["evidence_id"]
    a, b = (client.post(f"/api/cases/{case}/entities", json={"type": t, "name": n}).json()["id"] for t, n in (("Person", "Ali"), ("Location", "Izmir")))
    assert client.post(f"/api/cases/{case}/entities", json={"type": "Alien", "name": "x"}).status_code == 400
    assert client.post(f"/api/cases/{case}/relations", json={"type": "located_in", "src": a, "dst": b, "evidence_id": ev}).status_code == 200
    assert client.get(f"/api/cases/{case}").json()["timeline"][0]["title"] == "Note"
    monkeypatch.setattr(llm, "text", lambda rules, data: f"{len(data['evidence'])} evidence, {len(data['relations'])} relations")
    assert client.post(f"/api/cases/{case}/report").json()["report"] == "1 evidence, 1 relations"
    client.delete(f"/api/cases/{case}/entities/{b}")
    assert client.get(f"/api/cases/{case}/graph").json()["relations"] == []
    client.patch(f"/api/cases/{case}", json={"status": "closed"})
    assert client.get("/api/cases").json()[0]["status"] == "closed"
    assert client.delete(f"/api/cases/{case}").status_code == 200
    assert client.get(f"/api/cases/{case}").status_code == 404
    assert client.get("/api/audit").json()[0]["action"] == "case_delete"
    client.post("/api/logout")
    assert client.get("/api/cases").status_code == 401


class FakeResponses:
    def __init__(self, status="completed", text="{}"):
        self.reply = type("R", (), {"status": status, "output_text": text})
        self.sent = {}

    def create(self, **kwargs):
        self.sent = kwargs
        return self.reply


def test_llm_wrapper(monkeypatch):
    def use(fake):
        monkeypatch.setattr(llm, "_client", lambda: type("C", (), {"responses": fake}))
        return fake
    fake = use(FakeResponses(text='{"a": 1}'))
    assert llm.structured("r", {"x": 1}, "n", {}, fast=True) == {"a": 1}
    assert fake.sent["store"] is False and fake.sent["model"] == llm.settings.fast_model
    assert llm.text("r", "plain") == '{"a": 1}'
    for bad in (FakeResponses(status="incomplete"), FakeResponses(text="{broken")):
        use(bad)
        with pytest.raises(llm.LLMError):
            llm.structured("r", {}, "n", {})
