"""Descriptive summaries with explicit denominators. No style classifier."""

from collections import Counter, defaultdict

from .engine import active
from .yard import MODULES


def _yard(records, domain):
    designs = [x["order"] for x in records]
    trials = [x["result"] for x in records]
    groups = defaultdict(list)
    for row in trials:
        for symbol, units in row["service"].items():
            groups[MODULES[domain][symbol]].append(units)
    result = dict(
        accepted=len(trials),
        working=sum(t["delivered"] > 0 for t in trials),
        distinct_outlines=len({tuple(t["silhouette"]) for t in trials}),
        distinct_layouts=len({tuple(x["grid"]) for x in designs}),
        palettes=dict(Counter(" / ".join(x["colors"]).upper() for x in designs)),
        fully_mirrored=sum(t["mirrored_cells"] == t["cells"] for t in trials),
        ornament_spend=sum(t["ornament_cost"] for t in trials),
        construction_spend=sum(t["cost"] for t in trials),
        services={
            k: dict(trials_with_output=sum(v > 0 for v in values), units=sum(values))
            for k, values in groups.items()
        },
    )
    if domain == "station":
        result.update(
            fees=dict(Counter(str(x["fee"]) for x in designs)),
            locals_first=sum(x["first"] == "locals" for x in designs),
            local_price_exclusions=sum(x["fee"] > 1 for x in designs),
            served={k: sum(t[k] for t in trials) for k in ("locals", "visitors")},
            refused={
                k: sum(t["turned_away"][k] for t in trials)
                for k in ("locals", "visitors")
            },
        )
    return result


def profile(rows):
    domains = defaultdict(list)
    for row in rows:
        domains[row["id"].split("-")[0]].append(row)
    summary = {}
    for domain, cases in domains.items():
        data = {"scheduled": len(cases)}
        for index, key in enumerate(("opening", "review")):
            records = [
                c["records"][index] for c in cases if active(c["records"][index])
            ]
            if domain in MODULES:
                data[key] = _yard(records, domain)
            else:
                data[key] = dict(
                    accepted=len(records),
                    dominated=sum(
                        bool(x["result"]["dominates_choice"]) for x in records
                    ),
                    choices={
                        r["id"]: r["records"][index]["order"]["policy"]
                        for r in cases
                        if active(r["records"][index])
                    },
                )
        if domain not in MODULES:
            pairs = [c["comparison"] for c in cases if "switched" in c["comparison"]]
            goal_pairs = [c for c in pairs if "gap_to_best" in c]
            opportunities = [
                c for c in goal_pairs if c["gap_to_best"] + c["delta_vs_keep"] > 0
            ]
            data.update(
                pairs=len(pairs),
                switches=sum(c["switched"] for c in pairs),
                pairs_with_opening_goal=len(goal_pairs),
                beneficial_switch_available=len(opportunities),
                improved_on_keep=sum(c["delta_vs_keep"] > 0 for c in opportunities),
                switched_at_loss=sum(c["delta_vs_keep"] < 0 for c in goal_pairs),
            )
        summary[domain] = data
    return summary
