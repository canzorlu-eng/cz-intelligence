from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import db, net
from app.agent import llm
from app.tracking import feeds, formation, geo, predict, service

T0 = datetime.now(timezone.utc) - timedelta(minutes=60)


def fly(minutes, speed=480, course=90.0, rate=0.0, lat=39.0, lon=30.0, every=1):
    """Synthetic track with constant speed and turn rate."""
    track = []
    for m in range(minutes + 1):
        if m % every == 0:
            track.append({"ts": T0 + timedelta(minutes=m), "lat": lat, "lon": lon, "alt": 30000, "speed": speed, "course": course % 360})
        course += rate
        lat, lon = geo.move(lat, lon, course, speed / 60)
    return track


def test_geo_matches_known_distance():
    assert geo.distance(41.26, 28.74, 40.13, 32.99) == pytest.approx(204, abs=5)   # Istanbul to Ankara
    assert geo.distance(39, 30, *geo.move(39, 30, 45, 100)) == pytest.approx(100, rel=1e-6)
    assert geo.move(0, 179.9, 90, 60)[1] < -178
    assert geo.angle(350, 10) == 20 and geo.turn(350, 10) == 20 and geo.turn(10, 350) == -20


def test_straight_flight_is_predicted_exactly():
    track = fly(60)
    path = predict.project("air", track[:31], 30)
    assert geo.distance(path[-1]["lat"], path[-1]["lon"], track[60]["lat"], track[60]["lon"]) < 2
    assert [p["radius_nm"] for p in path] == sorted(p["radius_nm"] for p in path)


def test_turn_bends_prediction_then_fades():
    path = predict.project("air", fly(5, rate=20), 30)
    flat = predict.project("air", [*fly(5, rate=20)[-1:]], 30)
    assert geo.distance(path[-1]["lat"], path[-1]["lon"], flat[-1]["lat"], flat[-1]["lon"]) > 20
    late = [geo.distance(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(path[20:], path[21:])]
    assert late == pytest.approx([8] * len(late), rel=0.01)


def test_no_prediction_for_stationary_or_unknown():
    assert predict.project("air", [], 10) == []
    assert predict.project("sea", [{**fly(1)[0], "speed": 0}], 10) == []
    assert predict.project("sea", [{**fly(1)[0], "course": None}], 10) == []


def test_backtest_measures_error_and_drives_the_cone():
    straight, turning = predict.backtest("air", fly(60)), predict.backtest("air", fly(60, rate=6))
    assert straight[0]["minutes"] == 5 and straight[0]["median_nm"] < 0.5 < turning[0]["median_nm"]
    cone = predict.calibrate(predict.project("air", fly(60, rate=6), 30), turning)
    assert cone[4]["radius_nm"] == turning[0]["p80_nm"]


def test_backtest_skips_gaps():
    assert predict.backtest("air", fly(60, every=10)) == []


def craft(ident, lat, lon, **kw):
    return {"ident": ident, "name": ident, "model": "F16", "military": True, "lat": lat, "lon": lon, "alt": 25000, "speed": 400, "course": 90, **kw}


def history(*tracks):
    return {n: {i: (p["lat"], p["lon"]) for i, p in enumerate(t)} for n, t in tracks}


def test_formation_found_and_unrelated_excluded():
    a, b = fly(15), fly(15, lat=39.02)
    items = [craft("a", 39, 34), craft("b", 39.02, 34), craft("opposite", 39.01, 34, course=270), craft("far", 42, 34), craft("high", 39.01, 34, alt=40000)]
    groups = formation.find("air", items, history(("a", a), ("b", b)))
    assert len(groups) == 1 and {m["ident"] for m in groups[0]["members"]} == {"a", "b"}
    assert groups[0]["score"] > 90 and groups[0]["military"] == 2


def test_crossing_paths_without_history_score_lower_than_threshold():
    assert formation.find("air", [craft("a", 39, 34), craft("b", 39.08, 34, course=100, speed=420)], {}) == []
    assert formation.find("air", [craft("a", 39, 34)], {}) == []


def test_three_aircraft_merge_into_one_group():
    items = [craft("a", 39, 34), craft("b", 39.03, 34), craft("c", 39.06, 34)]
    hist = history(*[(n, fly(15, lat=39 + i * 0.03)) for i, n in enumerate("abc")])
    assert [g["size"] for g in formation.find("air", items, hist)] == [3]


AIR = {"ac": [{"hex": "4ba9e2", "flight": "THY1  ", "t": "A333", "alt_baro": 35000, "gs": 441.9, "track": 163, "squawk": "7700", "lat": 39.1, "lon": 35.2, "seen_pos": 2},
              {"hex": "ae098e", "r": "98-26818", "t": "H60", "dbFlags": 1, "alt_baro": "ground", "gs": 0, "lat": 61, "lon": -149}, {"hex": "noposition"}]}


def test_feeds_store_and_service_reads(client, monkeypatch):
    stamp = int(datetime.now(timezone.utc).timestamp() * 1000)
    sea = {"features": [{"geometry": {"coordinates": [20.1, 57.8]}, "properties": {"mmsi": 5, "sog": 11.4, "cog": 360.0, "timestampExternal": stamp}},
                        {"geometry": {"coordinates": [20.1, 57.8]}, "properties": {"mmsi": 6, "sog": 1, "cog": 5, "timestampExternal": 0}}]}
    data = {"adsb": AIR, "locations": sea, "vessels": [{"mmsi": 5, "name": "SHIP", "shipType": 35, "destination": "RIGA"}]}
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(200, json=next(v for key, v in data.items() if key in u), request=httpx.Request(m, u)))
    feeds._refresh_vessels()
    feeds._guard("adsb.lol", feeds.poll_air)
    assert feeds.poll_sea() == 1
    live = client.get("/api/tracking/live").json()
    assert {i["ident"]: (i["name"], i["military"]) for i in live["items"]} == {"4ba9e2": ("THY1", False), "ae098e": ("98-26818", True), "5": ("SHIP", True)}
    assert live["feeds"]["adsb.lol"]["error"] is None
    assert len(client.get("/api/tracking/live", params={"military": True, "kind": "sea"}).json()["items"]) == 1
    detail = client.get("/api/tracking/craft/air/4ba9e2").json()
    assert len(detail["track"]) == 1 and len(detail["prediction"]) == 30
    assert client.get("/api/tracking/craft/air/yok").status_code == 404
    snap = service.snapshot()
    assert snap["emergencies"][0]["meaning"] == "general emergency" and snap["military_types"] == [("H60", 1)]
    assert client.get("/api/tracking/formations").json() == []
    monkeypatch.setattr(llm, "text", lambda rules, d: f"{d['snapshot']['air']} aircraft")
    assert client.post("/api/tracking/brief").json()["text"] == "2 aircraft"
    db.rows("UPDATE craft SET seen_at = now() - interval '4 days'")
    feeds.purge()
    assert db.one("SELECT count(*) AS n FROM craft")["n"] == 0


def test_feed_failure_is_visible_not_fatal(client, monkeypatch):
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(500, request=httpx.Request(m, u)))
    feeds._guard("adsb.lol", feeds.poll_air)
    assert "500" in feeds.status["adsb.lol"]["error"]


def test_tracks_are_throttled(client):
    now = datetime.now(timezone.utc)
    for s in (100, 90, 40):
        feeds.store([feeds._row("air", "x", 39, 35, now - timedelta(seconds=s), speed=300)])
    assert db.one("SELECT count(*) AS n FROM tracks")["n"] == 2


def test_open_waters_snapshot_and_stream(client, monkeypatch):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    props = {"mmsi": 271, "name": "FERRY", "type": 35, "seen": now, "source": "aishub", "destination": "TR IST"}
    snapshot = {"features": [{"geometry": {"coordinates": [29.0, 41.0]}, "properties": props}, {"geometry": None, "properties": {"mmsi": 1}}]}
    asked = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: asked.append(k) or httpx.Response(200, json=snapshot, request=httpx.Request(m, u)))
    assert feeds.poll_open_waters() == 1
    assert ("bbox", "35.0,25.5,42.5,37.5") in asked[0]["params"] and asked[0]["headers"] == {}
    event = {"type": "event", "msg_type": "PositionReport", "mmsi": 271, "lat": 41.1, "lon": 29.1, "source": "udp:1", "message": {"Sog": 12.5, "Cog": 360}}
    feeds.store([feeds.parse_event(event)])
    ship = service.live("sea")[0]
    # A stream position updates the ship but keeps the name and type from the snapshot
    assert (ship["name"], ship["military"], ship["lat"], ship["speed"], ship["course"], ship["source"]) == ("FERRY", True, 41.1, 12.5, None, "udp:1")
    assert feeds.parse_event({"type": "welcome"}) is None
    assert feeds.parse_event({**event, "msg_type": "ShipStaticData"}) is None
    with pytest.raises(ConnectionError, match="bbox"):
        feeds.parse_event({"type": "error", "error": "bbox not allowed for this key"})


def test_default_sea_area_fits_the_anonymous_limit():
    assert sum((b[2] - b[0]) * (b[3] - b[1]) for b in feeds.settings.sea_areas) <= 100


def test_docked_vessel_has_no_predicted_route(client):
    now = datetime.now(timezone.utc)
    feeds.store([feeds._row("sea", "9", 57, 20, now - timedelta(minutes=10), speed=12, course=90)])
    assert service.detail("sea", "9", 10)["prediction"]
    feeds.store([feeds._row("sea", "9", 57, 20.1, now, speed=0, course=90)])
    assert service.detail("sea", "9", 10)["prediction"] == []


def test_one_failing_area_keeps_the_rest(client, monkeypatch):
    monkeypatch.setattr(net, "request", lambda m, u, **k: httpx.Response(429 if "point" in u else 200, json=AIR, request=httpx.Request(m, u)))
    feeds._guard("adsb.lol", feeds.poll_air)
    assert len(service.live()) == 2 and "429" in feeds.status["adsb.lol"]["error"]
