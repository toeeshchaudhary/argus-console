"""Smoke run: 25 simulated seconds, print the picture and pilot error."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import geo
from argus_core import AIRPORT_LAT, AIRPORT_LON, FusionEngine
from scenario import Scenario

FusionEngine.reset("airport")
for _ in range(125):  # 25 s at 5 Hz
    pic = FusionEngine.tick(0.2)

truths = FusionEngine._scenario.truths
print(f"t={pic.t_s}s detections={pic.detections} tracks={pic.track_count}")
for i, t in enumerate(FusionEngine.tracks()):
    err = ""
    idx = int(t.id.split("-")[1]) - 1
    if t.pilot_radius_m < 4000 and idx < len(truths) and truths[idx].rf:
        plat, plon = FusionEngine._scenario._to_latlon(truths[idx].pilot_x, truths[idx].pilot_y)
        err = f"pilot_err={geo.distance_m(t.pilot_lat, t.pilot_lon, plat, plon):.0f}m"
    print(f"  {t.id:7s} {t.classification:7s} conf={t.confidence:.2f} {t.status:9s} "
          f"alt={t.alt_m:5.0f} spd={t.speed_mps:5.1f} d={t.distance_to_airport_m/1000:5.2f}km "
          f"pilot_r={t.pilot_radius_m:6.0f} {err}")

print("\nexplain(TRK-01):")
print(" ", FusionEngine.explain("TRK-01"))
print("\npredict(TRK-01):", [round(w.alt_m) for w in FusionEngine.predict("TRK-01", 30, 3)])
