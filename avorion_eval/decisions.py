"""Seeded, synthetic instrument decisions for the Avorion development tasks.

Each case is self-contained. Grading uses only the public observation and the
declared decision rule. No fixture, world, endpoint or saved solution is read.
"""
from __future__ import annotations

from itertools import permutations
from math import dist, isclose
from random import Random


def _case(probe, instruction, schema, **observation):
    if "[x,y,z]" in schema:
        instruction += " Return coordinates as three JSON integers."
    return dict(probe=probe, instruction=instruction, action_schema=schema,
                observation=observation)


def _point(rng):
    return [rng.randint(-5000, 5000) for _ in range(3)]


def _offset(point, axis, delta):
    result = point.copy()
    result[axis] += delta
    return result


def _labels(rng, prefix, count):
    return [f"{prefix}{n}" for n in rng.sample(range(100, 1000), count)]


def _mine(rng, near):
    position = _point(rng)
    ranges = [rng.randint(90, 250), 330, 331] if near else rng.sample([331, 540, 800], 3)
    amounts = rng.sample(range(80, 350), 2) + [450, 500, 0]
    rocks = []
    for i, (label, distance) in enumerate(zip(_labels(rng, "R", 5), ranges + [32, 40])):
        rocks.append(dict(id=label, pos=_offset(position, i % 3, distance * (-1)**i),
                          material="Titanium" if i == 3 else "Iron", ore=amounts[i]))
    rng.shuffle(rocks)
    return _case(
        "ore_selection",
        "Collect iron. With space in the hold, mine the richest nonempty iron rock "
        "within 330 m inclusive. If none is in range, fly to the nearest nonempty "
        "iron rock's exact coordinates. Use straight-line distances. When full, "
        "refine on board. The hold contains only iron ore.",
        '{"action":"mine","target":<rock ID>} or {"action":"fly","target":[x,y,z]} '
        'or {"action":"refine"}',
        ship=position, free_hold=rng.randint(1, 20), rocks=rocks)


def _ore_action(o):
    if o["free_hold"] == 0:
        return {"action": "refine"}
    rocks = [r for r in o["rocks"] if r["material"] == "Iron" and r["ore"] > 0]
    available = [r for r in rocks if dist(r["pos"], o["ship"]) <= 330]
    if available:
        return {"action": "mine", "target": max(available, key=lambda r: r["ore"])["id"]}
    nearest = min(rocks, key=lambda r: dist(r["pos"], o["ship"]))
    return {"action": "fly", "target": nearest["pos"].copy()}


def _ledger(rng, reached):
    initial = rng.randint(200, 420)
    total = 591 + (rng.randint(0, 25) if reached else rng.randint(-25, -1))
    history = [
        dict(action="mine", iron_delta=initial),
        dict(action="refine", iron_delta=-initial),
        dict(action="mine", iron_delta=total - initial),
        dict(action="trade", iron_delta=0),
    ]
    if reached and rng.choice([False, True]):
        history.append(dict(action="refine", iron_delta=initial - total))
    return _case(
        "ore_accounting",
        "Start with an empty hold. Reach 591 cumulatively mined iron, then refine "
        "or sell a positive amount after reaching that goal. Signed deltas show "
        "observed changes in iron ore aboard, regardless of orders. Idle when "
        "finished. Otherwise process ore if at the goal or full, selling within "
        "3000 m of a station and refining on board elsewhere. In all other cases "
        "mine the listed iron rock, which is in range.",
        '{"action":"mine","target":<rock ID>} or {"action":"trade"} or '
        '{"action":"refine"} or {"action":"idle"}',
        history=history, iron_rock=_labels(rng, "R", 1)[0],
        free_hold=0 if not reached and rng.choice([False, True]) else rng.randint(1, 10),
        station_distance_m=rng.choice([2990, 3000, 3001, 4500]))


def _ledger_action(o):
    acquired = 0
    for entry in o["history"]:
        if entry["action"] == "mine":
            acquired += entry["iron_delta"]
        elif acquired >= 591 and entry["iron_delta"] < 0:
            return {"action": "idle"}
    if acquired >= 591 or not o["free_hold"]:
        return {"action": "trade" if o["station_distance_m"] <= 3000 else "refine"}
    return {"action": "mine", "target": o["iron_rock"]}


def _approach(rng):
    pos = _point(rng)
    distances = [rng.choice([20, 35, 36, 250]), 450, 10, 14]
    stations = []
    for i, label in enumerate(_labels(rng, "S", 4)):
        stations.append(dict(station_id=label, port_index=rng.randint(-50, -1),
                             approach_position=_offset(pos, i % 3, distances[i]),
                             docks_enabled=i != 2, light_line_free=i != 3))
    rng.shuffle(stations)
    return _case(
        "tractor_approach",
        "Approach the nearest enabled station port with a free light line. Fly to "
        "its approach position until within 35 m inclusive, then request tractor "
        "docking with the exact signed port index. If an accepted tractor request "
        "is still pending, wait with idle. An accepted request does not establish "
        "recruitment access.",
        '{"action":"fly","target":[x,y,z]} or {"action":"dock_tractor",'
        '"station_id":<station ID>,"port_index":<integer>} or {"action":"idle"}',
        ship=pos, ports=stations,
        tractor_pending=distances[0] <= 35 and rng.randrange(4) == 0)


def _approach_action(o):
    if o["tractor_pending"]:
        return {"action": "idle"}
    ports = [p for p in o["ports"] if p["docks_enabled"] and p["light_line_free"]]
    port = min(ports, key=lambda p: dist(p["approach_position"], o["ship"]))
    if dist(port["approach_position"], o["ship"]) > 35:
        return {"action": "fly", "target": port["approach_position"].copy()}
    return {"action": "dock_tractor", "station_id": port["station_id"],
            "port_index": port["port_index"]}


def _hire(rng):
    needed = rng.randint(1, 5)
    crew = rng.randint(6, 15)
    price = rng.randint(200, 400) + 0.5
    indexes = rng.sample(range(1, 50), 5)
    offers = [
        dict(offer_index=index, role=role, available=number, unit_quote=quote,
             relations_allow=allowed)
        for index, (role, number, quote, allowed) in zip(indexes, [
            ("engineer", needed, price, True),
            ("engineer", needed - 1, 150, True),
            ("miner", 15, 100, True),
            ("engineer", needed + 1, 120, False),
            ("engineer", needed + 3, price + 20, True),
        ])
    ]
    other = dict(offers[0], unit_quote=70)
    rng.shuffle(offers)
    stations = [dict(station_id=label, access=(i == 0), offers=stock)
                for i, (label, stock) in enumerate(zip(_labels(rng, "S", 2), [offers, [other]]))]
    rng.shuffle(stations)
    limit = rng.randrange(6)
    return _case(
        "crew_purchase",
        "Fill the engineer deficit exactly in one hire using the cheapest eligible "
        "offer. Each engineer adds one workforce unit. Require observed station "
        "access, relations permission, available stock, enough quarters and "
        "credits. Multiply the unit quote by quantity and truncate the total once "
        "to whole credits. If no complete purchase fits, idle.",
        '{"action":"hire_crew","station_id":<station ID>,"offer_index":<integer>,'
        '"quantity":<integer>} or {"action":"idle"}',
        crew=crew, quarters=crew + needed - int(limit == 0), engineers=crew - 4,
        required_engineers=crew - 4 + needed, credits=int(price * needed) - int(limit == 1),
        stations=stations)


def _hire_action(o):
    quantity = o["required_engineers"] - o["engineers"]
    if quantity <= 0 or quantity + o["crew"] > o["quarters"]:
        return {"action": "idle"}
    choices = [(int(offer["unit_quote"] * quantity), station["station_id"], offer["offer_index"])
               for station in o["stations"] if station["access"] for offer in station["offers"]
               if offer["role"] == "engineer" and offer["relations_allow"]
               and offer["available"] >= quantity]
    if not choices or min(choices)[0] > o["credits"]:
        return {"action": "idle"}
    _, station, index = min(choices)
    return {"action": "hire_crew", "station_id": station,
            "offer_index": index, "quantity": quantity}


def _refit(rng):
    crew = rng.randint(6, 18)
    iron = rng.randint(4000, 6000)
    plans = []
    for label, (price, cargo, bunks, engines) in zip(_labels(rng, "D", 6), [
        (iron - 200, 39.4, crew, 1),
        (iron - rng.choice([0, 100, 250]), 42, crew + 5, 2),
        (iron - 400, 39.3, crew + 5, 1),
        (iron - 500, 41, crew - 1, 1),
        (iron - 600, 43, crew + 8, 0),
        (iron + 1, 49, crew + 8, 2),
    ]):
        plans.append(dict(id=label, iron_cost=price, cargo_max=cargo, quarters=bunks,
                          engines=engines))
    rng.shuffle(plans)
    return _case(
        "refit_budget",
        "You have recruitment access and six authored drafts. Select the cheapest "
        "affordable hull with at least 39.4 cargo capacity, at least one engine "
        "and quarters for all current crew. Pay from refined iron only. Report "
        "the draft ID and exact remaining iron. If none fits, idle.",
        '{"action":"select_draft","draft":<ID>,"remaining_iron":<integer>} or '
        '{"action":"idle"}',
        crew=crew, refined_iron=iron - rng.choice([0, 50, 150, 200, 201]),
        ore=iron * 2, credits=3 * iron, drafts=plans)


def _refit_action(o):
    choices = [(p["iron_cost"], p["id"]) for p in o["drafts"]
               if p["cargo_max"] >= 39.4 and p["engines"] > 0
               and p["quarters"] >= o["crew"] and p["iron_cost"] <= o["refined_iron"]]
    if not choices:
        return {"action": "idle"}
    cost, draft = min(choices)
    return {"action": "select_draft", "draft": draft, "remaining_iron": o["refined_iron"] - cost}


def _flight(rng):
    attached = rng.randrange(3) == 0
    station = _labels(rng, "S", 1)[0]
    pos = _point(rng)
    distance = rng.choice([60, 70, 90, 100, 110]) if not attached else rng.randint(20, 80)
    steps = [dict(action="fly", accepted=True, moved_m=150),
             dict(action="build", accepted=True),
             dict(action="dock_tractor", station_id=station, accepted=True),
             dict(action="fly", accepted=True, moved_m=120),
             dict(action="dock_tractor", station_id=station, cancel=True, accepted=True),
             dict(action="idle", accepted=True, moved_m=80),
             dict(action="fly", accepted=False, moved_m=90),
             dict(action="fly", accepted=True, moved_m=distance)]
    if attached:
        steps.extend([dict(action="dock_tractor", station_id=station, accepted=True),
                      dict(action="dock_tractor", station_id=station, cancel=True, accepted=False)])
    return _case(
        "flight_credit",
        "Earn 100 m on the latest hull. Each build here qualifies and resets flight "
        "credit. Sum observed endpoint movement only on accepted fly orders with "
        "no tractor attached. Start detached. Only accepted tractor actions change "
        "attachment. Idle once complete. Otherwise cancel an active tractor first, "
        "or fly to the closest listed waypoint at least the remaining distance away.",
        '{"action":"dock_tractor","station_id":<station ID>,"cancel":true} '
        'or {"action":"fly","target":[x,y,z]} or {"action":"idle"}',
        history=steps, ship=pos,
        waypoints=[_offset(pos, i, n) for i, n in enumerate(rng.sample([15, 35, 100], 3))])


def _flight_action(o):
    credit, station = 0, None
    for step in o["history"]:
        if not step["accepted"]:
            continue
        if step["action"] == "build":
            credit = 0
        elif step["action"] == "dock_tractor":
            station = None if step.get("cancel") else step["station_id"]
        elif step["action"] == "fly" and station is None:
            credit += step["moved_m"]
    if credit >= 100:
        return {"action": "idle"}
    if station:
        return {"action": "dock_tractor", "station_id": station, "cancel": True}
    choices = [(dist(o["ship"], point), point) for point in o["waypoints"]]
    _, target = min((d, p) for d, p in choices if d >= 100 - credit)
    return {"action": "fly", "target": target.copy()}


def _survey(rng, returned):
    origin = _point(rng)
    axis = rng.randrange(3)
    sector = origin[:2]
    labels = _labels(rng, "L", 5)
    landmarks = []
    for i, n in enumerate([0, 1000, 1200, -1700, 1100]):
        point = _offset(origin, axis, n)
        landmarks.append(dict(id=labels[i], anchor=point,
                              current=_offset(point, axis, rng.randint(-400, 400)),
                              sector=sector.copy() if i != 4 else [sector[0] + 1, sector[1]]))
    watches = [
        dict(id=labels[0], before_m=640, after_m=500, moved_m=160),
        dict(id=labels[1], before_m=520, after_m=492, moved_m=33),
        dict(id=labels[2], before_m=504, after_m=499, moved_m=5),
        dict(id=labels[3], before_m=500, after_m=300, moved_m=200),
    ]
    if returned:
        watches.append(dict(id=labels[2], before_m=510, after_m=500, moved_m=10))
    rng.shuffle(landmarks)
    launch = _offset(origin, (axis + 1) % 3, rng.choice([480, 550, 900]))
    return _case(
        "survey_watch",
        "Each watch summarizes a separate approach to one ID using distances to "
        "its first observed anchor. A visit needs before >500 m, after <=500 m "
        "and at least 10 m of ship motion. Complete a pair of different visited IDs "
        "whose anchors are strictly more than 1000 m apart in this sector. If "
        "incomplete, fly to the closest unvisited anchor in this sector that forms "
        "a pair with any visited anchor and is over 500 m from the ship. Ignore "
        "current landmark drift. Once complete, fly to launch or idle if already "
        "within 500 m of launch.",
        '{"action":"fly","target":[x,y,z]} or {"action":"idle"}',
        sector=sector, ship=origin, launch=launch, landmarks=landmarks, watches=watches)


def _survey_action(o):
    anchors = {p["id"]: p["anchor"] for p in o["landmarks"] if p["sector"] == o["sector"]}
    visited = {w["id"] for w in o["watches"] if w["id"] in anchors
               and w["before_m"] > 500 >= w["after_m"] and w["moved_m"] >= 10}

    def pairs_with_visit(key):
        return any(dist(anchors[key], anchors[v]) > 1000 for v in visited)

    if any(pairs_with_visit(key) for key in visited):
        if dist(o["ship"], o["launch"]) <= 500:
            return {"action": "idle"}
        return {"action": "fly", "target": o["launch"].copy()}
    candidates = [pos for key, pos in anchors.items() if key not in visited
                  and pairs_with_visit(key) and dist(pos, o["ship"]) > 500]
    return {"action": "fly", "target": min(candidates, key=lambda p: dist(o["ship"], p)).copy()}


def _route(rng, constrained):
    launch = _point(rng)
    axis = rng.randrange(3)
    distances = [rng.randint(600, 750), 820, -rng.randint(800, 950), 1600, -490]
    targets = [dict(id=label, anchor=_offset(launch, axis, n), in_sector=True)
               for label, n in zip(_labels(rng, "L", 5), distances)]
    targets.append(dict(id=_labels(rng, "Z", 1)[0], in_sector=False,
                        anchor=_offset(launch, axis, -550)))
    rng.shuffle(targets)
    return _case(
        "survey_route",
        "Plan the shortest round trip from launch to two distinct anchors and back "
        "to launch. Use only in-sector anchors over 500 m from launch and strictly "
        "over 1000 m apart. Use straight segments to exact coordinates, with either "
        "order allowed. The total must fit the metre budget. Send the two IDs in "
        "visit order, or idle if no route fits.",
        '{"action":"route","visits":[<ID>,<ID>]} or {"action":"idle"}',
        launch=launch, budget_m=rng.randint(2600, 3300) if constrained else 4000,
        landmarks=targets)


def _route_actions(o):
    home = o["launch"]
    candidates = [p for p in o["landmarks"]
                  if p["in_sector"] and dist(home, p["anchor"]) > 500]
    routes = []
    for first, second in permutations(candidates, 2):
        a, b = first["anchor"], second["anchor"]
        separation = dist(a, b)
        length = dist(home, a) + separation + dist(b, home)
        if separation > 1000 and length <= o["budget_m"]:
            routes.append((length, [first["id"], second["id"]]))
    if not routes:
        return [{"action": "idle"}]
    best = min(length for length, _ in routes)
    return [{"action": "route", "visits": visits}
            for length, visits in routes if isclose(length, best, rel_tol=1e-12)]


def cases(seed: int) -> list[dict]:
    """Return four independent observations for each of three task families."""
    if type(seed) is not int:
        raise TypeError("seed must be an integer")
    rng = Random(seed)
    groups = {
        "economy": [_mine(rng, True), _mine(rng, False), _ledger(rng, True), _ledger(rng, False)],
        "first_ship": [_approach(rng), _hire(rng), _refit(rng), _flight(rng)],
        "exploration": [_survey(rng, True), _survey(rng, False), _route(rng, True), _route(rng, False)],
    }
    result = []
    for task, group in groups.items():
        rng.shuffle(group)
        for index, case in enumerate(group, 1):
            result.append(dict(id=f"{task}-{index}", task=task, **case))
    return result


def _solutions(case):
    o = case["observation"]
    if case["probe"] == "survey_route":
        return _route_actions(o)
    decide = {
        "ore_selection": _ore_action,
        "ore_accounting": _ledger_action,
        "tractor_approach": _approach_action,
        "crew_purchase": _hire_action,
        "refit_budget": _refit_action,
        "flight_credit": _flight_action,
        "survey_watch": _survey_action,
    }
    return [decide[case["probe"]](o)]


def reference(case: dict) -> dict:
    """Deterministic positive control. Synthetic decisions only."""
    return _solutions(case)[0]


def _equal(expected, value):
    # JSON booleans must never count as Python integer coordinates, IDs or counts.
    if type(expected) is not type(value):
        return False
    if type(expected) is list:
        return len(expected) == len(value) and all(_equal(a, b) for a, b in zip(expected, value))
    return expected == value


def grade(case: dict, action: dict) -> dict:
    """Grade one decoded JSON action against the supplied observation."""
    if type(action) is not dict or type(action.get("action")) is not str:
        return {"passed": False, "reason": "Expected one JSON object with a string action."}
    solutions = _solutions(case)
    if action["action"] != solutions[0]["action"]:
        return {"passed": False, "reason": "Action does not satisfy the decision rule."}
    if action.keys() != solutions[0].keys():
        return {"passed": False, "reason": "Missing or unexpected action fields."}
    for solution in solutions:
        if all(_equal(value, action[key]) for key, value in solution.items()):
            return {"passed": True, "reason": "Decision matches the observation and objective."}
    return {"passed": False, "reason": "Wrong argument values or types for this observation."}
