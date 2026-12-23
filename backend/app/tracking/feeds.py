"""Live position feeds: adsb.lol (aircraft), Digitraffic (Baltic ships), Open Waters AIS (ships in SEA_AREAS)."""
import json
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx

from .. import db, net
from ..config import USER_AGENT, settings

log = logging.getLogger(__name__)
AIR_EVERY, SEA_EVERY, VESSEL_META_EVERY, SNAPSHOT_EVERY = 20, 60, 900, 600
OPEN_WATERS = "openwaters"
TRACK_STEP_S = 45           # shortest time between two track points of the same craft
RETENTION_DAYS = 3
MILITARY_SHIP = 35          # AIS ship type 35: military operations
status: dict[str, dict] = {}
_vessels: dict[int, dict] = {}


def _row(kind, ident, lat, lon, seen, **kw) -> dict:
    base = {"name": "", "model": "", "military": False, "squawk": None, "destination": None, "alt": None, "speed": None, "course": None, "source": ""}
    return {**base, "kind": kind, "ident": str(ident), "lat": lat, "lon": lon, "seen_at": seen, **kw}


def parse_air(data: dict) -> list[dict]:
    now = datetime.now(timezone.utc)
    return [_row("air", a["hex"], a["lat"], a["lon"], now - timedelta(seconds=a.get("seen_pos", 0)),
                 name=(a.get("flight") or a.get("r") or "").strip(), model=a.get("t", ""), military=bool(a.get("dbFlags", 0) & 1),
                 squawk=a.get("squawk"), alt=0 if a.get("alt_baro") == "ground" else a.get("alt_baro"),
                 speed=a.get("gs"), course=a.get("track"), source="adsb.lol") for a in data.get("ac", []) if "lat" in a and "lon" in a]


def parse_sea(data: dict, vessels: dict[int, dict]) -> list[dict]:
    found = []
    for f in data["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        meta = vessels.get(p["mmsi"], {})
        # In AIS, 102.3 kn and 360 degrees mean "not available"
        found.append(_row("sea", p["mmsi"], lat, lon, datetime.fromtimestamp(p["timestampExternal"] / 1000, timezone.utc),
                          name=meta.get("name", ""), model=str(meta.get("shipType", "")), military=meta.get("shipType") == MILITARY_SHIP,
                          destination=meta.get("destination"), speed=p["sog"] if p["sog"] < 102 else None, course=p["cog"] if p["cog"] < 360 else None, source="digitraffic"))
    return found


def store(items: list[dict]) -> None:
    unique = list({(i["kind"], i["ident"]): i for i in sorted(items, key=lambda i: i["seen_at"])}.values())
    db.many("""INSERT INTO craft (kind, ident, name, model, military, squawk, destination, lat, lon, alt, speed, course, source, seen_at)
               VALUES (%(kind)s,%(ident)s,%(name)s,%(model)s,%(military)s,%(squawk)s,%(destination)s,%(lat)s,%(lon)s,%(alt)s,%(speed)s,%(course)s,%(source)s,%(seen_at)s)
               ON CONFLICT (kind, ident) DO UPDATE SET name = COALESCE(NULLIF(excluded.name,''), craft.name),
                 model = COALESCE(NULLIF(excluded.model,''), craft.model), military = craft.military OR excluded.military,
                 squawk = excluded.squawk, destination = COALESCE(excluded.destination, craft.destination), lat = excluded.lat, lon = excluded.lon,
                 alt = excluded.alt, speed = excluded.speed, course = excluded.course, source = excluded.source, seen_at = excluded.seen_at
               WHERE excluded.seen_at > craft.seen_at""", unique)
    # shortcut: one subquery per craft; switch to a bulk merge if tens of thousands are tracked
    db.many("""INSERT INTO tracks (kind, ident, ts, lat, lon, alt, speed, course)
               SELECT %(kind)s,%(ident)s,%(seen_at)s,%(lat)s,%(lon)s,%(alt)s,%(speed)s,%(course)s
               WHERE NOT EXISTS (SELECT 1 FROM tracks WHERE kind = %(kind)s AND ident = %(ident)s
                                 AND ts > %(seen_at)s::timestamptz - make_interval(secs => %(step)s))
               ON CONFLICT DO NOTHING""", [{**i, "step": TRACK_STEP_S} for i in unique if (i["speed"] or 0) > 0.5])


def poll_air() -> int:
    paths = ["mil", *(f"point/{lat}/{lon}/{radius}" for lat, lon, radius in settings.track_areas)]
    items, errors = [], []
    for path in paths:
        try:
            items += parse_air(net.get_json(f"https://api.adsb.lol/v2/{path}"))
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(f"{path}: {exc}")
    store(items)
    if errors:  # what arrived is stored; the gap still shows in the status
        raise httpx.TransportError("; ".join(errors))
    return len(items)


def _refresh_vessels() -> None:
    _vessels.update({v["mmsi"]: v for v in net.get_json("https://meri.digitraffic.fi/api/ais/v1/vessels")})


def poll_sea() -> int:
    items = parse_sea(net.get_json("https://meri.digitraffic.fi/api/ais/v1/locations"), _vessels)
    fresh = datetime.now(timezone.utc) - timedelta(minutes=30)
    items = [i for i in items if i["seen_at"] > fresh]
    store(items)
    return len(items)


def note(feed: str, count: int | None = None, error: str | None = None) -> None:
    status[feed] = {"at": datetime.now(timezone.utc).isoformat(), "count": count, "error": error}


def _guard(feed: str, job) -> None:
    """A feed error does not stop the loop; it shows in the status panel."""
    try:
        note(feed, job())
    except Exception as exc:
        log.warning("%s feed failed: %s", feed, exc)
        note(feed, error=str(exc)[:200])


def loop(stop) -> None:
    due = {"adsb.lol": 0.0, "digitraffic-meta": 0.0, "digitraffic": 0.0, "cleanup": 0.0}
    jobs = {"adsb.lol": (poll_air, AIR_EVERY), "digitraffic-meta": (_refresh_vessels, VESSEL_META_EVERY),
            "digitraffic": (poll_sea, SEA_EVERY), "cleanup": (purge, 3600)}
    while not stop.is_set():
        for name, (job, every) in jobs.items():
            if time.monotonic() >= due[name]:
                _guard(name, job)
                due = {**due, name: time.monotonic() + every}
        stop.wait(1)


def purge() -> None:
    db.rows("DELETE FROM tracks WHERE ts < now() - make_interval(days => %s)", (RETENTION_DAYS,))
    db.rows("DELETE FROM craft WHERE seen_at < now() - make_interval(days => %s)", (RETENTION_DAYS,))


def parse_snapshot(data: dict) -> list[dict]:
    """GeoJSON from /v1/vessels. Fields AIS marks as unavailable are simply absent."""
    found = []
    for f in data["features"]:
        if not f.get("geometry"):
            continue
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        found.append(_row("sea", p["mmsi"], lat, lon, datetime.fromisoformat(p["seen"].replace("Z", "+00:00")), name=p.get("name", ""),
                          model=str(p.get("type", "")), military=p.get("type") == MILITARY_SHIP, destination=p.get("destination"),
                          speed=p.get("sog"), course=p.get("cog"), source=p.get("source", OPEN_WATERS)))
    return found


def parse_event(msg: dict) -> dict | None:
    """One /v1/stream frame. Only position reports carry speed and course."""
    if msg["type"] == "error":
        raise ConnectionError(msg.get("error", "refused"))
    if msg["type"] != "event" or "PositionReport" not in msg["msg_type"] or msg.get("lat") is None:
        return None
    body = msg["message"]
    speed, course = body.get("Sog"), body.get("Cog")
    # In AIS, 102.3 kn and 360 degrees mean "not available"
    return _row("sea", msg["mmsi"], msg["lat"], msg["lon"], datetime.now(timezone.utc), source=msg.get("source", OPEN_WATERS),
                speed=speed if speed is not None and speed < 102 else None, course=course if course is not None and course < 360 else None)


def _auth() -> dict:
    return {"Authorization": f"Bearer {settings.openwaters_token}"} if settings.openwaters_token else {}


def poll_open_waters() -> int:
    params = [("kind", "vessel"), *(("bbox", ",".join(map(str, box))) for box in settings.sea_areas)]
    items = parse_snapshot(net.get_json("https://ais.openwaters.io/v1/vessels", params=params, headers=_auth()))
    store(items)
    return len(items)


def open_waters_loop(stop) -> None:
    """Snapshot for names and types, stream for live positions. Works without a token (100 square degrees)."""
    from websockets.sync.client import connect
    while not stop.is_set():
        try:
            with connect("wss://ais.openwaters.io/v1/stream", open_timeout=15, user_agent_header=USER_AGENT, additional_headers=_auth()) as ws:
                ws.send(json.dumps({"type": "subscribe", "bbox": settings.sea_areas}))
                batch, flushed, refreshed = [], time.monotonic(), 0.0
                while not stop.is_set():
                    if time.monotonic() - refreshed > SNAPSHOT_EVERY:
                        note(OPEN_WATERS, poll_open_waters())
                        refreshed = time.monotonic()
                    item = parse_event(json.loads(ws.recv(timeout=120)))
                    batch = [*batch, item] if item else batch
                    if batch and time.monotonic() - flushed > 5:
                        store(batch)
                        batch, flushed = [], time.monotonic()
        except Exception as exc:
            log.warning("%s disconnected: %s", OPEN_WATERS, exc)
            note(OPEN_WATERS, error=f"disconnected: {exc or type(exc).__name__}"[:200])
            stop.wait(30)
