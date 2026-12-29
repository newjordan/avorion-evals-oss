"""Render an offline decision run as a self-contained, script-free HTML report."""

from collections import Counter, defaultdict
from html import escape
import json
import math


# Only these constants, never arbitrary model output, become HTML class names.
_STATES = {
    "pass": ("passed", "Passed"),
    "fail": ("failed", "Failed"),
    "invalid": ("invalid", "Invalid reply"),
    "error": ("errors", "Provider error"),
}


def _text(value):
    return escape(str(value).encode("utf-8", "backslashreplace").decode("utf-8"))


def _json(value):
    return _text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True))


def _task(name):
    return _text(name.replace("_", " ").replace("-", " "))


def _case(row):
    case = row["case"]
    status = row["status"]
    label = _STATES[status][1]
    ms = row["elapsed_ms"]
    if type(ms) not in (float, int) or not math.isfinite(ms) or ms < 0:
        raise ValueError("Invalid elapsed time")
    elapsed = f"{ms / 1000:,.2f} s" if ms >= 1000 else f"{ms:,.3f} ms"
    title = _task(case.get("probe") or case["task"])
    reason = _text(row["reason"])
    preview = reason
    detail = ""
    if status == "pass":
        preview = f'<code>{_text(json.dumps(row["action"], ensure_ascii=False))}</code>'
        detail = f'<h3>Assessment</h3><p>{reason}</p>'
    comparison = ""
    if status != "pass" and "probe" in case:
        from .decisions import reference
        comparison = f'<h3>One valid response</h3><pre>{_json(reference(case))}</pre>'
    contract = ""
    if case.get("action_schema"):
        contract = f'<h3>Action format</h3><pre>{_text(case["action_schema"])}</pre>'
    return f"""
    <details class="{status}">
      <summary>
        <b class="state">{label}</b>
        <span><strong class="task">{title}</strong><small>{_text(case['id'])}</small></span>
        <span class="reason">{preview}</span>
        <span class="time">{elapsed}</span>
      </summary>
      <div class="inspection">
        {detail}
        <h3>Instruction</h3><p>{_text(case['instruction'])}</p>
        {contract}
        <div class="pair">
          <div><h3>Observation</h3><pre>{_json(case['observation'])}</pre></div>
          <div><h3>Agent action</h3><pre>{_json(row['action'])}</pre>{comparison}</div>
        </div>
      </div>
    </details>"""


def _breakdown(task, counts):
    segments = "".join(
        f'<i class="{key}" style="flex:{counts[key]}"></i>'
        for key in _STATES if counts[key]
    )
    cells = "".join(f"<td>{counts[key]}</td>" for key in _STATES)
    return f"""
    <tr><th scope="row"><span class="task">{_task(task)}</span>
      <span class="bar" aria-hidden="true">{segments}</span></th>{cells}</tr>"""


def render(result: dict) -> str:
    """Render the supplied decisions in run order. Reject inconsistent totals."""
    rows = result["results"]
    counts = Counter()
    tasks = defaultdict(Counter)
    for row in rows:
        status = row["status"]
        if status not in _STATES:
            raise ValueError("Unknown decision status")
        counts[status] += 1
        tasks[row["case"]["task"]][status] += 1
    expected = {"total": len(rows)}
    expected.update({field: counts[key] for key, (field, _) in _STATES.items()})
    if any(result["counts"].get(key) != n for key, n in expected.items()):
        raise ValueError("Decision counts disagree with case results")

    seed = result["seed"]
    schedule_label = (f"{len(seed)} seeds" if isinstance(seed, list) else f"Seed {_text(seed)}")
    agent = _text(result["agent"])
    version = f' · v{_text(result["version"])}' if result.get("version") else ""
    issues = len(rows) - counts["pass"]
    notice = ""
    if counts["error"]:
        notice = (
            '<p class="warning"><strong>Incomplete run.</strong> '
            'Provider errors count toward the total and are listed separately from agent failures.</p>'
        )
    if not rows:
        notice = '<p class="warning">No decisions recorded.</p>'
    header = "".join(
        f'<th scope="col"><span class="state {key}">{label}</span></th>'
        for key, (_, label) in _STATES.items()
    )
    body = "".join(_breakdown(name, c) for name, c in tasks.items())
    totals = "".join(f"<td>{counts[key]}</td>" for key in _STATES)
    cases = "".join(_case(row) for row in rows)
    toggle = ""
    if issues and counts["pass"]:
        toggle = f"""
        <input type="checkbox" id="issues">
        <label for="issues">Only show issues ({issues})</label>"""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{agent} · Avorion Evals</title>
<style>{_CSS}</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="brand">
      <svg aria-hidden="true" viewBox="0 0 38 38" width="38" height="38" fill="none" stroke="#79e1c1" stroke-width="1.8">
        <circle cx="19" cy="19" r="13"/>
        <ellipse cx="19" cy="19" rx="20" ry="5" transform="rotate(-38 19 19)"/>
        <circle cx="30" cy="12" r="3" fill="#79e1c1"/>
      </svg>
      Avorion Evals <span>Offline decision report</span>
    </div>
    <div class="hero">
      <div><small>Agent</small><h1>{agent}</h1><p>{schedule_label} &nbsp; / &nbsp; {len(tasks)} tasks</p></div>
      <div class="score"><small>Cases passed</small><div>{counts['pass']} <span>/ {len(rows)}</span></div></div>
    </div>
  </div>
</header>
<main class="wrap">
  {notice}
  <section>
    <h2>Task results</h2>
    <p>Each case tests one decision on supplied observations. These scores do not measure live gameplay.</p>
    <table aria-label="Case outcomes by task">
      <thead><tr><th scope="col">Task</th>{header}</tr></thead>
      <tbody>{body}</tbody>
      <tfoot><tr><th scope="row">Total</th>{totals}</tr></tfoot>
    </table>
  </section>
  <section class="cases">
    <h2>Case review</h2>{toggle}
    <div class="list">{cases}</div>
  </section>
</main>
<footer class="wrap">Suite SHA-256 <code>{_text(result['suite_sha256'])}</code><br>Schema <code>{_text(result['schema'])}</code>{version}</footer>
</body>
</html>
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#122433;--quiet:#4c6271;--line:#d9e2e6;--mono:ui-monospace,"SFMono-Regular",Consolas,monospace}
body{margin:0;background:#f6f8fa;color:var(--ink);font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.wrap{max-width:1100px;padding:0 32px;margin:auto}
header{background:#0e2232;color:white;border-bottom:3px solid #79e1c1}
.brand,.hero{display:flex;align-items:center;gap:12px}
.brand{font-size:18px;font-weight:650;padding:20px 0;border-bottom:1px solid #344857}
.brand span,small,h3{font:600 12px/1.5 var(--mono);text-transform:uppercase;letter-spacing:.09em}
.brand span{margin-left:auto;color:#c7d7df;text-align:right}
.hero{padding:30px 0 36px;justify-content:space-between}
.hero small{color:#9fe6d3}
h1,h2,h3,p{margin:0}
h1,h2,.score div{letter-spacing:-.035em;line-height:1.15}
h1{font-size:clamp(26px,3.2vw,40px);margin:6px 0 10px}
.hero p,.score span{color:#c0d1dd}
.score{text-align:right;white-space:nowrap;padding-left:20px}
.score div{font-size:52px;font-weight:650}
.score span{font-size:26px;font-weight:400}
.warning{margin-top:24px;background:#fff2da;color:#704210;padding:12px 16px;border-left:4px solid #cf8016}
section{margin:32px 0}
h2{font-size:23px}
h2+p{margin-top:8px;color:var(--quiet)}
table,.list{background:white;margin-top:18px;border-spacing:0;border:1px solid var(--line);border-radius:10px;overflow:hidden}
table{width:100%;table-layout:fixed;text-align:center}
th,td{padding:14px 8px;border-bottom:1px solid var(--line)}
th:first-child{text-align:left;width:38%;padding-left:20px}
thead,tfoot{background:#edf2f5;font-weight:650}
thead,.state{font-size:13px;font-weight:650}
tfoot *{border-bottom:none}
.task{text-transform:capitalize}
.bar{display:flex;width:88%;height:6px;margin:6px 0 2px;border-radius:3px;overflow:hidden;gap:2px}
.pass{--color:#0c866e}
.fail{--color:#d24c44}
.invalid{--color:#b77412}
.error{--color:#7452a6}
.bar i,.state:before{background:var(--color)}
.state:before{display:inline-block;content:"";width:9px;height:9px;border-radius:50%;margin-right:7px}
.cases{display:grid;grid-template-columns:1fr auto auto;align-items:center}
input{accent-color:#0c866e;width:17px;height:17px;margin-right:7px}
label{font-size:14px;cursor:pointer}
.list{grid-column:1/-1;min-width:0}
#issues:checked~.list details.pass{display:none}
details+details{border-top:1px solid var(--line)}
summary{display:grid;grid-template-columns:14px 126px minmax(110px,1fr) 2fr 78px;gap:16px;padding:17px 20px;align-items:center;cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:"";display:block;border:solid var(--quiet);border-width:0 2px 2px 0;width:7px;height:7px;transform:rotate(-45deg)}
details[open] summary:before{transform:rotate(45deg)}
summary:hover,details[open] summary{background:#edf6f5}
summary:focus-visible,input:focus-visible{outline:3px solid #126b99;outline-offset:-3px}
summary small{display:block;color:var(--quiet);font:12px/1.5 var(--mono);letter-spacing:0;text-transform:none}
.reason{font-size:14px;white-space:pre-wrap}
.reason code{font-size:13px}
.time{text-align:right;color:var(--quiet);font:12px var(--mono)}
.inspection{padding:20px;border-top:1px solid var(--line)}
h3{margin:0 0 6px;color:var(--quiet)}
.inspection p{white-space:pre-wrap;margin-bottom:16px}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px}
pre+h3{margin-top:18px}
pre{margin:0;padding:14px;background:#f2f5f7;border-radius:5px;font:13px/1.55 var(--mono);white-space:pre-wrap}
footer.wrap{padding-bottom:32px;font-size:13px;color:var(--quiet)}
code{color:var(--ink)}
@media(max-width:780px){
  .wrap{padding:0 16px}
  .brand{font-size:16px;gap:8px}
  .brand span{max-width:120px;font-size:10px}
  .hero{align-items:flex-start;flex-direction:column;padding:22px 0}
  .score{display:flex;align-items:center;gap:12px;padding:0}
  .score div{font-size:32px}
  .score span{font-size:21px}
  th,td{padding:10px 3px;font-size:13px}
  th:first-child{padding-left:10px;width:30%}
  thead .state{font-size:12px;line-height:1.25;display:block}
  thead .state:before{display:block;margin:0 auto 5px}
  summary{padding:14px;grid-template-columns:14px 1fr auto;gap:6px 10px}
  summary span:nth-child(2),.reason{grid-column:2/-1}
  .time{grid-area:1/3}
  .pair{grid-template-columns:1fr}
  .inspection{padding:14px}
}
@media(max-width:480px){
  .cases{grid-template-columns:auto 1fr}
  .cases h2{grid-column:1/-1;margin-bottom:12px}
  thead .state{font-size:11px}
}
@media print{
  body,header,.warning{color:black;background:white}
  header *,header .hero small,.brand span,.score span,.hero p{color:black}
  .wrap{padding:0}
  input,label{display:none}
  #issues:checked~.list details.pass{display:block}
  summary,tr{break-inside:avoid}
}
"""
