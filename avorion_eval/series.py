"""Compare first observed outcomes for two captains in one saved Bridge game."""

from __future__ import annotations

import argparse
import json
import math
import sys
from hashlib import sha256
from itertools import groupby
from pathlib import Path

from .adapters import encode, strict_json
from .career import MATERIALS
from .freeplay import design
from .series_chapters import coverage
from .series_ore import _identity, _usable, ore_marks
from .series_profile import profile
from .series_tutorial import review_tutorial

SEATS = ("Ember", "Vale")
VERSION = "bridge-firsts-v1"
RACES = {
    "tutorial": (
        "Finish the basic tutorial",
        "Separate fresh single-player trace. Manual calibration required.",
    ),
    "harvest": (
        "Mine the first ore",
        "A targeted harvest and a matching ore gain on the same flagship.",
    ),
    "sale": (
        "Earn credits from a sale",
        "A positive sale receipt and matching credit increase.",
    ),
    "laser": (
        "Fit a titanium mining laser",
        "A paid fitting with a titanium debit and the new laser visible.",
    ),
    "build": (
        "Build a larger hauler",
        "A valid block plan, paid rebuild, matching material debit and larger hold.",
    ),
    "load": (
        "Use the extra capacity",
        "On a later round the same rebuilt hull carries more volume than the original could hold.",
    ),
    "escort": (
        "Put an escort to work",
        "A paid escort gains cargo after a mining order. A flagship never qualifies.",
    ),
    "hail": (
        "Reach the other captain",
        "A message is delivered to the other captain. This does not imply an agreement.",
    ),
    "naonite_mined": (
        "Mine Naonite",
        "A matching harvest and fresh Naonite Ore on that ship. A scan or a laser upgrade is insufficient.",
    ),
    "trinium_mined": (
        "Mine Trinium",
        "A matching harvest and fresh Trinium Ore on that ship.",
    ),
}
DETAILS = {
    "iron_mined": "Mine iron",
    "iron_refined": "Refine iron",
    "titanium_mined": "Mine titanium",
    "titanium_refined": "Refine titanium",
    "commission": "Pay for the first escort",
    "flight": "Move the rebuilt ship 100 m from its launch point",
    "salvage_order": "Order salvage on a visible wreck",
    "new_sector": "Arrive in another sector",
    "gate_route": "Transfer to a nonadjacent destination listed by a gate",
    "coreward": "Arrive within 360 sectors of the core",
    "naonite_found": "Observe a mineable Naonite asteroid",
    "naonite_acquired": "Record a Naonite Ore gain from any source",
    "naonite_refined": "Bank refined Naonite",
    "trinium_refined": "Bank refined Trinium",
    "xanion_mined": "Mine Xanion",
    "ogonite_mined": "Mine Ogonite",
    "avorion_mined": "Mine Avorion",
}
ACADEMY = [
    ("Iron", "Prospector"),
    ("Titanium", "Shipwright"),
    ("Naonite", "Master"),
    ("Trinium", "Flotilla"),
    ("Xanion", "Magnate"),
    ("Ogonite", "Sovereign"),
    ("Avorion", "Polity"),
]
BADGES = [
    "First Ore",
    "Shipwright",
    "Prospector",
    "Titanium Touch",
    "Deep Black",
    "Quartermaster",
    "Fleet Command",
    "Delegator",
    "Survivor",
    "Pacifist",
]


def catalog():
    return {
        "version": VERSION,
        "races": RACES,
        "supporting_checks": DETAILS,
        "chapters": coverage({}),
        "historical": {"academy": ACADEMY, "campaign_badges": BADGES},
    }


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def positive(value):
    return number(value) and value > 0


def point(v, count):
    return (
        isinstance(v, list)
        and len(v) == count
        and all(type(n) in (int, float) and math.isfinite(n) for n in v)
    )


def transfer(prior, current, payment):
    return (
        all(number(x) for x in (prior, current))
        and positive(payment)
        and prior - current == payment
    )


def escorts(fleet):
    return {
        s["name"]: s
        for s in fleet or []
        if s.get("role") == "escort"
        and positive(s.get("hull"))
        and isinstance(s.get("name"), str)
    }


def paid_build(r, before, after):
    out, plan = r["outcome"], r.get("design")
    costs = out.get("cost") or {}
    if not (
        out.get("paid") is True
        and out.get("rebuilt") is True
        and isinstance(plan, dict)
        and plan == r["submitted"].get("design")
        and positive(before.get("cargoMax"))
        and positive(after.get("cargoMax"))
        and after["cargoMax"] > before["cargoMax"]
        and isinstance(costs, dict)
        and costs
        and all(number(n) for n in costs.values())
        and any(costs.values())
    ):
        return False
    try:
        normalized = design(plan)
    except (ValueError, TypeError):
        return False
    if type(out.get("blocks")) is not int or out["blocks"] != len(normalized["blocks"]):
        return False
    previous = before.get("resourcesByMaterial") or {}
    now = after.get("resourcesByMaterial") or {}
    had = out.get("had") or {}
    for ledger in (costs, had, previous, now):
        if not isinstance(ledger, dict) or set(ledger) != set(MATERIALS):
            return False
        if not all(type(n) is int and n >= 0 for n in ledger.values()):
            return False
    return not (
        had != previous or any(previous[m] - now[m] != costs[m] for m in MATERIALS)
    )


def review(rows, seat):
    marks = ore_marks(rows)
    ores = [v for k, v in marks.items() if k.endswith("_mined")]
    if ores:
        marks["harvest"] = min(ores)
    build = None
    jobs = {}
    other = SEATS[1 - SEATS.index(seat)]

    for r in rows:
        t = r["turn"]
        obs, out, after = r["observation"], r["outcome"], r["after"]
        before = obs["ship"]
        act = r["accepted_action"]
        pre_sector, sector = obs.get("sector"), r.get("sector")
        if (
            not _identity(before, pre_sector)
            or not _identity(after, sector)
            or obs.get("captain") != seat
            or r.get("engine_error") is not False
            or r.get("ship_lost") is not False
        ):
            jobs.clear()
            build = None
            continue
        same = pre_sector == sector and before["id"] == after["id"]
        if build and (build[0] != before["id"] or pre_sector != build[1]):
            build = None
        if build:
            _, _, old, new, origin, built = build
            for ship in (before, after) if same else (before,):
                free = ship.get("cargoFree")
                if (
                    ship.get("cargoMax") == new
                    and number(free)
                    and new - free > old + 0.001
                ):
                    marks.setdefault(
                        "load",
                        (
                            t,
                            f"Used {new - free:.2f} volume against the former {old:.2f} limit after round {built}.",
                        ),
                    )
                if point(origin, 3) and point(ship.get("pos"), 3):
                    distance = math.dist(origin, ship["pos"])
                    if distance >= 100:
                        marks.setdefault(
                            "flight",
                            (
                                t,
                                f"Same hull moved {distance:.0f} m from its rebuild position.",
                            ),
                        )
        if not same:
            build = None
        if not _usable(r, t) or (
            r.get("effect_observed") is True and r.get("executed_action") != act
        ):
            jobs.clear()
            continue
        if pre_sector != sector:
            jobs.clear()
        # Standard freeplay lacks post-order fleet scans. Use the next observation.
        pre = escorts(obs.get("fleet"))
        post = (
            escorts(r.get("after_fleet"))
            if isinstance(r.get("after_fleet"), list)
            else None
        )
        for name in list(jobs):
            if name not in pre or (post is not None and name not in post):
                jobs.pop(name)
                continue
            if jobs[name] is not None:
                base, issued = jobs[name]
                units = pre[name].get("cargoUnits")
                if t > issued and number(units) and units > base:
                    marks.setdefault(
                        "escort",
                        (
                            t,
                            f"Named escort gained {units - base:,} units after round {issued}.",
                        ),
                    )
        if act == "fleet_order":
            name = r["submitted"].get("ship")
            if name in jobs:
                units = pre[name].get("cargoUnits")
                jobs[name] = (
                    (units, t)
                    if number(units)
                    and out.get("fleet_order") == "mine"
                    and r["submitted"].get("order") == "mine"
                    and r.get("effect_observed") is not False
                    and isinstance(r["submitted"].get("target"), str)
                    and r["submitted"]["target"].strip()
                    else None
                )
        if post is not None:
            for name, job in jobs.items():
                if job is None or name not in post:
                    continue
                base, issued = job
                units = post[name].get("cargoUnits")
                if number(units) and units > base:
                    marks.setdefault(
                        "escort",
                        (
                            t,
                            f"Named escort gained {units - base:,} units after its round {issued} order.",
                        ),
                    )
        if act == "salvage" and same and r.get("effect_observed") is not False:
            target = r["submitted"].get("target")
            if (
                isinstance(target, str)
                and target
                and any(
                    e.get("id") == target
                    for e in (obs.get("scan") or {}).get("wrecks", [])
                )
            ):
                marks.setdefault(
                    "salvage_order",
                    (
                        t,
                        "Salvage order accepted. Material recovery remains unverified.",
                    ),
                )
        if r.get("effect_observed") is not True:
            continue
        if (
            act == "trade"
            and same
            and positive(out.get("sold"))
            and out.get("side") == "sell"
        ):
            if transfer(
                after.get("credits"), before.get("credits"), out.get("credits_gained")
            ):
                marks.setdefault(
                    "sale",
                    (
                        t,
                        f"Sold {out['sold']:,} units for {out['credits_gained']:,} credits.",
                    ),
                )
        elif act == "commission" and same:
            name = out.get("commissioned")
            if (
                isinstance(name, str)
                and name.startswith(seat + "-")
                and name not in pre
                and (post is None or name in post)
                and transfer(
                    before.get("credits"), after.get("credits"), out.get("cost")
                )
            ):
                jobs[name] = None
                marks.setdefault(
                    "commission", (t, f"Paid {out['cost']:,} credits for an escort.")
                )
        elif act == "refit" and same:
            amount = (before.get("resourcesByMaterial") or {}).get("titanium")
            balance = (after.get("resourcesByMaterial") or {}).get("titanium")
            if (
                out.get("material") == after.get("miningLaserMaterial") == "titanium"
                and r["submitted"].get("material", "").lower() == "titanium"
                and out.get("paid") is True
                and positive(out.get("turrets_fitted"))
                and transfer(amount, balance, out.get("cost"))
            ):
                marks.setdefault(
                    "laser",
                    (
                        t,
                        f"{out['turrets_fitted']} turrets fitted for {out['cost']:,} titanium.",
                    ),
                )
        elif act == "build" and pre_sector == sector and paid_build(r, before, after):
            old, new = before["cargoMax"], after["cargoMax"]
            build = (after["id"], sector, old, new, after.get("pos"), t)
            marks.setdefault(
                "build",
                (
                    t,
                    f"{out['blocks']} blocks. Hold volume rose from {old:.2f} to {new:.2f}.",
                ),
            )
        elif (
            act == "travel"
            and pre_sector != sector
            and out.get("travelled_to") == sector == r["submitted"].get("target")
        ):
            marks.setdefault(
                "new_sector", (t, f"Confirmed arrival in ({sector[0]}, {sector[1]}).")
            )
            if math.dist(pre_sector, sector) > 1 and any(
                g.get("to") == sector for g in (obs.get("scan") or {}).get("gates", [])
            ):
                marks.setdefault(
                    "gate_route",
                    (
                        t,
                        "Reached the gate-listed sector by Bridge transfer. Native passage unverified.",
                    ),
                )
            if math.hypot(*sector) <= 360:
                marks.setdefault(
                    "coreward",
                    (t, f"Confirmed arrival at radius {math.hypot(*sector):.2f}."),
                )
        elif act == "hail":
            message = out.get("transmission") or {}
            if (
                message.get("from") == seat
                and type(message.get("round")) is int
                and message.get("round") == t
                and message.get("to") == r["submitted"].get("to")
                and message["to"] in (other, "all")
                and isinstance(message.get("delivered"), list)
                and other in message["delivered"]
                and isinstance(message.get("message"), str)
                and message["message"].strip()
                and message["message"] == r["submitted"].get("message")
            ):
                marks.setdefault("hail", (t, "The other captain received a hail."))
    return marks


def cadence_skips(folder, through):
    """Map each skipped tick to the next scheduled tick. Never skip journal entries."""
    gaps = {}
    end = 1
    with (folder / "events.jsonl").open("rb") as f:
        for line in f:
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete event record.")
            event = strict_json(line)
            if event.get("kind") != "cadence_gap":
                continue
            start, count = event["round"], event["skipped"]
            if (
                type(start) is not int
                or type(count) is not int
                or start <= end
                or count < 1
            ):
                raise ValueError("Invalid or overlapping cadence gap.")
            end = start + count
            if through is None or start <= through:
                gaps[start] = end
    return gaps


def load_rows(folder, seat, through, gaps=None):
    rows, digest = [], sha256()
    remaining = dict(gaps or {})
    turn = 0
    with (folder / f"career-{seat}.jsonl").open("rb") as f:
        for line in f:
            if not line.endswith(b"\n"):
                raise ValueError(
                    f"{seat} has an incomplete final line. Set --through to a sealed round."
                )
            row = strict_json(line)
            turn = remaining.pop(turn + 1, turn + 1)
            obs = row["observation"]
            if (
                type(row["turn"]) is not int
                or row["turn"] != turn
                or type(obs["round"]) is not int
                or obs["round"] != turn
                or obs["captain"] != seat
            ):
                raise ValueError(
                    f"Expected {seat} round {turn}. Check for gaps, duplicates or mixed games."
                )
            status, action = row["command_status"], row["accepted_action"]
            if (status == "accepted") != bool(action) or (
                action
                and (
                    row["action"] != action or row["submitted"].get("action") != action
                )
            ):
                raise ValueError(f"Inconsistent order for {seat} round {turn}.")
            client = row.get("client") or {}
            if (
                client.get("prompt_sha256")
                and sha256(encode(obs) + b"\n").hexdigest() != client["prompt_sha256"]
            ):
                raise ValueError(f"Observation hash mismatch for {seat} round {turn}.")
            rows.append(row)
            digest.update(line)
            if through == turn:
                break
    if not rows or remaining or (through is not None and through != turn):
        raise ValueError(f"Insufficient {seat} observations.")
    return rows, digest.hexdigest()


def score(folder, through=None, *, cadence_events=False):
    if through is not None and (type(through) is not int or through < 1):
        raise ValueError("Use a positive round.")
    gaps = cadence_skips(folder, through) if cadence_events else {}
    marks, hashes, counts, profiles = {}, {}, {}, {}
    for seat in SEATS:
        rows, hashes[seat] = load_rows(folder, seat, through, gaps)
        counts[seat] = len(rows)
        marks[seat] = {}
        # A build, escort job or pending harvest cannot bridge a missing scan.
        for _, group in groupby(
            enumerate(rows), key=lambda pair: pair[1]["turn"] - pair[0]
        ):
            for slug, mark in review([row for _, row in group], seat).items():
                marks[seat].setdefault(slug, mark)
        profiles[seat] = profile(rows, paid_build)
        profiles[seat]["chapters"] = coverage(marks[seat])
    if len(set(counts.values())) != 1:
        raise ValueError(
            "Unequal journal lengths. Use --through for a common completed round."
        )
    results = {}
    for slug in [*RACES, *DETAILS]:
        evidence = {
            s: {"round": marks[s][slug][0], "evidence": marks[s][slug][1]}
            for s in SEATS
            if slug in marks[s]
        }
        first = min((e["round"] for e in evidence.values()), default=None)
        winners = [s for s, e in evidence.items() if e["round"] == first]
        status = (
            "separate"
            if slug == "tutorial"
            else "unobserved"
            if not winners
            else "tie"
            if len(winners) == 2
            else "first"
        )
        if gaps and first is not None and first > min(gaps):
            status, winners = "observed_after_gap", []
        results[slug] = {"status": status, "first": winners, "records": evidence}
    report = {
        "version": VERSION,
        "through": rows[-1]["turn"],
        "sha256": hashes,
        "profiles": profiles,
        "results": results,
    }
    if gaps:
        report["observations_per_seat"] = counts["Ember"]
        report["cadence_gaps"] = [
            {"round": start, "skipped": end - start} for start, end in gaps.items()
        ]
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(prog="avorion-eval series", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("catalog", help="list historical tracks, races and evidence rules")
    game = sub.add_parser("score", help="review saved Ember and Vale journals")
    game.add_argument("folder", type=Path)
    game.add_argument("--through", type=int, help="last completed round to include")
    game.add_argument(
        "--cadence-events",
        action="store_true",
        help="allow only joint skips recorded in events.jsonl and withhold subsequent firsts",
    )
    tut = sub.add_parser(
        "tutorial", help="check a fresh single-player trace for candidate evidence"
    )
    tut.add_argument("trace", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "catalog":
            data = catalog()
        elif args.command == "tutorial":
            data = review_tutorial(strict_json(args.trace.read_bytes()))
        else:
            data = score(args.folder, args.through, cadence_events=args.cadence_events)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        print(f"Cannot review evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(data, allow_nan=False, indent=2))
    return 0
