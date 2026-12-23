"""Collective movement: 0-100 score from distance, course, speed and time together, then clustering."""
import numpy as np

from . import geo

LIMITS = {"air": {"nm": 15.0, "alt": 3000, "speed": 60.0, "min_speed": 60}, "sea": {"nm": 4.0, "alt": None, "speed": 4.0, "min_speed": 2}}
MAX_ANGLE = 30.0
WEIGHTS = (0.30, 0.25, 0.15, 0.30)  # distance, course, speed, persistence
THRESHOLD = 65
MIN_SHARED = 3   # shared minutes needed to judge persistence


def _column(items: list[dict], key: str) -> np.ndarray:
    return np.array([i[key] or 0 for i in items], dtype=float)


def _candidates(kind: str, items: list[dict]):
    """Pairs within the limits: (i, j, distance, angle, speed difference)."""
    lim = LIMITS[kind]
    lat, lon, crs, spd, alt = (_column(items, k) for k in ("lat", "lon", "course", "speed", "alt"))
    i, j = np.triu_indices(len(items), 1)
    near = np.abs(lat[i] - lat[j]) * 60 <= lim["nm"]
    i, j = i[near], j[near]
    dist, ang, dv = geo.distance(lat[i], lon[i], lat[j], lon[j]), geo.angle(crs[i], crs[j]), np.abs(spd[i] - spd[j])
    ok = (dist <= lim["nm"]) & (ang <= MAX_ANGLE) & (dv <= lim["speed"])
    if lim["alt"]:
        ok &= np.abs(alt[i] - alt[j]) <= lim["alt"]
    return [(int(a), int(b), float(d), float(g), float(v)) for a, b, d, g, v in zip(i[ok], j[ok], dist[ok], ang[ok], dv[ok])]


def _persistence(kind: str, a: dict, b: dict) -> float | None:
    """Share of common minutes in which they were close. None without enough history."""
    shared = a.keys() & b.keys()
    if len(shared) < MIN_SHARED:
        return None
    return sum(float(geo.distance(*a[m], *b[m])) <= LIMITS[kind]["nm"] for m in shared) / len(shared)


def _clusters(pairs: list[dict]) -> list[set[int]]:
    groups: list[set[int]] = []
    for p in pairs:
        touching = [g for g in groups if p["i"] in g or p["j"] in g]
        groups = [g for g in groups if g not in touching] + [{p["i"], p["j"]}.union(*touching)]
    return groups


def find(kind: str, items: list[dict], history: dict[str, dict[int, tuple[float, float]]]) -> list[dict]:
    """history: ident -> {minute: (lat, lon)}. Returns groups sorted by score."""
    lim = LIMITS[kind]
    moving = [i for i in items if (i["speed"] or 0) >= lim["min_speed"] and i["course"] is not None]
    if len(moving) < 2:
        return []
    pairs = []
    for i, j, dist, ang, dv in _candidates(kind, moving):
        keep = _persistence(kind, history.get(moving[i]["ident"], {}), history.get(moving[j]["ident"], {}))
        parts = (1 - dist / lim["nm"], 1 - ang / MAX_ANGLE, 1 - dv / lim["speed"], keep or 0.0)
        score = 100 * sum(w * p for w, p in zip(WEIGHTS, parts))
        if score >= THRESHOLD:
            pairs.append({"i": i, "j": j, "score": score, "dist": dist})
    groups = []
    for members in _clusters(pairs):
        inside = [p for p in pairs if p["i"] in members]
        craft = [moving[m] for m in sorted(members)]
        groups.append({
            "kind": kind, "score": round(float(np.mean([p["score"] for p in inside])), 1), "size": len(craft),
            "military": sum(c["military"] for c in craft), "max_gap_nm": round(max(p["dist"] for p in inside), 1),
            "lat": float(np.mean([c["lat"] for c in craft])), "lon": float(np.mean([c["lon"] for c in craft])),
            "members": [{k: c[k] for k in ("ident", "name", "model", "military", "lat", "lon", "alt", "speed", "course")} for c in craft]})
    return sorted(groups, key=lambda g: -g["score"])
