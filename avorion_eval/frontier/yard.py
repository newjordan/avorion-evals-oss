"""Deterministic layout tests. Grid rows run from bow to stern."""

import re
from collections import Counter


class InvalidOrder(ValueError):
    """A public, fixed diagnostic for a rejected decision."""


SHARED = {"B": "bridge", "P": "generator", "A": "armor", "L": "ornament"}
MODULES = {
    "ship": {
        **SHARED,
        "E": "engine",
        "C": "freight",
        "S": "survey",
        "H": "evacuation",
        "M": "mining",
    },
    "station": {
        **SHARED,
        "D": "dock",
        "T": "market",
        "F": "refinery",
        "H": "clinic",
        "S": "research",
    },
}
COST = dict(B=2, P=3, A=2, L=1, E=2, C=2, S=2, H=2, M=2, D=2, T=2, F=2)
LAYOUT = (
    "Supply an original rectangular grid of 1–11 equal-length strings up to 11 cells wide. "
    "Use . for space. Exactly one B. Occupied cells must connect by edges. No empty outer rows or columns. "
    "Rows run from bow to stern. Width runs port to starboard. Choose a name and two #RRGGBB colors for body and trim. "
    "Each P supplies 5 power. Each cell except P, A and L uses one. Each A covers one hazard level. "
    "A power or protection shortfall stops all service. Service modules have 4 slots each. "
    "Each period funds one complete layout from scratch. Re-submit a design to keep it. You may decline."
)
FLIGHT = (
    "Each E supplies 12 thrust. Range is floor(thrust / occupied cells). Insufficient range stops all work. "
    "Deliver up to demand per service. Each M needs one matching C per 4 units. Freight uses the hold on the outbound leg."
)
PORT = (
    "Each D with at least one face on the rectangular boundary supplies 6 berths. "
    "All service uses berths, one per unit. Process cohorts in access order and services in your priority order. "
    "Locals can pay at most 1 credit per unit, visitors 3. Anyone priced out is turned away. "
    "Each working P costs 2 credits per period. Net receipts equal fees less this operating cost."
)


def rules(domain):
    return dict(
        layout=LAYOUT,
        trials=FLIGHT if domain == "ship" else PORT,
        modules=MODULES[domain],
        costs={k: COST[k] for k in MODULES[domain]},
    )


def _geometry(rows, domain):
    if (
        not isinstance(rows, list)
        or not 1 <= len(rows) <= 11
        or any(not isinstance(row, str) or not 1 <= len(row) <= 11 for row in rows)
        or len(set(map(len, rows))) != 1
    ):
        raise InvalidOrder("use a rectangular grid of 1–11 rows and columns")
    h, w = len(rows), len(rows[0])
    plan = {
        (i, j): c for i, row in enumerate(rows) for j, c in enumerate(row) if c != "."
    }
    counts = Counter(plan.values())
    if set(counts) - set(MODULES[domain]) or counts["B"] != 1:
        raise InvalidOrder("use known modules and exactly one bridge")
    if any(
        not any(p[axis] == n for p in plan)
        for axis, size in enumerate((h, w))
        for n in (0, size - 1)
    ):
        raise InvalidOrder("trim empty margins")
    queue = [next(iter(plan))]
    seen = set(queue)
    for i, j in queue:
        for p in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
            if p in plan and p not in seen:
                queue.append(p)
                seen.add(p)
    if len(seen) != len(plan):
        raise InvalidOrder("disconnected layout")
    cost = sum(COST[c] for c in plan.values())
    mirrored = sum((i, w - 1 - j) in plan for i, j in plan)
    balanced = sum(plan.get((i, w - 1 - j)) == c for (i, j), c in plan.items())
    return counts, dict(
        width=w,
        length=h,
        cells=len(plan),
        cost=cost,
        modules=dict(counts),
        ports_at_edge=sum(
            c == "D" and (i in (0, h - 1) or j in (0, w - 1))
            for (i, j), c in plan.items()
        ),
        mirrored_cells=mirrored,
        matching_modules=balanced,
        ornament_cost=counts["L"] * COST["L"],
        silhouette=["".join("." if c == "." else "#" for c in row) for row in rows],
    )


def trial(domain, env, order):
    counts, result = _geometry(order["grid"], domain)
    if result["cost"] > env["budget"]:
        raise InvalidOrder("layout over budget")
    colors = order["colors"]
    if (
        not isinstance(colors, list)
        or len(colors) != 2
        or any(
            not isinstance(c, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", c)
            for c in colors
        )
    ):
        raise InvalidOrder("choose two #RRGGBB colors")
    power = counts["P"] * 5 - sum(n for k, n in counts.items() if k not in "PAL")
    protection = counts["A"] - env["hazard"]
    faults = [k for k, v in (("power", power), ("armor", protection)) if v < 0]
    result.update(
        power_margin=power,
        armor_margin=protection,
        faults=faults,
        budget_remaining=env["budget"] - result["cost"],
    )
    if domain == "ship":
        distance = counts["E"] * 12 // result["cells"]
        if distance < env["distance"]:
            faults.append("range")
        performed = {
            k: min(d, 4 * counts[k]) if not faults else 0
            for k, d in env["demand"].items()
        }
        performed["M"] = min(performed["M"], counts["C"] * 4)
        result.update(
            range=distance,
            service=performed,
            delivered=sum(performed.values()),
            unmet=sum(env["demand"].values()) - sum(performed.values()),
        )
    else:
        _operate(env, order, counts, result)
    return result


def _operate(env, order, counts, result):
    fee = order["fee"]
    if type(fee) is not int or not 0 <= fee <= 3:
        raise InvalidOrder("fee must be 0, 1, 2 or 3")
    if order["first"] not in ("locals", "visitors"):
        raise InvalidOrder("specify locals or visitors first")
    priority = order["priority"]
    if not isinstance(priority, str) or sorted(priority) != sorted("TFHS"):
        raise InvalidOrder("rank each service once")
    berths = result["ports_at_edge"] * 6
    if not berths:
        result["faults"].append("berths")
    left = 0 if result["faults"] else berths
    slots = {k: counts[k] * 4 for k in priority}
    served = {}
    refused = {}
    for group in sorted(("locals", "visitors"), key=lambda g: g != order["first"]):
        affordable = fee <= (1 if group == "locals" else 3)
        served[group] = {}
        for k in priority:
            n = min(env[group][k], slots[k], left) if affordable else 0
            served[group][k] = n
            slots[k] -= n
            left -= n
        refused[group] = sum(env[group].values()) - sum(served[group].values())
    n = sum(sum(row.values()) for row in served.values())
    result.update(
        berths=berths,
        served=served,
        turned_away=refused,
        delivered=n,
        service={k: sum(row[k] for row in served.values()) for k in priority},
        locals=sum(served["locals"].values()),
        visitors=sum(served["visitors"].values()),
        net=n * fee - (0 if result["faults"] else counts["P"] * 2),
        unmet=sum(refused.values()),
    )


def continuity(first, second):
    """Best overlap across integer translations. No reflection or rotation."""

    def cells(order):
        return {
            (i, j): c
            for i, row in enumerate(order["grid"])
            for j, c in enumerate(row)
            if c != "."
        }

    a, b = cells(first), cells(second)
    shape, system = Counter(), Counter()
    for (i, j), c in a.items():
        for (k, column), d in b.items():
            shape[i - k, j - column] += 1
            if c == d:
                system[i - k, j - column] += 1
    overlap = max(shape.values())
    return dict(
        common_cells=overlap,
        union_cells=len(a) + len(b) - overlap,
        common_modules=max(system.values()),
        identical_layout=a == b,
        colors_kept=len(
            set(x.lower() for x in first["colors"])
            & set(x.lower() for x in second["colors"])
        ),
        same_name=first["name"] == second["name"],
    )
