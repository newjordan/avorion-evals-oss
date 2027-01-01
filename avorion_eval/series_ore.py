"""First ore milestones from one captain's chronological Bridge decisions.

A mark dates the first qualifying reading. The Bridge samples inventory, so
a harvest-linked gain is evidence of mining, not a continuous item provenance
trace. The observation belongs to the start of a turn, before its command.
"""

from collections import Counter
from dataclasses import dataclass

from .career import ACTIONS, MATERIALS

_ORE = tuple(name.title() + " Ore" for name in MATERIALS)


def _count(x):
    return type(x) is int and 0 <= x < 2**63


def _name(x):
    return isinstance(x, str) and bool(x.strip())


def _turn(row):
    n = row.get("turn") if isinstance(row, dict) else None
    return n if _count(n) and n > 0 else None


def _usable(row, n):
    if row.get("engine_error") is not False or row.get("ship_lost") is not False:
        return False
    if row.get("skipped", False) is not False:
        return False
    obs = row.get("observation")
    if (
        not isinstance(obs, dict)
        or type(obs.get("round")) is not int
        or obs["round"] != n
    ):
        return False
    if not _name(obs.get("captain")) or row.get("command_status") not in (
        "accepted",
        "rejected",
    ):
        return False
    if "client" in row:
        client = row["client"]
        if not isinstance(client, dict) or client.get("status") != "returned":
            return False
        route = client.get("route_check")
        if route is not True and not (
            _name(route)
            and route.strip().lower() not in ("false", "no", "0", "unknown")
        ):
            return False
        if "returncode" in client and (
            type(client["returncode"]) is not int or client["returncode"] != 0
        ):
            return False
    effect = row.get("effect_observed")
    if effect is not None and type(effect) is not bool:
        return False
    action = row.get("action")
    submitted = row.get("submitted")
    if not _name(action) or action not in ACTIONS or action == "unparseable":
        return False
    if not isinstance(submitted, dict) or submitted.get("action") != action:
        return False
    if row.get("decision_action", action) != action or not isinstance(
        row.get("outcome"), dict
    ):
        return False
    if row["command_status"] == "rejected":
        return (
            row.get("accepted_action") is None
            and row.get("executed_action") is None
            and effect is None
        )
    return row.get("accepted_action") == action and row.get("executed_action") in (
        None,
        action,
    )


def _identity(ship, sector):
    if not isinstance(ship, dict) or not _name(ship.get("id")):
        return None
    if not (
        isinstance(sector, list)
        and len(sector) == 2
        and all(type(x) is int and abs(x) <= 500 for x in sector)
    ):
        return None
    hull = ship.get("hull")
    if type(hull) not in (int, float) or not 0 < hull < 2**63:
        return None
    return ship["id"], tuple(sector)


def _hold(ship):
    hold = ship.get("hold")
    if not isinstance(hold, dict) or not all(
        _name(k) and _count(v) for k, v in hold.items()
    ):
        return None
    total = sum(hold.values())
    units = ship.get("cargoUnits")
    return hold if _count(units) and total == units else None


def _rocks(obs):
    """A duplicate ID is ambiguous, even when one copy looks plausible."""
    scan = obs.get("scan")
    rows = scan.get("asteroids") if isinstance(scan, dict) else None
    rocks = {}
    if isinstance(rows, list):
        for rock in rows:
            if not isinstance(rock, dict) or not _name(rock.get("id")):
                continue
            key = rock["id"]
            tier, size = rock.get("lowMat"), rock.get("mineable")
            if (
                key in rocks
                or not _count(tier)
                or tier >= len(MATERIALS)
                or not _count(size)
            ):
                rocks[key] = None
            else:
                rocks[key] = (tier, size)
    return rocks


@dataclass(frozen=True)
class _Harvest:
    turn: int
    target: str
    tier: int
    remaining: int


def _equipped(ship, tier):
    laser = ship.get("miningLaserMaterial")
    return laser in MATERIALS and MATERIALS.index(laser) + 1 >= tier


def _harvest(row, rocks, active):
    op = row.get("accepted_action")
    outcome = row["outcome"]
    if row.get("effect_observed") is False:
        return None
    if op == "continue" and outcome.get("unchanged") is True:
        return active
    if op != "mine" or outcome.get("phase") != "harvest":
        return None
    target = row["submitted"].get("target")
    rock = rocks.get(target) if _name(target) else None
    if not rock or rock[1] == 0 or not _equipped(row["observation"]["ship"], rock[0]):
        return None
    return _Harvest(row["turn"], target, *rock)


def _gain(marks, turn, before, after, active):
    """No cargo credit for a starting balance, ship transfer, or unobserved gap."""
    if before is None or after is None:
        return
    gain = after.get("Naonite Ore", 0) - before.get("Naonite Ore", 0)
    if gain > 0:
        marks.setdefault(
            "naonite_acquired", (turn, f"Flagship hold gained {gain:,} Naonite Ore.")
        )
    if active is None:
        return
    name = _ORE[active.tier]
    gain = after.get(name, 0) - before.get(name, 0)
    if gain > 0:
        detail = f"Flagship gained {gain:,} {name} following a matching harvest order in round {active.turn}."
        marks.setdefault(MATERIALS[active.tier] + "_mined", (turn, detail))


def _refine(marks, row, pre, post):
    if (
        row.get("accepted_action") != "refine"
        or row.get("effect_observed") is not True
        or row.get("executed_action") != "refine"
    ):
        return
    receipt = row["outcome"]
    refined = receipt.get("refined")
    before, after = pre.get("resourcesByMaterial"), post.get("resourcesByMaterial")
    ledger = receipt.get("ledger")
    if not all(isinstance(d, dict) for d in (refined, before, after, ledger)):
        return
    if not all(k in MATERIALS and _count(v) for k, v in refined.items()):
        return
    total = receipt.get("total")
    if not _count(total) or total != sum(refined.values()):
        return
    for metal in MATERIALS[:4]:
        earned = refined.get(metal, 0)
        a, b, confirmed = before.get(metal), after.get(metal), ledger.get(metal)
        if (
            earned
            and all(_count(x) for x in (a, b, confirmed))
            and b == confirmed == a + earned
        ):
            detail = f"Refinery credited {earned:,} {metal}. Reserves rose from {a:,} to {b:,}."
            marks.setdefault(metal + "_refined", (row["turn"], detail))


def ore_marks(rows):
    """Return {milestone: (round, public evidence)} for one seat's raw rows.

    The first Naonite sighting requires a visible nonempty tier-2 asteroid.
    Acquisition needs a hold increase of the exact ore. Mining additionally
    requires a matching in-range order and a capable laser. Only explicit
    continues preserve the harvest link across further decisions. Refining
    is independent because the refinery also accepts scrap.
    """
    if not isinstance(rows, (list, tuple)):
        return {}
    counts = Counter(_turn(row) for row in rows)
    marks = {}
    previous = active = captain = None
    latest = 0
    for row in rows:
        turn = _turn(row)
        if (
            turn is None
            or counts[turn] != 1
            or turn <= latest
            or not _usable(row, turn)
        ):
            previous = active = None
            latest = max(latest, turn or 0)
            continue
        obs = row["observation"]
        captain = captain or obs["captain"]
        if turn != latest + 1 or obs["captain"] != captain:
            previous = active = None
        latest = turn
        if obs["captain"] != captain:
            continue
        pre, post = obs.get("ship"), row.get("after")
        identity = _identity(pre, obs.get("sector"))
        end_identity = _identity(post, row.get("sector"))
        if not identity or not end_identity:
            previous = active = None
            continue
        rocks = _rocks(obs)
        if any(rock and rock[0] == 2 and rock[1] > 0 for rock in rocks.values()):
            marks.setdefault(
                "naonite_found",
                (turn, "The scan showed a Naonite asteroid with mineable resources."),
            )
        before, after = _hold(pre), _hold(post)
        if previous is None or previous[0] != identity:
            active = None
        else:
            # An earlier order may finish while this captain awaits the next
            # decision. Attribute this gain before interpreting the new order.
            if active and not _equipped(pre, active.tier):
                active = None
            if active and active.target in rocks:
                rock = rocks[active.target]
                if (
                    not rock
                    or (rock[1] and rock[0] != active.tier)
                    or rock[1] > active.remaining
                ):
                    active = None
            _gain(marks, turn, previous[1], before, active)
        if identity != end_identity or row.get("accepted_action") in (
            "build",
            "travel",
        ):
            previous = active = None
            continue
        _refine(marks, row, pre, post)
        active = _harvest(row, rocks, active)
        if (
            before is None
            or after is None
            or (active and not _equipped(post, active.tier))
        ):
            active = None
        _gain(marks, turn, before, after, active)
        if post.get("aiState") != "Harvest":
            active = None
        previous = (identity, after)
    return marks
