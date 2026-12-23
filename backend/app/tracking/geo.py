import math

import numpy as np

NM = 3440.065  # Earth radius, nautical miles


def distance(lat1, lon1, lat2, lon2):
    """Haversine, nautical miles. Works on scalars and numpy arrays."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(np.subtract(lon2, lon1)) / 2) ** 2
    return 2 * NM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def move(lat: float, lon: float, course: float, dist: float) -> tuple[float, float]:
    """Moves a point dist nautical miles along a course in degrees."""
    p, l, c, d = math.radians(lat), math.radians(lon), math.radians(course), dist / NM
    p2 = math.asin(math.sin(p) * math.cos(d) + math.cos(p) * math.sin(d) * math.cos(c))
    l2 = l + math.atan2(math.sin(c) * math.sin(d) * math.cos(p), math.cos(d) - math.sin(p) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def angle(a, b):
    """Smallest angle between two courses, 0-180."""
    return np.abs((np.subtract(a, b) + 180) % 360 - 180)


def turn(a: float, b: float) -> float:
    """Signed turn from a to b, -180..180."""
    return (b - a + 180) % 360 - 180
