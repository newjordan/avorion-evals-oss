"""Minimal external policy for the independent Empire decision protocol."""

import json
import sys

request = json.load(sys.stdin)
ships = request["you"]["ships"]
if request["event"]:
    order = {"action": "respond", "choice": request["event"]["choices"][-1]}
elif ships:
    ship = next(iter(ships))
    origin = ships[ship]["at"]
    if (
        request["sectors"][origin]["owner"] is None
        and request["you"]["metal"] >= 6
        and request["you"]["credits"] >= 20
    ):
        order = {"action": "settle", "ship": ship}
    else:
        step = 1 if origin[0] < "E" else -1
        order = {"action": "move", "ship": ship, "to": chr(ord(origin[0]) + step) + origin[1]}
else:
    order = {"action": "idle"}
json.dump(order, sys.stdout)
