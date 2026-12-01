"""ARGUS fusion engine.

Public surface (every method here is also an MCP tool and a typed Graft):
    scenarios()                 -> what the simulator can play
    reset(scenario)             -> start a fresh picture
    tick(dt)                    -> advance the feed by dt seconds, return the picture
    picture()                   -> current air picture
    predict(track_id, horizon)  -> constant-velocity projection
    pilot_fix(track_id)         -> triangulated pilot position + uncertainty
    explain(track_id)           -> deterministic rationale, used by the copilot
    sensors()                   -> direction-finder health
"""
from __future__ import annotations

import json
import math
import time
from collections import deque
from dataclasses import dataclass

import geo
import scenario
from scenario import Detection, Scenario

AIRPORT_LAT = scenario.BASE_LAT
AIRPORT_LON = scenario.BASE_LON


# --------------------------------------------------------------------------- models
@dataclass
class Track:
    id: str
    lat: float
    lon: float
    alt_m: float
    speed_mps: float
    heading_deg: float
    confidence: float
    classification: str
    status: str
    age_s: float
    hits: int
    pilot_lat: float
    pilot_lon: float
    pilot_radius_m: float
    distance_to_airport_m: float


@dataclass
class Picture:
    t_s: float
    scenario: str
    track_count: int
    sensors_online: int
    detections: int
    uptime_s: float


@dataclass
class Waypoint:
    t_s: float
    lat: float
    lon: float
    alt_m: float


@dataclass
class PilotFix:
    track_id: str
    lat: float
    lon: float
    radius_m: float
    confidence: float
    sensors_used: int


@dataclass
class SensorInfo:
    id: str
    lat: float
    lon: float
    online: bool
    detections: int


# ----------------------------------------------------------------------- 1-D Kalman
class _K1:
    __slots__ = ("p", "v", "pp", "pv", "vv")

    def __init__(self, p: float, v: float, pp: float = 2500.0, vv: float = 400.0) -> None:
        self.p, self.v, self.pp, self.pv, self.vv = p, v, pp, 0.0, vv

    def predict(self, dt: float, q: float = 8.0) -> None:
        self.p += self.v * dt
        pp = self.pp + 2 * dt * self.pv + dt * dt * self.vv + q * dt ** 4 / 4
        pv = self.pv + dt * self.vv + q * dt ** 3 / 2
        vv = self.vv + q * dt * dt
        self.pp, self.pv, self.vv = pp, pv, vv

    def update(self, z: float, r: float = 900.0) -> None:
        s = self.pp + r
        if s <= 0:
            return
        k0, k1 = self.pp / s, self.pv / s
        innov = z - self.p
        self.p += k0 * innov
        self.v += k1 * innov
        pp, pv, vv = self.pp, self.pv, self.vv
        self.pp = pp - k0 * pp
        self.pv = pv - k0 * pv
        self.vv = max(vv - k1 * pv, 4.0)


class _TrackState:
    def __init__(self, tid: str, lat: float, lon: float, alt: float, t: float) -> None:
        x, y = geo.to_meters(lat, lon, AIRPORT_LAT, AIRPORT_LON)
        self.id = tid
        self.kx = _K1(x, 0.0)
        self.ky = _K1(y, 0.0)
        self.alt = alt
        self.hits = 1
        self.misses = 0
        self.born = t
        self.last_hit = t
        self.rf = deque(maxlen=160)
        self.pilot_lat = 0.0
        self.pilot_lon = 0.0
        self.pilot_radius = 9999.0
        self.pilot_conf = 0.0

    def predict(self, dt: float) -> None:
        self.kx.predict(dt)
        self.ky.predict(dt)

    def update(self, lat: float, lon: float, alt: float, t: float) -> None:
        x, y = geo.to_meters(lat, lon, AIRPORT_LAT, AIRPORT_LON)
        rng = math.hypot(self.kx.p, self.ky.p)
        self.kx.update(x, 600.0 + rng * 0.05)
        self.ky.update(y, 600.0 + rng * 0.05)
        self.alt = 0.6 * self.alt + 0.4 * alt
        self.hits += 1
        self.misses = 0
        self.last_hit = t

    @property
    def speed(self) -> float:
        return math.hypot(self.kx.v, self.ky.v)

    @property
    def heading(self) -> float:
        return (math.degrees(math.atan2(self.kx.v, self.ky.v)) + 360.0) % 360.0

    @property
    def pos_sigma(self) -> float:
        return math.sqrt(max(self.kx.pp, 0.0) + max(self.ky.pp, 0.0))


# -------------------------------------------------------------------------- engine
class FusionEngine:
    _scenario: Scenario = Scenario("airport")
    _tracks = {}
    _emitters = {}
    _next_id: int = 1
    _detections: int = 0
    _started: float = time.time()
    _sensor_hits = {"RADAR": 0, "DF-1": 0, "DF-2": 0}

    # ---- lifecycle
    @staticmethod
    def scenarios() -> list[str]:
        return ["airport", "quiet"]

    @staticmethod
    def reset(scenario: str = "airport") -> str:
        FusionEngine._scenario = Scenario(scenario if scenario in ("airport", "quiet") else "airport")
        FusionEngine._tracks = {}
        FusionEngine._emitters = {}
        FusionEngine._next_id = 1
        FusionEngine._detections = 0
        FusionEngine._started = time.time()
        FusionEngine._sensor_hits = {"RADAR": 0, "DF-1": 0, "DF-2": 0}
        return "reset:" + FusionEngine._scenario.name

    @staticmethod
    def tick(dt_s: float = 0.2) -> Picture:
        dt = min(max(dt_s, 0.02), 5.0)
        eng = FusionEngine
        detections = eng._scenario.step(dt)
        eng._detections += len(detections)
        now = eng._scenario.t

        for tr in eng._tracks.values():
            tr.predict(dt)
            tr.misses += 1

        radar = [d for d in detections if d.mode == "radar"]
        rf = [d for d in detections if d.mode == "rf"]

        used: set[str] = set()
        for det in radar:
            best, best_d = None, 420.0
            for tr in eng._tracks.values():
                if tr.id in used:
                    continue
                tlat, tlon = geo.to_latlon(tr.kx.p, tr.ky.p, AIRPORT_LAT, AIRPORT_LON)
                d = geo.distance_m(tlat, tlon, det.lat, det.lon)
                if d < best_d:
                    best, best_d = tr, d
            if best is None:
                tid = f"TRK-{eng._next_id:02d}"
                eng._next_id += 1
                eng._tracks[tid] = _TrackState(tid, det.lat, det.lon, det.alt_m, now)
                used.add(tid)
            else:
                best.update(det.lat, det.lon, det.alt_m, now)
                used.add(best.id)
            eng._sensor_hits[det.sensor_id] = eng._sensor_hits.get(det.sensor_id, 0) + 1

        # Radio bearings are keyed by decoded emitter id (DroneID style). The key is
        # bound to a track once by ray proximity and then reused, so two emitters whose
        # rays cross do not swap bearings.
        for det in rf:
            eng._sensor_hits[det.sensor_id] = eng._sensor_hits.get(det.sensor_id, 0) + 1
            tid = eng._emitters.get(det.emitter_key)
            if tid not in eng._tracks:
                tid = None
                best_off = 500.0
                for tr in eng._tracks.values():
                    lat, lon = geo.to_latlon(tr.kx.p, tr.ky.p, AIRPORT_LAT, AIRPORT_LON)
                    brg = geo.bearing_deg(det.lat, det.lon, lat, lon)
                    diff = abs((brg - det.bearing_deg + 180.0) % 360.0 - 180.0)
                    d = geo.distance_m(det.lat, det.lon, lat, lon)
                    off = d * math.sin(math.radians(diff))
                    if diff < 20.0 and off < best_off:
                        tid, best_off = tr.id, off
                if tid is not None:
                    eng._emitters[det.emitter_key] = tid
            if tid is not None:
                eng._tracks[tid].rf.append((now, det.bearing_deg, det.lat, det.lon, det.sensor_id))

        for tr in eng._tracks.values():
            eng._refresh_pilot(tr, now)

        dead = [tid for tid, tr in eng._tracks.items() if now - tr.last_hit > 12.0]
        for tid in dead:
            del eng._tracks[tid]
        for key in [k for k, v in eng._emitters.items() if v in dead]:
            del eng._emitters[key]
        return eng.picture()

    # ---- read side
    @staticmethod
    def picture() -> Picture:
        eng = FusionEngine
        return Picture(
            t_s=round(eng._scenario.t, 2),
            scenario=eng._scenario.name,
            track_count=len(eng._tracks),
            sensors_online=len(scenario.SENSORS),
            detections=eng._detections,
            uptime_s=round(time.time() - eng._started, 1),
        )

    @staticmethod
    def tracks() -> list[Track]:
        eng = FusionEngine
        now = eng._scenario.t
        out = [eng._to_track(tr, now) for tr in eng._tracks.values()]
        out.sort(key=lambda t: t.distance_to_airport_m)
        return out

    @staticmethod
    def snapshot() -> str:
        """One-call JSON view for high-rate UI polling (avoids per-field round-trips)."""
        eng = FusionEngine
        now = eng._scenario.t
        tracks = [eng._to_track(tr, now) for tr in eng._tracks.values()]
        tracks.sort(key=lambda t: t.distance_to_airport_m)
        return json.dumps({
            "t_s": round(now, 2),
            "scenario": eng._scenario.name,
            "detections": eng._detections,
            "uptime_s": round(time.time() - eng._started, 1),
            "tracks": [t.__dict__ for t in tracks],
        })

    @staticmethod
    def predict(track_id: str, horizon_s: float = 30.0, steps: int = 6) -> list[Waypoint]:
        tr = FusionEngine._tracks.get(track_id)
        if tr is None:
            return []
        out: list[Waypoint] = []
        h = min(max(horizon_s, 5.0), 120.0)
        n = min(max(steps, 2), 12)
        for i in range(1, n + 1):
            s = h * i / n
            x = tr.kx.p + tr.kx.v * s
            y = tr.ky.p + tr.ky.v * s
            lat, lon = geo.to_latlon(x, y, AIRPORT_LAT, AIRPORT_LON)
            out.append(Waypoint(t_s=round(FusionEngine._scenario.t + s, 1), lat=lat, lon=lon,
                                alt_m=round(tr.alt, 1)))
        return out

    @staticmethod
    def pilot_fix(track_id: str) -> PilotFix:
        tr = FusionEngine._tracks.get(track_id)
        if tr is None:
            return PilotFix(track_id, 0.0, 0.0, 9999.0, 0.0, 0)
        return PilotFix(track_id, tr.pilot_lat, tr.pilot_lon, round(tr.pilot_radius, 1),
                        round(tr.pilot_conf, 2),
                        len({r[4] for r in tr.rf}) if tr.rf else 0)

    @staticmethod
    def explain(track_id: str) -> str:
        tr = FusionEngine._tracks.get(track_id)
        if tr is None:
            return f"{track_id}: no such track"
        t = FusionEngine._to_track(tr, FusionEngine._scenario.t)
        bits = [
            f"{t.id} classified {t.classification} at {t.confidence * 100:.0f}% confidence.",
            f"Altitude {t.alt_m:.0f} m, ground speed {t.speed_mps:.1f} m/s, heading {t.heading_deg:.0f} deg.",
            f"{t.distance_to_airport_m / 1000:.2f} km from the airfield reference point.",
            f"{t.hits} radar returns, status {t.status}.",
        ]
        if t.pilot_radius_m < 3000:
            bits.append(
                f"Pilot triangulated at {t.pilot_lat:.5f}, {t.pilot_lon:.5f} "
                f"with +/-{t.pilot_radius_m:.0f} m uncertainty from "
                f"{FusionEngine.pilot_fix(track_id).sensors_used} direction finders.")
        else:
            bits.append("Pilot position not yet resolved: needs bearings from two direction finders.")
        if t.distance_to_airport_m < 3000:
            bits.append("Inside the 3 km ring: raise to THREAT-2 and request human decision.")
        elif t.distance_to_airport_m < 6000:
            bits.append("Inside the 6 km ring: monitor and prepare a decision.")
        else:
            bits.append("Outside the outer ring: track only.")
        return " ".join(bits)

    @staticmethod
    def sensors() -> list[SensorInfo]:
        eng = FusionEngine
        return [
            SensorInfo(sid, lat, lon, True, eng._sensor_hits.get(sid, 0))
            for sid, lat, lon in scenario.SENSORS
        ] + [SensorInfo("RADAR", scenario.BASE_LAT, scenario.BASE_LON, True, eng._sensor_hits.get("RADAR", 0))]

    # ---- internals
    @staticmethod
    def _nearest_to_ray(det: Detection) -> _TrackState | None:
        best, best_d = None, 900.0
        for tr in FusionEngine._tracks.values():
            lat, lon = geo.to_latlon(tr.kx.p, tr.ky.p, AIRPORT_LAT, AIRPORT_LON)
            brg = geo.bearing_deg(det.lat, det.lon, lat, lon)
            diff = abs((brg - det.bearing_deg + 180.0) % 360.0 - 180.0)
            d = geo.distance_m(det.lat, det.lon, lat, lon)
            off = d * math.sin(math.radians(diff))
            if off < best_d and diff < 25.0:
                best, best_d = tr, off
        return best

    @staticmethod
    def _refresh_pilot(tr: _TrackState, now: float) -> None:
        recent = [r for r in tr.rf if now - r[0] <= 5.0]
        if len({r[4] for r in recent}) < 2:
            return
        # newest bearing per sensor
        latest = {}
        for r in recent:
            latest[r[4]] = r
        nodes: list[float] = []
        for _t, b, lat, lon, _sid in latest.values():
            nodes += [lat, lon, b]
        lat, lon, rms = geo.intersect_bearings(nodes, AIRPORT_LAT, AIRPORT_LON)
        if rms > 9000:
            return
        # angular geometry: closer to 90 degrees is a better fix
        if len(nodes) >= 6:
            a1 = math.radians(nodes[2])
            a2 = math.radians(nodes[5])
            ang = abs((math.degrees(a1 - a2) + 180) % 360 - 180)
            quality = max(0.25, math.sin(math.radians(min(ang, 180 - ang))))
        else:
            quality = 0.3
        radius = max(120.0, rms * 2.5 + 120.0) / quality
        radius = min(radius, 3000.0)
        conf = max(0.05, min(0.98, 1.0 - radius / 1800.0))
        if tr.pilot_radius > 5000:
            tr.pilot_lat, tr.pilot_lon = lat, lon
            tr.pilot_radius = radius
        else:
            tr.pilot_lat = 0.7 * tr.pilot_lat + 0.3 * lat
            tr.pilot_lon = 0.7 * tr.pilot_lon + 0.3 * lon
            tr.pilot_radius = 0.7 * tr.pilot_radius + 0.3 * radius
        tr.pilot_conf = conf

    @staticmethod
    def _to_track(tr: _TrackState, now: float) -> Track:
        lat, lon = geo.to_latlon(tr.kx.p, tr.ky.p, AIRPORT_LAT, AIRPORT_LON)
        speed = tr.speed
        has_rf = any(now - r[0] <= 3.0 for r in tr.rf)
        if has_rf:
            cls = "drone"
        elif speed < 7.5 and tr.alt < 70:
            cls = "bird"
        elif speed < 1.5:
            cls = "static"
        else:
            cls = "unknown"
        if tr.hits < 3:
            status = "tentative"
        elif now - tr.last_hit > 6.0:
            status = "lost"
        elif tr.misses > 2:
            status = "coasting"
        else:
            status = "confirmed"
        conf = min(1.0, tr.hits / 5.0) * math.exp(-tr.pos_sigma / 240.0)
        return Track(
            id=tr.id, lat=round(lat, 6), lon=round(lon, 6), alt_m=round(tr.alt, 1),
            speed_mps=round(speed, 2), heading_deg=round(tr.heading, 1),
            confidence=round(max(0.02, conf), 3), classification=cls, status=status,
            age_s=round(now - tr.born, 1), hits=tr.hits,
            pilot_lat=round(tr.pilot_lat, 6), pilot_lon=round(tr.pilot_lon, 6),
            pilot_radius_m=round(tr.pilot_radius, 1),
            distance_to_airport_m=round(geo.distance_m(lat, lon, AIRPORT_LAT, AIRPORT_LON), 1),
        )
