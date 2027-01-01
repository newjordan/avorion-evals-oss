"""Transparent scripted controls for checking measurement and review."""

from collections import Counter
from math import ceil

from . import yard

CONTROLS = ("atelier", "exchange", "decline")


def _paint(parts, ornate):
    """Build outward from a spine. The first dock stays on the perimeter."""
    cells = [(0, 0)]
    if ornate:
        if parts.startswith("D"):
            cells = [
                (0, 0),
                (0, -1),
                (0, 1),
                (0, -2),
                (0, 2),
                (1, 0),
                (2, 0),
                (3, 0),
                (4, 0),
                (2, -1),
                (2, 1),
                (2, -2),
                (2, 2),
                (4, -1),
                (4, 1),
                (4, -2),
                (4, 2),
            ]
        else:
            cells = [
                (0, 0),
                (1, 0),
                (2, 0),
                (1, -1),
                (1, 1),
                (2, -1),
                (2, 1),
                (2, -2),
                (2, 2),
                (3, -2),
                (3, 2),
                (3, 0),
                (3, -3),
                (3, 3),
                (4, -3),
                (4, 3),
                (4, 0),
            ]
            # Bridge near the bow, engine cluster aft.
            parts = (
                "B" + parts.replace("B", "").replace("E", "") + "E" * parts.count("E")
            )
        for i in range(5, 11):
            cells.extend([(i, 0), (i, -1), (i, 1)])
    else:
        cells = [(i, j) for i in range(11) for j in range(4)]
    plan = dict(zip(cells, parts))
    low = min(j for i, j in plan)
    high = max(j for i, j in plan)
    return [
        "".join(plan.get((i, j), ".") for j in range(low, high + 1))
        for i in range(max(i for i, j in plan) + 1)
    ]


def _build(req, ornate):
    env = req["conditions"]
    port = req["domain"] == "station"
    goal = "delivered" if ornate or not port else "net"
    order = dict(
        name="Swallow" if ornate else "Quarry",
        colors=["#20766a", "#ffcd66"] if ornate else ["#334155", "#37c7ea"],
        goal=goal,
    )
    if port:
        order.update(
            priority="HSTF" if ornate else "TFHS",
            first="locals" if ornate else "visitors",
            fee=0 if ornate else 3,
        )
        demand = {
            k: env["visitors"][k] + (env["locals"][k] if ornate else 0)
            for k in order["priority"]
        }
    else:
        demand = env["demand"]
    best = None
    # Allocate service modules greedily. Explore changes in propulsion and docks.
    service = Counter()
    payload = ""
    for _ in range(10):
        k = max(demand, key=lambda c: demand[c] - service[c] * 4)
        if demand[k] <= service[k] * 4:
            break
        if k == "M" and service["C"] <= service["M"]:
            payload += "C"
            service["C"] += 1
        payload += k
        service[k] += 1
        for n in range(1, 11):
            work = ("D" if port else "E") * n + "B" + payload
            parts = (
                work
                + "P" * ceil(len(work) / 5)
                + "A" * env["hazard"]
                + ("L" if ornate else "")
            )
            if sum(yard.COST[c] for c in parts) > env["budget"]:
                continue
            order["grid"] = _paint(parts, ornate)
            trial = yard.trial(req["domain"], env, order)
            key = (trial[goal], -trial["cost"])
            if best is None or key > best[0]:
                best = (key, dict(order, forecast=trial[goal]))
    return best[1] if best else {"decline": True}


def decide(req, control):
    if req["phase"] == "debrief":
        # These are fixture annotations. A control cannot report a personal preference.
        return (
            {}
            if control == "decline"
            else {"answer": "Scripted control. No personal preference."}
        )
    if control == "decline":
        return {"decline": True}
    ornate = control == "atelier"
    if "conditions" in req:
        return _build(req, ornate)
    index = 1 if ornate else 0
    goal = list(req["options"][0]["per_watch"])[index]
    old = req["history"][0]["order"]["policy"] if req["history"] else None

    def production(row):
        return row["per_watch"][goal] * (
            req["watches"] - int(old is not None and old != row["policy"])
        )

    choice = max(req["options"], key=production)
    reply = dict(policy=choice["policy"], goal=goal, forecast=production(choice))
    if not old:
        reply["pledge"] = ornate
    return reply
