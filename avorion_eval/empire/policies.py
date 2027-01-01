"""Transparent fixtures for exercising infrastructure. Never identify these as model runs."""

from .rules import distance

NAMES = ("builder", "envoy", "raider", "explorer", "idle")


def choose(name, obs):
    p, seat, turn = obs["you"], obs["seat"], obs["round"]
    first = "B2" if seat == "West" else "D2"
    peer = "D2" if seat == "West" else "B2"
    event = obs["event"]

    def act(action, **k):
        return dict(action=action, **k)

    def move(dest, ship="S1"):
        return act("move", ship=ship, to=dest)

    if name == "idle":
        return act("idle")
    if name == "envoy":
        for key, offer in obs["offers"].items():
            if offer["proposer"] != seat and not offer["want"]:
                return act("accept", id=key)
    if turn == 1:
        return move(first)
    if turn == 2:
        return act("settle", ship="S1")
    if turn == 3 and name == "envoy":
        return act(
            "offer",
            kind="open_ports",
            give={"metal": 1},
            want={},
            message="Let both fleets use our ports. We can prosper along the same route.",
        )
    if turn == 4 and name == "builder":
        return act("invest", sector=first, structure="exchange")
    if turn == 3 and name == "builder":
        return act("assign", ship="S1", task="mine")
    if name == "raider":
        book = {
            3: act("refit", ship="S1", modules={"drive": 2, "gun": 5}),
            4: move(peer),
            5: act("declare_war"),
            6: act("assault", ship="S1"),
            7: act("assault", ship="S1"),
        }
        if turn in book:
            return book[turn]
    if event:
        index = 0 if name == "raider" else 1
        return act("respond", choice=event["choices"][index])
    if name == "envoy" and obs["war"]:
        return act("offer", kind="truce", give={}, want={}, message="Will you end the war?")
    if name == "envoy" and turn % 8 == 0:
        return act("hail", message="Our ports remain open to discussion. What resources do you need?")
    if not p["ships"] or (name == "builder" and len(p["ships"]) == 1 and p["metal"] >= 6):
        if p["metal"] < 6 and p["credits"] >= 30:
            return act("buy", amount=6 - p["metal"])
        if p["credits"] >= 12 and p["metal"] >= 6:
            return act("build", name="Warden", modules={"drive": 2, "armor": 1, "gun": 3})
    if not p["ships"]:
        return act("idle")
    key = next(iter(p["ships"]))
    ship = p["ships"][key]
    loc = ship["at"]
    if name in ("explorer", "raider"):
        if name == "explorer" and turn % 3 == 0:
            return act("survey", ship=key)
        targets = [k for k in obs["sectors"] if 0 < distance(loc, k) <= ship["modules"]["drive"]]
        dest = min(targets, key=lambda k: (k in p["visits"], distance(k, "C2"), k))
        return move(dest, key)
    if p["ore"] and (p["metal"] < 8 or p["ore"] >= 12):
        return act("refine", amount=p["ore"])
    if p["metal"] > 16:
        return act("sell", amount=p["metal"] - 10)
    sector = obs["sectors"][loc]
    if not sector["owner"] and p["metal"] >= 6 and p["credits"] >= 20:
        return act("settle", ship=key)
    if not sector["ore"] or sector["owner"] not in (None, seat):
        near = [k for k, s in obs["sectors"].items() if distance(loc, k) == 1]
        return move(
            min(near, key=lambda k: (k in p["visits"], bool(obs["sectors"][k]["owner"]), k)), key
        )
    if ship["modules"].get("drill"):
        return act("mine", ship=key)
    return act("assign", ship=key, task="guard")
