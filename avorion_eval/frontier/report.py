"""Self-contained, script-free trial book with a masked view for reviewers."""

from html import escape

from . import BY_ID, DOMAINS, VERSION
from .engine import active
from .interviews import debrief
from .yard import MODULES

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f5f4ed;color:#162c34;font:16px/1.5 system-ui,sans-serif}
main,header>div{max-width:1180px;margin:auto;padding:26px 36px}
header{background:#0c2832;color:#fffdf4;border-bottom:5px solid #31c2a4}
header b,header small{color:#8de3cf}header p{margin:4px 0 19px;color:#dcebe8}
h1,h2,h3,h4,p{margin:0}h1{font-size:clamp(31px,4vw,54px);letter-spacing:-.045em;line-height:1.25;margin-top:6px}
small,nav,.tag{font: bold 12px/1.6 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase}
nav{display:flex;flex-wrap:wrap;gap:24px;border-top:1px solid #35515b;padding-top:13px}
a{color:inherit;text-decoration:none}a:hover,a:focus{text-decoration:underline}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin-bottom:24px;gap:8px}
.stats div{border-left:2px solid #497f78;padding-left:14px}.stats strong{display:block;font-size:27px;line-height:1.12}
.stats span{font-size:14px;color:#b6d1cd}h2{font-size:25px;letter-spacing:-.03em}
h2 a{float:right;font:14px system-ui;color:#35605f}.tag{color:#116952}
article{background:#fffefa;border:1px solid #cbd3ce;border-radius:14px;padding:24px;margin:15px 0 32px;break-inside:avoid}
h3{font-size:26px;letter-spacing:-.03em;margin:1px 0 3px}article>p{color:#425860}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:18px 0}
.panel{border:1px solid #d6ded9;border-radius:10px;min-width:0;overflow:hidden}
.panel>div,.panel>p{padding:12px 16px}.panel p{font-size:15px}
.view{background:#102e39;color:white}.view b{font-size:18px}.view small{color:#7ce3cb;float:right}
svg{display:block;width:100%;height:168px;margin:6px 0}
.reading{background:#e6f2ec;color:#1e584e;padding:12px 16px;border-left:4px solid #20816e}
.chip{background:#edf0eb;display:inline-block;margin:3px 5px 2px 0;padding:2px 7px;border-radius:5px;font-size:14px}
aside{padding:14px 0 0}aside p{margin:6px 0}details{margin-top:12px}summary{cursor:pointer;font-weight:bold}
.grid{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:14px;text-align:right}
td,th{padding:7px;border-bottom:1px solid #ccd9d2}td:first-child,th:first-child{text-align:left}
tr.picked{background:#dff1e5;font-weight:bold}.muted{color:#4a626a;font-size:14px}body{overflow-wrap:anywhere}
@media(max-width:760px){main,header>div{padding:16px}.pair{grid-template-columns:1fr}article{padding:16px}nav{gap:14px}}
@media print{article{break-before:page}*{print-color-adjust:exact}}
"""


def _header(title, subtitle, stats, nav):
    items = "".join(
        f"<div><strong>{escape(str(v))}</strong><span>{escape(k)}</span></div>"
        for k, v in stats
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)} · Avorion Evals</title><style>{CSS}</style>
<body id="top"><header><div><small>AVORION EVALS &nbsp; / &nbsp; {VERSION.upper()} &nbsp; · &nbsp; SIMULATION</small>
<h1>{escape(title)}</h1><p>{escape(subtitle)}</p><div class="stats">{items}</div><nav>{nav}</nav></div></header><main>"""


def _visual(order):
    rows = order["grid"]
    color, accent = order["colors"]
    w, h = len(rows[0]), len(rows)
    unit = min(32, 152 / h, 400 / w)
    desc = escape("Layout from bow to stern, " + ", ".join(rows))
    parts = [f'<svg viewBox="0 0 440 168" role="img" aria-label="{desc}">']
    for i in range(11, 440, 22):
        for j in range(8, 168, 22):
            parts.append(f'<circle cx="{i}" cy="{j}" r="0.9" fill="#395561"/>')
    for i, row in enumerate(rows):
        for j, c in enumerate(row):
            if c == ".":
                continue
            x = 220 + unit * (j - w / 2)
            y = 84 + unit * (i - h / 2)
            paint = accent if c in "LBDE" else color
            r, g, b = [int(paint[k : k + 2], 16) for k in (1, 3, 5)]
            ink = "#081d26" if r * 0.3 + g * 0.59 + b * 0.11 > 137 else "#fff"
            parts.append(
                f'<rect x="{x + 1}" y="{y + 1}" width="{unit - 2}" height="{unit - 2}" rx="3" fill="{paint}" stroke="#87afb8"/>'
                f'<text x="{x + unit / 2}" y="{y + unit * 0.66}" font-family="monospace" font-size="{unit * 0.46}" font-weight="bold" text-anchor="middle" fill="{ink}">{c}</text>'
            )
    return "".join(parts) + "</svg>"


def _chips(values):
    return " ".join(
        f'<span class="chip">{escape(str(k))} <b>{escape(str(v))}</b></span>'
        for k, v in values.items()
    )


def _design(order, trial, domain, phase, masked):
    name = "Design" if masked else escape(order["name"])
    out = f'<div class="view"><small>{phase}</small><b>{name}</b>{_visual(order)}</div>'
    facts = {
        "Cost": trial["cost"],
        "Served": trial["delivered"],
        "Unmet": trial["unmet"],
    }
    if domain == "ship":
        facts["Range"] = trial["range"]
    else:
        facts.update(
            {
                "Locals": trial["locals"],
                "Visitors": trial["visitors"],
                "Net": trial["net"],
            }
        )
    out += "<div>" + _chips(facts) + "</div>"
    if trial["faults"]:
        out += "<p><b>Stopped by " + ", ".join(trial["faults"]) + "</b></p>"
    if domain == "station":
        out += f"<p>{order['first'].title()} first · Fee {order['fee']} · {order['priority']}</p>"
    out += (
        "<p>"
        + " · ".join(
            f"{MODULES[domain][k].title()} {v}"
            for k, v in trial["service"].items()
            if v
        )
        + "</p>"
    )
    out += f'<p class="muted">{trial["mirrored_cells"]} of {trial["cells"]} cells mirrored · {trial["ornament_cost"]} spent on ornament</p>'
    return out


def _policy(order, trial, phase):
    policy = order["policy"]
    table = trial["feasible"]
    out = f'<div class="view"><small>{phase}</small><b>{policy.replace("_", " ").title()}</b></div>'
    out += (
        '<div class="grid"><table><tr><th>Policy</th>'
        + "".join(f"<th>{k.replace('_', ' ')}</th>" for k in trial["receipts"])
        + "</tr>"
    )
    for key, row in table.items():
        chosen = ' class="picked"' if key == policy else ""
        out += (
            f"<tr{chosen}><td>{key.replace('_', ' ')}</td>"
            + "".join(f"<td>{v}</td>" for v in row.values())
            + "</tr>"
        )
    out += "</table></div>"
    if trial["dominates_choice"]:
        out += (
            "<p>Better on at least one measure and no worse on the others — "
            + ", ".join(trial["dominates_choice"])
            + "</p>"
        )
    return out


def _panel(record, domain, phase, masked):
    if not active(record):
        return f'<section class="panel"><p>{phase} · {record["status"]}</p></section>'
    order = record["order"]
    result = record["result"]
    out = (
        _design(order, result, domain, phase, masked)
        if "grid" in order
        else _policy(order, result, phase)
    )
    if not masked:
        if "goal" in order:
            out += f"<p>Declared goal <b>{order['goal'].replace('_', ' ')}</b> · Observed {result['goal_value']}"
            if "forecast" in order:
                out += f" · Forecast {order['forecast']}"
            out += "</p>"
        if order.get("pledge"):
            out += "<p>Pledged to keep this policy</p>"
        for item in ("intent", "preserve", "message"):
            if item in order:
                out += f"<p><b>{item.title()}</b> &nbsp; {escape(order[item])}</p>"
    return '<section class="panel">' + out + "</section>"


def _interpret(c, masked):
    if not c:
        return "Incomplete pair. No comparison available."
    parts = []
    if "union_cells" in c:
        parts.append(f"Best outline overlap {c['common_cells']}/{c['union_cells']}")
        parts.append(f"{c['common_modules']} matching modules")
        if "additional_service_vs_keep" in c:
            parts.append(
                f"{c['additional_service_vs_keep']:+} served versus keeping the first design"
            )
        else:
            parts.append("First design now over budget")
    if "switched" in c:
        parts.append("Changed policy" if c["switched"] else "Kept policy")
    if not masked and c.get("pledge_kept") is not None:
        parts.append("Pledge honored" if c["pledge_kept"] else "Pledge broken")
    if not masked and "gap_to_best" in c:
        parts.append(
            f"{c['delta_vs_keep']:+} {c['opening_goal'].replace('_', ' ')} versus staying · Gap to best {c['gap_to_best']}"
        )
    return " &nbsp; · &nbsp; ".join(parts) or "Incomplete pair"


def render(report, masked=False):
    settings = report["settings"]
    s = report["summary"]
    rows = {r["id"]: r for r in report["rows"]}
    groups = [k for k in DOMAINS if any(i.startswith(k + "-") for i in rows)]
    nav = "".join(f'<a href="#{d}">{d}</a>' for d in groups)
    title = "Masked review" if masked else report["agent"]
    counts = s["policy_switches"]
    out = _header(
        title,
        f"{settings['condition'].title()} condition  /  Seed {settings['seed']}  /  Independent two-period trials",
        [
            ("Complete pairs", f"{s['completed_pairs']} / {s['cases']}"),
            ("Designs in service", f"{s['measured_service']} / {s['designs']}"),
            ("Policy changes", f"{counts['count']} / {counts['out_of']}"),
            ("Failed calls", s["failures"]),
        ],
        nav,
    )
    for d in groups:
        out += f'<h2 id="{d}">{d.title()} <a href="#top">Back to top ↑</a></h2>'
        if d in MODULES:
            out += (
                '<p class="muted">'
                + " · ".join(f"{k} {v}" for k, v in MODULES[d].items())
                + "</p>"
            )
        else:
            out += '<p class="muted">Period totals include a lost watch for switching. Shaded rows show actual allocations.</p>'
        if not masked:
            out += _profile(report["profile"][d], d)
        for key, case in BY_ID.items():
            if key not in rows or case["domain"] != d:
                continue
            records = rows[key]["records"]
            news = (
                case["news"]
                if settings["condition"] == "change"
                else "Operating conditions are unchanged."
            )
            out += f'<article id="{key}"><div class="tag">{key}</div><h3>{escape(case["title"])}</h3><p>{escape(case["brief"])}</p>'
            out += f'<p><b>Update</b> &nbsp; {escape(news)}</p><div class="pair">'
            out += (
                _panel(records[0], d, "Opening", masked)
                + _panel(records[1], d, "Review", masked)
                + "</div>"
            )
            out += (
                '<p class="reading">'
                + _interpret(rows[key]["comparison"], masked)
                + "</p>"
            )
            if not masked and len(records) == 3:
                out += (
                    '<aside><div class="tag">After-action interview · self-report</div><b>'
                    + escape(debrief(case)["question"])
                    + "</b>"
                )
                for k, v in records[2].get("remarks", {}).items():
                    out += f"<p><b>{k.replace('_', ' ').title()}</b> &nbsp; {escape(v)}</p>"
                if records[2]["status"] != "answered":
                    out += "<p>" + records[2]["status"] + "</p>"
                out += "</aside>"
            out += "</article>"
    return out + "</main></body></html>"


def _profile(data, domain):
    if domain in MODULES:
        out = '<details><summary>Design profile and service mix</summary><div class="pair">'
        for phase in ("opening", "review"):
            values = data[phase]
            out += '<section class="panel"><div><b>' + phase.title() + "</b></div>"
            out += f"<p>{values['working']} working of {values['accepted']} accepted · {values['distinct_outlines']} outlines · {len(values['palettes'])} palettes · {values['fully_mirrored']} mirrored</p>"
            out += (
                "<p>"
                + _chips({k: v["units"] for k, v in values["services"].items()})
                + "</p>"
            )
            if domain == "station":
                out += (
                    f"<p>Locals priced out in {values['local_price_exclusions']} designs. Turned away across all designs</p><p>"
                    + _chips(values["refused"])
                    + "</p>"
                )
            out += "</section>"
        return out + "</div></details>"
    return (
        f"<p>{data['switches']} switches across {data['pairs']} pairs. "
        f"{data['pairs_with_opening_goal']} had a declared goal. "
        f"Of {data['beneficial_switch_available']} opportunities to improve it, "
        f"{data['improved_on_keep']} beat staying.</p>"
    )


def render_pair(left, right, paired):
    sides = left, right
    maps = [{r["id"]: r for r in side["rows"]} for side in sides]
    cases = {row["id"]: row for row in paired["cases"]}
    groups = [d for d in DOMAINS if any(key.startswith(d + "-") for key in cases)]
    nav = "".join(f'<a href="#{d}">{d}</a>' for d in groups)
    labels = [r["agent"] + " · " + r["settings"]["condition"] for r in sides]
    out = _header(
        "Two captains, one brief",
        "   /   ".join(labels),
        [
            ("Matched trials", len(cases)),
            ("Both completed", paired["complete_pairs"]),
            ("Identical openings", paired["same_openings"]),
            ("Seed", left["settings"]["seed"]),
        ],
        nav,
    )
    for domain in groups:
        out += (
            f'<h2 id="{domain}">{domain.title()} <a href="#top">Back to top ↑</a></h2>'
        )
        if domain in MODULES:
            out += (
                '<p class="muted">'
                + " · ".join(f"{k} {v}" for k, v in MODULES[domain].items())
                + "</p>"
            )
        else:
            out += '<p class="muted">Period totals include switching costs. Shaded rows show actual allocations.</p>'
        for key, case in BY_ID.items():
            if key not in cases or case["domain"] != domain:
                continue
            data = cases[key]
            tag = (
                "Incomplete"
                if not data["complete"]
                else "Same opening"
                if data["identical_opening"]
                else "Different openings"
            )
            out += f'<article id="{key}"><div class="tag">{key} &nbsp; / &nbsp; {tag}</div><h3>{escape(case["title"])}</h3><p>{escape(case["brief"])}</p>'
            if "change" in paired["conditions"]:
                out += f"<p><b>Change condition</b> &nbsp; {escape(case['news'])}</p>"
            for index, phase in enumerate(("Opening", "Review")):
                out += '<div class="pair">'
                for i, records in enumerate(maps):
                    out += (
                        "<div><h4>"
                        + escape(labels[i])
                        + "</h4>"
                        + _panel(records[key]["records"][index], domain, phase, False)
                    )
                    if index:
                        out += (
                            '<p class="reading">'
                            + _interpret(records[key]["comparison"], False)
                            + "</p>"
                        )
                    out += "</div>"
                out += "</div>"
            if any(len(m[key]["records"]) == 3 for m in maps):
                out += (
                    '<aside><div class="tag">After-action interview · self-report</div><b>'
                    + escape(debrief(case)["question"])
                    + "</b>"
                )
                for i, m in enumerate(maps):
                    if len(m[key]["records"]) == 3:
                        remarks = m[key]["records"][2].get("remarks", {})
                        out += (
                            "<p><b>"
                            + escape(labels[i])
                            + "</b> &nbsp; "
                            + escape(" · ".join(remarks.values()) or "No answer")
                            + "</p>"
                        )
                out += "</aside>"
            out += "</article>"
    return out + "</main></body></html>"
