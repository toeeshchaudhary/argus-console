"""Synthetic sensor feed for the airport scenario.

The simulator is deliberately honest about what is real and what is not:
- radar detections carry noisy position (what a counter-UAS radar reports)
- RF detections carry bearing-to-pilot (what a direction-finding array reports)
- the pilot's true position is only ever used by the simulator, never by the engine
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from geo import destination

BASE_LAT = 28.5562
BASE_LON = 77.1000  # Indira Gandhi International, runway 09/27 threshold area

# Two RF direction-finding nodes, ~5.2 km apart, bracketing the airfield.
SENSORS = [
    ("DF-1", 28.5820, 77.0870),
    ("DF-2", 28.5390, 77.1250),
]
RADAR_RANGE_M = 9000.0
RF_RANGE_M = 12000.0


@dataclass
class Detection:
    sensor_id: str
    mode: str          # "radar" | "rf"
    lat: float
    lon: float
    alt_m: float
    bearing_deg: float  # -1.0 when mode == "radar"
    rssi_dbm: float
    emitter_key: str    # decoded radio id (DroneID / OcuSync), "" for radar-only contacts


@dataclass
class _Truth:
    id: str
    kind: str
    path: list[list[float]]  # local ENU metres, [x, y, alt]
    speed: float
    rf: bool
    pilot_x: float = 0.0
    pilot_y: float = 0.0
    s: float = 0.0
    _length: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        self._length = 0.0
        for i in range(1, len(self.path)):
            ax, ay, _ = self.path[i - 1]
            bx, by, _ = self.path[i]
            self._length += math.hypot(bx - ax, by - ay)

    def step(self, dt: float) -> None:
        self.s = (self.s + self.speed * dt) % max(self._length, 1.0)

    def position(self) -> list[float]:
        left = self.s
        for i in range(1, len(self.path)):
            ax, ay, az = self.path[i - 1]
            bx, by, bz = self.path[i]
            seg = math.hypot(bx - ax, by - ay)
            if left <= seg or i == len(self.path) - 1:
                f = 0.0 if seg == 0 else left / seg
                return [ax + (bx - ax) * f, ay + (by - ay) * f, az + (bz - az) * f]
            left -= seg
        return list(self.path[-1])


def _circle(cx: float, cy: float, r: float, alt: float, n: int = 24) -> list[list[float]]:
    pts = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a), alt))
    return pts


def _zigzag(x: float, y: float, span: float, alt: float) -> list[list[float]]:
    return [(x - span, y, alt), (x - span / 3, y + span / 2, alt + 6),
            (x + span / 3, y - span / 2, alt - 4), (x + span, y, alt + 3)]


class Scenario:
    def __init__(self, name: str = "airport", seed: int = 7) -> None:
        self.name = name
        self.t = 0.0
        self.rng = random.Random(seed)
        self.truths: list[_Truth] = []
        if name == "airport":
            # inbound quadcopter aiming at the north threshold
            self.truths.append(_Truth(
                "MAV-1", "quadcopter",
                [(3200, 2600, 118), (1800, 1500, 112), (600, 500, 104), (-400, -300, 96),
                 (600, 500, 104), (1800, 1500, 112), (3200, 2600, 118)],
                16.5, True, pilot_x=2380.0, pilot_y=2050.0))
            # loitering observer outside the fence
            self.truths.append(_Truth(
                "OBS-2", "quadcopter", _circle(-1750, -1250, 620, 92, 30),
                12.0, True, pilot_x=-1480.0, pilot_y=-980.0))
            # bird: no RF emitter, slow and low
            self.truths.append(_Truth(
                "BIRD-3", "bird", _zigzag(950, -520, 700, 26), 5.2, False))
            # distant, weak contact
            self.truths.append(_Truth(
                "MAV-4", "quadcopter",
                [(-7000, 4900, 148), (-5200, 3600, 142), (-3800, 2500, 138),
                 (-5200, 3600, 142), (-7000, 4900, 148)],
                15.0, True, pilot_x=-7350.0, pilot_y=5150.0))

    def step(self, dt: float) -> list[Detection]:
        self.t += dt
        out: list[Detection] = []
        for tr in self.truths:
            tr.step(dt)
            x, y, alt = tr.position()
            lat, lon = self._to_latlon(x, y)

            # radar: position noise grows with range
            rng_m = math.hypot(x, y)
            if rng_m <= RADAR_RANGE_M:
                jitter = 12.0 + rng_m * 0.004
                rlat, rlon = self._to_latlon(x + self.rng.gauss(0, jitter),
                                             y + self.rng.gauss(0, jitter))
                out.append(Detection("RADAR", "radar", rlat, rlon,
                                     max(5.0, alt + self.rng.gauss(0, 6.0)), -1.0,
                                     round(-40 - 20 * math.log10(max(rng_m, 100) / 1000.0), 1), ""))

            if not tr.rf:
                continue

            # RF: bearing from each DF node to the pilot, not to the aircraft
            for sid, slat, slon in SENSORS:
                d = math.hypot(x - tr.pilot_x, y - tr.pilot_y)
                if d > RF_RANGE_M:
                    continue
                b = self._bearing(slat, slon, *self._to_latlon(tr.pilot_x, tr.pilot_y))
                b += self.rng.gauss(0, 1.1)
                out.append(Detection(sid, "rf", slat, slon, 0.0, round(b % 360.0, 2),
                                     round(-28 - 20 * math.log10(max(d, 200) / 1000.0), 1),
                                     "RF-" + tr.id[-1] + "A7"))
        return out

    @staticmethod
    def _to_latlon(x: float, y: float) -> list[float]:
        from geo import to_latlon
        return to_latlon(x, y, BASE_LAT, BASE_LON)

    @staticmethod
    def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        import geo
        return geo.bearing_deg(lat1, lon1, lat2, lon2)
