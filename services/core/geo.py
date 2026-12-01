"""Small geodesy helpers. Everything runs in a local ENU frame around the airport."""
from __future__ import annotations

import math

EARTH_R = 6371000.0
M_PER_DEG_LAT = 110540.0


def m_per_deg_lon(lat0: float) -> float:
    return 111320.0 * math.cos(math.radians(lat0))


def to_meters(lat: float, lon: float, lat0: float, lon0: float) -> list[float]:
    return [(lon - lon0) * m_per_deg_lon(lat0), (lat - lat0) * M_PER_DEG_LAT]


def to_latlon(x: float, y: float, lat0: float, lon0: float) -> list[float]:
    return [lat0 + y / M_PER_DEG_LAT, lon0 + x / m_per_deg_lon(lat0)]


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.radians(lat1)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p) * math.cos(math.radians(lat2)) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Planar bearing in the local ENU frame, consistent with to_meters()."""
    dx = (lon2 - lon1) * m_per_deg_lon((lat1 + lat2) / 2.0)
    dy = (lat2 - lat1) * M_PER_DEG_LAT
    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def destination(lat: float, lon: float, bearing: float, dist: float) -> list[float]:
    d = dist / EARTH_R
    b = math.radians(bearing)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return [math.degrees(p2), math.degrees(l2)]


def intersect_bearings(nodes: list[float], lat0: float, lon0: float) -> list[float]:
    """Least-squares intersection of bearing lines.

    nodes: flat triples [lat, lon, bearing_deg, lat, lon, bearing_deg, ...].
    Returns [lat, lon, rms_residual_m]. For a single bearing the point is
    projected 6 km along the ray; for two it is the exact crossing.
    """
    triples = [[nodes[i], nodes[i + 1], nodes[i + 2]] for i in range(0, len(nodes) - 2, 3)]
    usable = [n for n in triples if n[2] >= 0.0]
    if not usable:
        return [0.0, 0.0, 9999.0]
    if len(usable) == 1:
        lat, lon, b = usable[0]
        p = destination(lat, lon, b, 6000.0)
        return [p[0], p[1], 5000.0]

    lines = []
    for lat, lon, b in usable:
        x, y = to_meters(lat, lon, lat0, lon0)
        r = math.radians(b)
        d = (math.sin(r), math.cos(r))
        n = (math.cos(r), -math.sin(r))
        lines.append((x, y, d, n))

    # Normal equations for sum((p - pi)·ni)^2.
    a11 = a12 = a22 = b1 = b2 = 0.0
    for x, y, _d, n in lines:
        nx, ny = n
        a11 += nx * nx
        a12 += nx * ny
        a22 += ny * ny
        c = nx * x + ny * y
        b1 += nx * c
        b2 += ny * c
    det = a11 * a22 - a12 * a12
    if abs(det) < 1e-9:
        return [0.0, 0.0, 9999.0]
    px = (b1 * a22 - b2 * a12) / det
    py = (a11 * b2 - a12 * b1) / det

    residual = 0.0
    for x, y, _d, n in lines:
        residual += abs((px - x) * n[0] + (py - y) * n[1]) ** 2
    rms = math.sqrt(residual / len(lines))
    p = to_latlon(px, py, lat0, lon0)
    return [p[0], p[1], rms]
