"""Route prediction: last speed, course and a decaying turn rate. Error is measured against past tracks."""
import math
from bisect import bisect_right

import numpy as np

from . import geo

TURN_DECAY_MIN = 2.0        # the measured turn drops to 1/e in this time
MAX_TURN = {"air": 180.0, "sea": 30.0}   # degrees per minute
SPREAD = 0.18               # without history: 18% of the distance travelled is uncertainty
MAX_GAP_MIN = 5.0


def _turn_rate(kind: str, track: list[dict]) -> float:
    """Turn rate between the last two points (degrees per minute)."""
    if len(track) < 2 or track[-2]["course"] is None:
        return 0.0
    minutes = (track[-1]["ts"] - track[-2]["ts"]).total_seconds() / 60
    if not 0 < minutes <= MAX_GAP_MIN:
        return 0.0
    rate = geo.turn(track[-2]["course"], track[-1]["course"]) / minutes
    return max(-MAX_TURN[kind], min(MAX_TURN[kind], rate))


def project(kind: str, track: list[dict], minutes: int) -> list[dict]:
    """track is in ascending time order. Returns one point per minute; empty if stationary."""
    last = track[-1] if track else None
    if not last or not last["speed"] or last["course"] is None:
        return []
    lat, lon, course, rate = last["lat"], last["lon"], last["course"], _turn_rate(kind, track)
    path, travelled = [], 0.0
    for m in range(1, minutes + 1):
        course += rate * math.exp(-(m - 0.5) / TURN_DECAY_MIN)
        step = last["speed"] / 60
        travelled += step
        lat, lon = geo.move(lat, lon, course % 360, step)
        path.append({"minute": m, "lat": round(lat, 5), "lon": round(lon, 5), "radius_nm": round(0.2 + travelled * SPREAD, 2)})
    return path


def _actual(track: list[dict], times: list[float], target: float) -> tuple[float, float] | None:
    """Actual position at the target time; linear interpolation if both neighbours are close enough."""
    i = bisect_right(times, target)
    if i == 0 or i >= len(times) or times[i] - times[i - 1] > MAX_GAP_MIN * 60:
        return None
    a, b = track[i - 1], track[i]
    f = (target - times[i - 1]) / (times[i] - times[i - 1])
    return a["lat"] + (b["lat"] - a["lat"]) * f, a["lon"] + geo.turn(a["lon"], b["lon"]) * f


def backtest(kind: str, track: list[dict], horizons=(5, 15, 30, 60)) -> list[dict]:
    """Predicts from every past point and compares with what happened."""
    times = [p["ts"].timestamp() for p in track]
    errors: dict[int, list[float]] = {h: [] for h in horizons}
    for i in range(1, len(track)):
        path = project(kind, track[max(0, i - 1):i + 1], max(horizons))
        for h in horizons if path else ():
            real = _actual(track, times, times[i] + h * 60)
            if real:
                errors[h].append(float(geo.distance(path[h - 1]["lat"], path[h - 1]["lon"], *real)))
    return [{"minutes": h, "samples": len(e), "median_nm": round(float(np.median(e)), 2), "p80_nm": round(float(np.percentile(e, 80)), 2)}
            for h, e in errors.items() if len(e) >= 5]


def calibrate(path: list[dict], tested: list[dict]) -> list[dict]:
    """Takes the uncertainty radius from measured error when there is any."""
    if not tested:
        return path
    mins, p80 = [0, *(t["minutes"] for t in tested)], [0.2, *(t["p80_nm"] for t in tested)]
    known = tested[-1]["minutes"]
    return [{**p, "radius_nm": round(float(np.interp(p["minute"], mins, p80)), 2) if p["minute"] <= known else max(p["radius_nm"], p80[-1])}
            for p in path]
