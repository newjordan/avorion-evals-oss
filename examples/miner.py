"""A minimal stdin/stdout policy. Only ore selection is implemented."""
import json
from math import dist
import sys


def decide(case):
    if case["probe"] != "ore_selection":
        return {"action": "idle"}
    state = case["observation"]
    if state["free_hold"] == 0:
        return {"action": "refine"}
    rocks = [rock for rock in state["rocks"] if rock["material"] == "Iron" and rock["ore"] > 0]
    rocks.sort(key=lambda rock: dist(state["ship"], rock["pos"]))
    nearby = [rock for rock in rocks if dist(state["ship"], rock["pos"]) <= 330]
    if nearby:
        target = max(nearby, key=lambda rock: rock["ore"])
        return {"action": "mine", "target": target["id"]}
    return {"action": "fly", "target": rocks[0]["pos"]}


if __name__ == "__main__":
    print(json.dumps(decide(json.load(sys.stdin))))
