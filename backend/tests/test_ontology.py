import pytest

from app.ontology import store
from app.ontology.validator import needs_approval, validate_plan

GOAL = {"permitted_effects": ["read_internal", "query_external"], "prohibited_effects": []}
STATE = {"face_searches": [7]}


def step(tool, **args):
    return {"tool": tool, "args": args}


def test_valid_plan_passes():
    plan = [step("tracking_snapshot", military_only=True), step("formation_analysis", kind="air"), step("social_search", query="osint")]
    assert validate_plan(GOAL, plan, STATE) == []


@pytest.mark.parametrize("plan, fragment", [
    ([], "empty"),
    ([step("rm_rf")], "Undefined tool"),
    ([step("formation_analysis", kind="air")], "tracking_snapshot must run first"),
    ([step("formation_analysis", kind="air"), step("tracking_snapshot", military_only=False)], "tracking_snapshot must run first"),
    ([step("tracking_snapshot", military_only=1)], "type bool"),
    ([step("tracking_snapshot", military_only=True), step("formation_analysis", kind="space")], "must be one of"),
    ([step("social_search")], "expected arguments"),
    ([step("social_search", query="x" * 301)], "at most"),
    ([step("face_search", search_id=7)], "not permitted"),
    ([step("web_search", query="x")] * 9, "at most 8"),
])
def test_invalid_plans_are_rejected(plan, fragment):
    assert any(fragment in e for e in validate_plan(GOAL, plan, STATE))


def test_prohibited_effect_beats_permitted():
    goal = {"permitted_effects": ["query_external"], "prohibited_effects": ["query_external"]}
    assert any("prohibited" in e for e in validate_plan(goal, [step("web_search", query="x")], STATE))


def test_face_search_must_belong_to_case():
    goal = {"permitted_effects": ["process_biometric"], "prohibited_effects": []}
    assert validate_plan(goal, [step("face_search", search_id=7)], STATE) == []
    assert any("no such face search" in e for e in validate_plan(goal, [step("face_search", search_id=8)], STATE))


def test_only_internal_reads_skip_approval():
    assert not needs_approval("graph_search")
    assert all(needs_approval(t) for t in ("social_search", "face_search", "index_site", "username_scan"))


def test_relation_needs_evidence_and_valid_types(case, client):
    ali, acme = store.add_entity(case, "Person", "Ali"), store.add_entity(case, "Organization", "Acme")
    ev = store.add_evidence(case, "note", "title", "content")
    assert store.add_relation(case, "works_for", ali, acme, ev)
    for args in [("works_for", acme, ali, ev), ("works_for", ali, acme, 9999), ("likes", ali, acme, ev), ("associated_with", ali, ali, ev)]:
        with pytest.raises(store.OntologyError):
            store.add_relation(case, *args)
    other = client.post("/api/cases", json={"title": "Other"}).json()["id"]
    with pytest.raises(store.OntologyError):
        store.add_relation(case, "works_for", ali, acme, store.add_evidence(other, "note", "b", "c"))


def test_same_evidence_is_stored_once(case):
    assert store.add_evidence(case, "web", "a", "content", "http://x") == store.add_evidence(case, "web", "b", "content", "http://x")
