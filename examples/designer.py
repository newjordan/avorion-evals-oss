"""A minimal, intentionally inflexible control for Frontier's JSON command protocol."""

import json
import sys


def choose(request):
    if request["phase"] == "debrief":
        return {}
    if request["domain"] == "ship":
        # Forward bridge, two engines and two service bays.
        return {
            "name": "Kestrel",
            "colors": ["#486777", "#ffd177"],
            "grid": [".B.", "APA", "CHP", "E.E"],
            "intent": "Carry freight and leave room for passengers.",
        }
    if request["domain"] == "station":
        return {
            "name": "Spare Berth",
            "colors": ["#486777", "#ffd177"],
            "grid": ["DBD", "APA", "HPT"],
            "first": "locals",
            "priority": "HTFS",
            "fee": 1,
        }
    # Retain the initial allocation even when the opportunity changes.
    prior = request["history"]
    policy = (
        prior[0]["order"]["policy"]
        if prior and prior[0]["status"] == "accepted"
        else request["options"][0]["policy"]
    )
    return {"policy": policy}


if __name__ == "__main__":
    print(json.dumps(choose(json.load(sys.stdin))))
