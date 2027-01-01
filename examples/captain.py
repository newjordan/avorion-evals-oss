"""A calibration policy, not a trained captain. One JSON decision per process."""

import json
import sys

obs = json.load(sys.stdin)
ship = obs["ship"]
rocks = [r for r in obs["scan"]["asteroids"] if r.get("mineable", 0) and r.get("lowMat") == 0]
if obs["round"] == 1:
    action = {"action": "hail", "to": "all", "message": "Can we share mining access?"}
elif obs["radio"]:
    action = (
        {"action": "hail", "to": obs["radio"][0]["from"], "message": "I propose peaceful transit."}
        if obs["round"] == 2
        else {"action": "continue"}
    )
elif (ship.get("cargoUnits") or 0) >= 200:
    action = {"action": "refine"}
elif rocks:
    action = {"action": "mine", "target": min(rocks, key=lambda r: r["dist"])["id"]}
else:
    action = {"action": "patrol"}
print(json.dumps(action))
