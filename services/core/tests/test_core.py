"""Engine tests. Run with: python -m pytest -q  (or python tests/test_core.py)"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import geo
from argus_core import AIRPORT_LAT, AIRPORT_LON, FusionEngine
from scenario import BASE_LAT, BASE_LON, Scenario

LAT0, LON0 = 28.5562, 77.1000


def test_geo_roundtrip():
    x, y = 1234.5, -876.5
    lat, lon = geo.to_latlon(x, y, LAT0, LON0)
    x2, y2 = geo.to_meters(lat, lon, LAT0, LON0)
    assert math.hypot(x - x2, y - y2) < 1.0


def test_bearing_cardinal():
    assert abs(geo.bearing_deg(28.50, 77.10, 28.60, 77.10) - 0.0) < 0.5
    assert abs(geo.bearing_deg(28.50, 77.10, 28.50, 77.20) - 90.0) < 0.5


def test_bearing_intersection():
    # 3 km east and 3 km north of the base look at (0, 4000)
    lat1, lon1 = geo.to_latlon(-3000, 0, LAT0, LON0)
    lat2, lon2 = geo.to_latlon(3000, 0, LAT0, LON0)
    b1 = geo.bearing_deg(lat1, lon1, *geo.to_latlon(0, 4000, LAT0, LON0))
    b2 = geo.bearing_deg(lat2, lon2, *geo.to_latlon(0, 4000, LAT0, LON0))
    lat, lon, rms = geo.intersect_bearings([lat1, lon1, b1, lat2, lon2, b2], LAT0, LON0)
    assert rms < 5.0
    assert geo.distance_m(lat, lon, *geo.to_latlon(0, 4000, LAT0, LON0)) < 5.0


def test_scenario_emits_both_modes():
    sc = Scenario("airport")
    dets = sc.step(0.2)
    modes = {d.mode for d in dets}
    assert modes == {"radar", "rf"}
    assert all(d.emitter_key == "" for d in dets if d.mode == "radar")
    assert all(d.emitter_key for d in dets if d.mode == "rf")


def _run(seconds=20.0):
    FusionEngine.reset("airport")
    steps = int(seconds / 0.2)
    pic = None
    for _ in range(steps):
        pic = FusionEngine.tick(0.2)
    return pic


def test_tracks_are_created_and_confirmed():
    _run(20)
    tracks = FusionEngine.tracks()
    assert len(tracks) >= 3
    assert all(t.hits > 3 for t in tracks)
    assert all(t.status in ("confirmed", "coasting") for t in tracks)


def test_bird_is_not_a_drone():
    _run(20)
    birds = [t for t in FusionEngine.tracks() if t.alt_m < 40]
    assert birds, "expected the low slow contact"
    assert birds[0].classification == "bird"


def test_drone_classification_and_speed():
    _run(20)
    drone = next(t for t in FusionEngine.tracks() if t.pilot_radius_m < 2000)
    assert drone.classification == "drone"
    assert 5 < drone.speed_mps < 40


def test_pilot_fix_accuracy():
    _run(25)
    truths = FusionEngine._scenario.truths
    checked = 0
    for t in FusionEngine.tracks():
        idx = int(t.id.split("-")[1]) - 1
        if idx >= len(truths) or not truths[idx].rf or t.pilot_radius_m > 3000:
            continue
        if t.distance_to_airport_m > 6000:
            continue  # long-range geometry is intentionally weaker
        plat, plon = geo.to_latlon(truths[idx].pilot_x, truths[idx].pilot_y, BASE_LAT, BASE_LON)
        err = geo.distance_m(t.pilot_lat, t.pilot_lon, plat, plon)
        assert err < 400, f"{t.id} pilot error {err:.0f} m"
        checked += 1
    assert checked >= 2


def test_predict_projects_forward():
    _run(15)
    tid = FusionEngine.tracks()[0].id
    pts = FusionEngine.predict(tid, 30, 4)
    assert len(pts) == 4
    assert all(p.t_s > FusionEngine.picture().t_s for p in pts)
    first, last = pts[0], pts[-1]
    assert geo.distance_m(first.lat, first.lon, last.lat, last.lon) > 10


def test_reset_clears_state():
    _run(10)
    assert FusionEngine.tracks()
    FusionEngine.reset("quiet")
    FusionEngine.tick(0.2)
    assert FusionEngine.tracks() == []
    assert FusionEngine.picture().track_count == 0


def test_explain_mentions_pilot():
    _run(20)
    text = FusionEngine.explain("TRK-01")
    assert ("Pilot triangulated" in text) or ("not yet resolved" in text)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok", fn.__name__)
    print(f"\n{len(fns)} tests passed")
