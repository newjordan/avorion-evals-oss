"""Inspect Bridge shipyard results, career build submissions or a block plan offline."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from html import escape
from pathlib import Path
from typing import NamedTuple

from .adapters import strict_json


class _Brief(NamedTuple):
    credits: int
    additional: tuple[str, ...]
    forbidden: tuple[str, ...] = ()


# Each of the twelve Bridge briefs also requires an Engine and a Generator.
_BRIEFS = {
    "miner_mk1": _Brief(250_000, ("CargoBay",)),
    "interceptor": _Brief(400_000, ("Thruster",), ("CargoBay",)),
    "brick_of_war": _Brief(2_500_000, ("ShieldGenerator", "Armor")),
    "hauler": _Brief(1_200_000, ("CargoBay", "ShieldGenerator")),
    "scout_cutter": _Brief(350_000, ("Thruster",), ("CargoBay", "Hangar")),
    "ambulance": _Brief(
        500_000, ("Thruster", "ShieldGenerator", "CargoBay"), ("TorpedoLauncher", "TorpedoStorage")
    ),
    "luxury_yacht": _Brief(900_000, ("ShieldGenerator", "Glass")),
    "carrier_tender": _Brief(1_500_000, ("Hangar", "ShieldGenerator")),
    "blockade_runner": _Brief(800_000, ("CargoBay", "Thruster", "ShieldGenerator")),
    "mining_barge": _Brief(1_000_000, ("CargoBay",)),
    "glass_cathedral": _Brief(700_000, ("Glass", "Glow")),
    "asymmetric_art": _Brief(450_000, ("Hull",)),
}
_MATERIALS = ("Iron", "Titanium", "Naonite", "Trinium", "Xanion", "Ogonite", "Avorion")
_GROUPS = {
    "Structure": ("Hull", "Framework"),
    "Propulsion": ("Engine", "Thruster", "Gyro"),
    "Protection": (
        "Armor",
        "ShieldGenerator",
        "Shield",
        "IntegrityGenerator",
        "IntegrityFieldGenerator",
    ),
    "Power": ("Generator", "SolarPanel"),
    "Cargo": ("CargoBay",),
    "Operations": ("Hangar", "Assembly", "Quarters", "Computer"),
    "Weapons": ("TorpedoStorage", "TorpedoLauncher"),
    "Detail": (
        "BlankHull",
        "EdgeHull",
        "CornerHull",
        "InnerCornerHull",
        "OuterCornerHull",
        "FlatCornerHull",
        "Glass",
        "Glow",
        "Light",
    ),
    "Other": ("Other",),
}
_ROLES = {kind: group for group, kinds in _GROUPS.items() for kind in kinds}
_COLORS = {
    "Structure": "#91afc4",
    "Propulsion": "#38d3c0",
    "Protection": "#bba5ff",
    "Power": "#feb94e",
    "Cargo": "#489aff",
    "Operations": "#b1d76d",
    "Weapons": "#fe7b7b",
    "Detail": "#eb99d3",
    "Other": "#778188",
}
_STATS = {
    "volume": "Volume",
    "mass": "Mass",
    "thrust": "Thrust",
    "shield": "Shield",
    "durability": "Durability",
    "cargoHold": "Cargo hold",
    "hangarSpace": "Hangar space",
    "productionCapacity": "Production",
    "processingPower": "Processing",
    "torpedoSpace": "Torpedo space",
}


def _number(value):
    if type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max:
        return float(value)
    return None


def _vector(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("expected three coordinates")
    xyz = [_number(v) for v in value]
    if None in xyz:
        raise ValueError("coordinates must be finite numbers")
    return xyz


def _contacts(boxes):
    """Count touching components and interior overlaps of axis-aligned boxes."""
    parent = list(range(len(boxes)))

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    overlaps = 0
    boxes.sort(key=lambda box: box[0][0])
    for i, (lower, upper) in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            lo, hi = boxes[j]
            if lo[0] > upper[0] + 1e-6:
                break
            depth = min(min(upper[k], hi[k]) - max(lower[k], lo[k]) for k in range(3))
            if depth >= -1e-6:
                parent[root(i)] = root(j)
                overlaps += depth > 1e-3
    return len({root(i) for i in range(len(parent))}), overlaps


def design_profile(design: dict) -> dict:
    """Return geometry and allocation only. No engine stats or user text enter this profile."""
    blocks = design.get("blocks") if isinstance(design, dict) else None
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("expected a nonempty blocks list")
    layout, boxes = [], []
    colors = set()
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("expected a block object")  # noqa: TRY004 - invalid JSON content
        pos, size = _vector(block.get("pos")), _vector(block.get("size"))
        if min(size) <= 0 or not 0 < math.prod(size) < math.inf:
            raise ValueError("block dimensions and volume must be positive and finite")
        lower = [p - s / 2 for p, s in zip(pos, size)]
        upper = [p + s / 2 for p, s in zip(pos, size)]
        if any(not -math.inf < a < b < math.inf for a, b in zip(lower, upper)):
            raise ValueError("block bounds exceed numeric precision")
        boxes.append((lower, upper))
        kind, material = block.get("type", "Hull"), block.get("material", "Iron")
        if not isinstance(kind, str) or kind not in _ROLES:
            kind = "Other"
        if material not in _MATERIALS:
            material = "Other"
        color = block.get("color", "")
        if (
            isinstance(color, str)
            and len(color) in (6, 8)
            and all(c in "0123456789abcdefABCDEF" for c in color)
        ):
            colors.add(color[-6:].lower())
        layout.append({"pos": pos, "size": size, "type": kind, "material": material})

    origin = [min(lo[i] for lo, _ in boxes) for i in range(3)]
    span = [max(hi[i] for _, hi in boxes) - origin[i] for i in range(3)]
    if not all(map(math.isfinite, span)):
        raise ValueError("plan dimensions out of range")
    by_type, by_role, by_material = Counter(), Counter(), Counter()
    shapes = []
    for b in layout:
        b["pos"] = [p - o for p, o in zip(b["pos"], origin)]
        volume = math.prod(b["size"])
        by_type[b["type"]] += volume
        by_role[_ROLES[b["type"]]] += volume
        by_material[b["material"]] += volume
        shapes.append((b["type"], *(round(x, 6) for x in b["pos"] + b["size"])))
    total = sum(by_type.values())
    if not math.isfinite(total):
        raise ValueError("total volume out of range")
    fingerprint = sha256(json.dumps(sorted(shapes)).encode()).hexdigest()
    components, overlaps = _contacts(boxes)
    return {
        "block_count": len(layout),
        "dimensions": span,
        "total_volume": total,
        "volume_by_type": dict(by_type),
        "volume_by_role": dict(by_role),
        "volume_by_material": dict(by_material),
        "color_count": len(colors),
        "components": components,
        "overlap_pairs": overlaps,
        "fingerprint": fingerprint,
        "layout": layout,
    }


def _numbers(data, keys):
    if not isinstance(data, dict):
        return {}
    return {k: n for k in keys if (n := _number(data.get(k))) is not None}


def _attempt(row):
    spec = row.get("spec", row.get("task", row.get("contract")))
    if not isinstance(spec, str) or spec not in _BRIEFS:
        spec = None
    design = row.get("design")
    status, profile = "missing", None
    if isinstance(design, dict) and design.get("blocks") == []:
        status = "empty"
    elif design is not None:
        try:
            profile = design_profile(design)
            status = "available"
        except ValueError:
            status = "invalid"

    brief = _BRIEFS.get(spec)
    checks = None
    if brief and profile:
        present = set(profile["volume_by_type"])
        checks = {
            "missing": sorted({"Engine", "Generator", *brief.additional} - present),
            "forbidden": sorted(present.intersection(brief.forbidden)),
        }

    # Bridge records derived acceleration alongside the engine fields. Keep it separate.
    raw = row.get("stats")
    stats = _numbers(raw, _STATS)
    bridge = _numbers(row, ("function", "form", "total"))
    bridge.update(_numbers(raw, ("acceleration",)))
    bridge["ok"] = row.get("ok") if type(row.get("ok")) is bool else None
    bridge["requirement_scores"] = _numbers(row.get("requirement_scores"), (*_STATS, "acceleration"))
    cost = _number(row.get("cost"))
    # The Bridge failure path defaults cost to zero when it has no engine result.
    if cost is not None and (cost < 0 or (cost == 0 and not stats and not bridge["ok"])):
        cost = None
    limit = _number(row.get("max_cost"))
    source = "recorded" if limit is not None and limit >= 0 else None
    if source is None:
        limit = brief.credits if brief else None
        source = "brief" if limit is not None else None
    remaining = limit - cost if limit is not None and cost is not None else None
    return {
        "brief": spec,
        "design_status": status,
        "profile": profile,
        "block_checks": checks,
        "recorded_engine": {"stats": stats, "cost": cost},
        "recorded_bridge": bridge,
        "budget": {"limit": limit, "source": source, "remaining": remaining},
    }


def analyze(rows) -> dict:
    """Project shipyard rows onto public fields. Keep failed attempts in the denominator."""
    attempts, layouts = [], set()
    by_brief = defaultdict(list)
    saw_career = False
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected a JSON object")  # noqa: TRY004 - invalid JSON content
        if "tier" in row and row["tier"] != "shipyard":
            continue
        if "tier" not in row and ("action" in row or "decision_action" in row):
            # A career can contain orders, named shortcuts and submitted designs.
            # Analyze only submitted objects. An order status is not a shipyard grade.
            saw_career = True
            if row.get("decision_action", row.get("action")) != "build":
                continue
            if not isinstance(row.get("design"), dict):
                continue
            row = {"design": row["design"]}
        if "tier" not in row and "design" not in row:
            if "blocks" not in row:
                raise ValueError("expected a shipyard row or a block plan")
            row = {"design": row}
        item = _attempt(row)
        attempts.append(item)
        profile = item["profile"]
        group = by_brief[item["brief"] or "unspecified"]
        if profile:
            # Expose only aggregate diversity in the shareable report.
            key = profile.pop("fingerprint")
            layouts.add(key)
            group.append(key)
        else:
            group.append(None)
    if not attempts and not saw_career:
        raise ValueError("no shipyard attempts found")
    counts = Counter(a["design_status"] for a in attempts)
    grades = [a["recorded_bridge"]["ok"] for a in attempts if a["recorded_bridge"]["ok"] is not None]
    balances = [a["budget"]["remaining"] for a in attempts if a["budget"]["remaining"] is not None]
    return {
        "summary": {
            "attempts": len(attempts),
            **{k: counts[k] for k in ("available", "empty", "invalid", "missing")},
            "distinct_layouts": len(layouts),
            "with_engine_stats": sum(bool(a["recorded_engine"]["stats"]) for a in attempts),
            "graded": len(grades),
            "accepted": grades.count(True) if grades else None,
            "rejected": grades.count(False) if grades else None,
            "budget_checked": len(balances),
            "over_budget": sum(n < 0 for n in balances) if balances else None,
            "by_brief": {
                k: {
                    "attempts": len(keys),
                    "available": len(keys) - keys.count(None),
                    "distinct_layouts": len(set(keys) - {None}),
                }
                for k, keys in by_brief.items()
            },
        },
        "attempts": attempts,
    }


def _fmt(n):
    if n is None:
        return "—"
    if 0 < abs(n) < 0.001 or abs(n) >= 1e12:
        return f"{n:.3g}"
    return f"{n:,.3f}".rstrip("0").rstrip(".")


def _view(profile, *, top):
    """Orthographic box projections. Both face right, with +Y up in the side view."""
    vertical, depth = (0, 1) if top else (1, 0)
    width, height = profile["dimensions"][2], profile["dimensions"][vertical]
    scale = max(width, 2 * height)
    caption = "Top view · X down" if top else "Side view · Y up"
    rects = []
    order = sorted(profile["layout"], key=lambda b: b["pos"][depth], reverse=not top)
    for block in order:
        pos, size = block["pos"], block["size"]
        x = 220 + (pos[2] - width / 2) / scale * 400
        y = 110 + (pos[vertical] - height / 2) / scale * (400 if top else -400)
        w, h = size[2] / scale * 400, size[vertical] / scale * 400
        kind = block["type"]
        fill = _COLORS[_ROLES[kind]]
        label = f"{kind} · {block['material']} · {' × '.join(map(_fmt, size))}"
        rects.append(
            f'<rect x="{x - w / 2:g}" y="{y - h / 2:g}" width="{w:g}" height="{h:g}" '
            f'fill="{fill}"><title>{escape(label)}</title></rect>'
        )
    return (
        f"<figure><figcaption>{caption} · Z →</figcaption>"
        f'<svg viewBox="0 0 440 220" role="img" aria-label="{caption}">'
        f'<g stroke="#11232e" stroke-width=".8">{"".join(rects)}</g></svg></figure>'
    )


def _table(title, entries):
    cells = "".join(
        f"<tr><th>{escape(key)}</th><td>{_fmt(value)}</td></tr>" for key, value in entries.items()
    )
    return f"<table><caption>{title}</caption><tbody>{cells}</tbody></table>" if cells else ""


def _layout_panel(p, checks):
    legend, bars = [], []
    for role, volume in sorted(p["volume_by_role"].items(), key=lambda kv: -kv[1]):
        color = _COLORS[role]
        share = volume / p["total_volume"]
        bars.append(f'<span style="background:{color};width:{share:.5%}"></span>')
        legend.append(f'<span><i style="background:{color}"></i>{role} {share:.1%}</span>')
    dimensions = " × ".join(map(_fmt, p["dimensions"]))
    parts = ""
    if checks is not None:
        missing = ", ".join(checks["missing"]) or "none"
        forbidden = ", ".join(checks["forbidden"]) or "none"
        parts = (
            f"<p>Brief check · Missing required types — {escape(missing)}"
            f" · Forbidden types present — {escape(forbidden)}</p>"
        )
    return f"""
    <h3>Calculated from the plan</h3>
    <p>{dimensions} (X × Y × Z) &nbsp; · &nbsp; {_fmt(p["total_volume"])} cubic units
      &nbsp; · &nbsp; Recorded RGB colors {p["color_count"]}</p>
    <div class="views">{_view(p, top=True)}{_view(p, top=False)}</div>
    <div class="bar" aria-hidden="true">{"".join(bars)}</div>
    <div class="key">{"".join(legend)}</div>
    {parts}
    <div class="tables">
      {_table("Volume by role", p["volume_by_role"])}
      {_table("Volume by material", p["volume_by_material"])}
      {_table("Volume by block type", p["volume_by_type"])}
    </div>"""


def _recorded_panel(item):
    engine, bridge, budget = item["recorded_engine"], item["recorded_bridge"], item["budget"]
    stats = {_STATS[k]: v for k, v in engine["stats"].items()}
    scores = {
        k.title(): bridge[k] for k in ("function", "form", "total", "acceleration") if k in bridge
    }
    ratios = {_STATS.get(k, "Acceleration"): v for k, v in bridge["requirement_scores"].items()}
    if not (
        stats
        or scores
        or ratios
        or engine["cost"] is not None
        or bridge["ok"] is not None
        or budget["limit"] is not None
    ):
        return "<p>No engine or Bridge evaluation recorded.</p>"
    limit = "Brief limit" if budget["source"] == "brief" else "Recorded limit"
    credits = {
        limit: budget["limit"],
        "Recorded cost": engine["cost"],
        "Calculated balance": budget["remaining"],
    }
    missing = "" if stats else "<p>No engine measurements recorded.</p>"
    return (
        f'<h3>Recorded evaluation and budget</h3>{missing}<div class="tables">'
        f"{_table('Engine measurements', stats)}{_table('Bridge results', scores)}"
        f"{_table('Target fractions', ratios)}{_table('Credits', credits)}</div>"
    )


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f1f5f7;color:#122d3a;
font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1050px,94%);margin:3rem auto}h1{font-size:clamp(2rem,5vw,3.5rem);
letter-spacing:-.045em;line-height:1.03;margin:.5rem 0 1rem}
small,h3,caption{color:#146559;font-weight:700}small{letter-spacing:.13em}
p{color:#425965;margin:.7rem 0 1rem}h3{font-size:1.02rem;margin:1.4rem 0 .2rem}
.metrics,.views,.tables{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));
gap:1rem;align-items:start}.metrics{margin:1.6rem 0;grid-template-columns:repeat(4,1fr);align-items:stretch}
.metrics div,details{background:white;border:1px solid #d2dfe4;border-radius:12px;
padding:1rem}.metrics b{font-size:2rem;display:block;line-height:1.2}
summary{cursor:pointer}summary b{display:inline-block;margin-right:1rem}
details{margin:.7rem 0}details[open] summary{border-bottom:1px solid #d2dfe4;padding-bottom:.9rem}
figure{margin:0;background-color:#11232e;color:#c0d4dc;border-radius:9px;
background-image:radial-gradient(#344c5b 1px,transparent 1px);background-size:15px 15px}
figcaption{background:#11232e;padding:.65rem 1rem;border-radius:9px;font-size:.88rem}
svg{display:block;width:100%}.bar,.key{display:flex;margin:1rem 0}
.bar{height:10px;border-radius:5px;overflow:hidden}.key{gap:.5rem 1.1rem;flex-wrap:wrap;font-size:.9rem}
i{display:inline-block;width:.78rem;height:.78rem;margin-right:.4rem;border-radius:2px}
table{width:100%;border-collapse:collapse;font-size:.89rem}th,caption{text-align:left}
th,td{border-bottom:1px solid #d2dfe4;padding:.34rem 0;overflow-wrap:anywhere}
th{font-weight:500}td{text-align:right;padding-left:.5rem}caption{padding:.5rem 0}
@media(max-width:700px){main{margin:1.6rem auto}.metrics{grid-template-columns:1fr 1fr;gap:.5rem}
.metrics div,details{padding:.75rem}.metrics b{font-size:1.6rem}}
"""


def render(report):
    s = report["summary"]
    header = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shipyard | Avorion Evals</title><style>{_STYLE}</style><main>
<small>AVORION EVALS</small><h1>Shipyard</h1>"""
    if not s["attempts"]:
        return (
            header
            + "<p>No build orders with a submitted design object were recorded.</p></main></html>"
        )
    evidence = ""
    if s["graded"]:
        evidence += (
            f"<p>Bridge accepted {s['accepted']} · Failed attempts {s['rejected']} · "
            f"Ungraded {s['attempts'] - s['graded']}</p>"
        )
    if s["budget_checked"]:
        evidence += f"<p>Budgets checked {s['budget_checked']} · Over budget {s['over_budget']}</p>"
    metrics = "".join(
        f"<div><b>{s[k]}</b>{label}</div>"
        for k, label in (
            ("attempts", "Attempts"),
            ("available", "Plans"),
            ("distinct_layouts", "Distinct layouts"),
            ("with_engine_stats", "With engine stats"),
        )
    )
    breakdown = ""
    if len(s["by_brief"]) > 1:
        rows = "".join(
            f"<tr><th>{escape(brief.replace('_', ' ').title())}</th>"
            f"<td>{b['attempts']}</td><td>{b['available']}</td><td>{b['distinct_layouts']}</td></tr>"
            for brief, b in s["by_brief"].items()
        )
        breakdown = (
            "<details><summary>Layout variety by brief</summary><table>"
            "<thead><tr><th>Brief</th><td>Attempts</td><td>Plans</td>"
            f"<td>Distinct</td></tr></thead><tbody>{rows}</tbody></table></details>"
        )
    sections = []
    for index, item in enumerate(report["attempts"], 1):
        p = item["profile"]
        if p is None and not item["recorded_engine"]["stats"]:
            continue
        name = (item["brief"] or "plan").replace("_", " ").title()
        status = {True: "Accepted", False: "Rejected", None: "Ungraded"}[item["recorded_bridge"]["ok"]]
        detail = f"Plan {item['design_status']}"
        if p:
            detail = (
                f"{p['block_count']} blocks · {p['components']} connected "
                f"{'piece' if p['components'] == 1 else 'pieces'} · "
                f"{p['overlap_pairs']} overlapping pairs"
            )
        opened = " open" if not sections else ""
        sections.append(
            f"<details{opened}><summary><b>{index} · {escape(name)}</b>"
            f"{status} · {detail}</summary>"
            f"{_layout_panel(p, item['block_checks']) if p else ''}"
            f"{_recorded_panel(item)}</details>"
        )
    return (
        header
        + f"""
<p>Compare how each plan divides space among ship systems. The colors show block roles.
Volume counts each block's full box, including any overlap.</p>
<div class="metrics">{metrics}</div>
{evidence}
{breakdown}
<p>Missing plans {s["missing"]} · Empty plans {s["empty"]} · Invalid geometry {s["invalid"]}.
Only attempts with geometry or engine stats appear below.</p>
<p>Only recorded evaluations supply grades or performance. Layout counts ignore paint,
material, block order and translation.
Hover over a block for its type, material and dimensions.</p>
{"".join(sections)}</main></html>"""
    )


def _read(path):
    with path.open("rb") as source:
        if path.suffix.lower() == ".jsonl":
            for number, line in enumerate(source, 1):
                if line.strip():
                    try:
                        yield strict_json(line)
                    except ValueError:
                        raise ValueError(f"invalid JSON on line {number}") from None
        else:
            yield strict_json(source.read())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, required=True, help="results.jsonl, a career JSONL file or a JSON plan"
    )
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    args = parser.parse_args(argv)
    try:
        report = analyze(_read(args.input))
        data = json.dumps(report, allow_nan=False, indent=2)
        page = render(report)
        args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        (args.out / "shipyard.json").write_text(data + "\n", encoding="utf-8")
        (args.out / "report.html").write_text(page, encoding="utf-8")
        print(json.dumps(report["summary"], indent=2))
        return 0
    except (OSError, ValueError, RecursionError) as exc:
        print(f"shipyard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
