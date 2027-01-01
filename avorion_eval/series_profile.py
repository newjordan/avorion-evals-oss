"""Public observations for a single career. No private text or game identifiers."""

from collections import Counter
from math import hypot

from .series_ore import _identity, _usable
from .shipyard import design_profile


def profile(rows, paid_build):
    visited, contacts, history = set(), set(), []
    changes = returns = toward = orders = lost = 0
    trades = revenue = hails = 0
    start = None
    builds = []
    for r in rows:
        obs, out = r["observation"], r["outcome"]
        pre, post = obs["ship"], r["after"]
        act = r.get("accepted_action")
        if r.get("ship_lost") is True:
            lost += 1
        if (
            r.get("engine_error")
            or r.get("ship_lost")
            or not pre.get("id")
            or not post.get("id")
        ):
            continue
        if not _identity(pre, obs.get("sector")) or not _identity(
            post, r.get("sector")
        ):
            continue
        a, b = tuple(obs["sector"]), tuple(r["sector"])
        if start is None:
            start = a
        visited.add(a)
        for kind, entries in obs.get("scan", {}).items():
            if kind not in ("gates", "stations", "wrecks"):
                continue
            contacts.update((a, kind, v["id"]) for v in entries or [] if v.get("id"))
        if not _usable(r, r["turn"]) or (
            r.get("effect_observed") is True and r.get("executed_action") != act
        ):
            continue
        if (
            act == "travel"
            and r["submitted"].get("target") == list(b)
            and out.get("travelled_to") == list(b)
            and a != b
            and r.get("effect_observed") is True
        ):
            changes += 1
            toward += int(hypot(*b) < hypot(*a))
            returns += int(b in visited)
            history.append([r["turn"], *b])
        visited.add(b)
        if (
            act == "fleet_order"
            and out.get("fleet_order")
            and out["fleet_order"] == r["submitted"].get("order")
        ):
            orders += 1
        if (
            act == "build"
            and r.get("effect_observed") is True
            and paid_build(r, pre, post)
        ):
            p = design_profile(r["design"])
            builds.append(
                {
                    "round": r["turn"],
                    "blocks": p["block_count"],
                    "roles": p["volume_by_role"],
                    "types": sorted(p["volume_by_type"]),
                    "colors": p["color_count"],
                    "materials": sorted(p["volume_by_material"]),
                    "price": out["cost"],
                    "old_hold": pre["cargoMax"],
                    "new_hold": post["cargoMax"],
                    "max_hull": post.get("maxHull"),
                    "old_hull": pre.get("maxHull"),
                }
            )
        if (
            act == "trade"
            and pre["id"] == post["id"]
            and out.get("side") == "sell"
            and r.get("effect_observed") is True
            and out.get("sold", 0) > 0
        ) and (
            post.get("credits", 0) - pre.get("credits", 0)
            == out.get("credits_gained", 0)
            > 0
        ):
            trades += 1
            revenue += out["credits_gained"]
        note = out.get("transmission") or {}
        if (
            act == "hail"
            and note.get("delivered")
            and note.get("from") == obs.get("captain")
            and note.get("to") == r["submitted"].get("to")
            and note.get("message")
            and note["message"] == r["submitted"].get("message")
            and note.get("round") == r["turn"]
        ):
            hails += 1
    return {
        "sectors": len(visited),
        "transfers": changes,
        "revisits": returns,
        "inward": toward,
        "nearest_radius": round(min(hypot(*s) for s in visited), 2)
        if visited
        else None,
        "start": start,
        "arrivals": history,
        "visible_objects": dict(sorted(Counter(c[1] for c in contacts).items())),
        "larger_hulls": builds,
        "sales": trades,
        "gross_credits": revenue,
        "escort_orders": orders,
        "delivered_hails": hails,
        "loss_readings": lost,
        "attacks": sum(r.get("accepted_action") == "attack" for r in rows),
        "scan_gaps": sum(r.get("engine_error") is True for r in rows),
    }
