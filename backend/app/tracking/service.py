"""Tracking queries, shared by the API and the agent tools."""
from collections import Counter, defaultdict

from .. import db
from . import formation, predict

LIVE_MIN = {"air": 5, "sea": 30}
EMERGENCY = {"7500": "hijacking", "7600": "radio failure", "7700": "general emergency"}
COLS = "kind, ident, name, model, military, squawk, destination, lat, lon, alt, speed, course, source, seen_at"


def live(kind: str | None = None, military: bool = False) -> list[dict]:
    return db.rows(f"""SELECT {COLS} FROM craft WHERE (%(k)s::text IS NULL OR kind = %(k)s) AND (NOT %(m)s OR military)
                       AND seen_at > now() - CASE kind WHEN 'air' THEN make_interval(mins => %(a)s) ELSE make_interval(mins => %(s)s) END""",
                   {"k": kind, "m": military, "a": LIVE_MIN["air"], "s": LIVE_MIN["sea"]})


def detail(kind: str, ident: str, minutes: int) -> dict | None:
    craft = db.one(f"SELECT {COLS} FROM craft WHERE kind = %s AND ident = %s", (kind, ident))
    if not craft:
        return None
    track = db.rows("SELECT ts, lat, lon, alt, speed, course FROM tracks WHERE kind = %s AND ident = %s AND ts > now() - interval '12 hours' ORDER BY ts", (kind, ident))
    tested = predict.backtest(kind, track)
    # Tracks are sparse and only written while moving; prediction always starts from the last known position
    now = {**craft, "ts": craft["seen_at"]}
    origin = track if track and track[-1]["ts"] >= now["ts"] else [*track, now]
    path = predict.project(kind, origin, minutes)
    return {"craft": craft, "track": track, "prediction": predict.calibrate(path, tested), "accuracy": tested}


def formations(kind: str) -> list[dict]:
    items = live(kind)
    history: dict[str, dict] = defaultdict(dict)
    for r in db.rows("""SELECT ident, (extract(epoch FROM ts) / 60)::bigint AS minute, lat, lon FROM tracks
                        WHERE kind = %s AND ts > now() - interval '20 minutes'""", (kind,)):
        history[r["ident"]][r["minute"]] = (r["lat"], r["lon"])
    return formation.find(kind, items, history)


def snapshot(military_only: bool = False) -> dict:
    items = live(military=military_only)
    air, sea = [i for i in items if i["kind"] == "air"], [i for i in items if i["kind"] == "sea"]
    return {"air": len(air), "sea": len(sea), "military_air": sum(i["military"] for i in air), "military_sea": sum(i["military"] for i in sea),
            "airborne": sum((i["alt"] or 0) > 0 for i in air), "military_types": Counter(i["model"] or "?" for i in air if i["military"]).most_common(15),
            "emergencies": [{"ident": i["ident"], "name": i["name"], "squawk": i["squawk"], "meaning": EMERGENCY[i["squawk"]], "lat": i["lat"], "lon": i["lon"]}
                            for i in air if i["squawk"] in EMERGENCY]}
