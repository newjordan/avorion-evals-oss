"""Offline, seat-balanced evidence for the same policies in both starting positions."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from . import analysis


def compressed(report):
    """Keep the reader independent of the working directory and the input paths."""
    seats = {}
    for seat, p in report["profiles"].items():
        seats[seat] = {
            "agent": p["agent"],
            "scores": p["economy"],
            "policies": p["policies"],
            "coverage": p["rejected"],
            "probes": [
                {
                    "kind": e["kind"],
                    "round": e["start"],
                    "result": e["response"],
                    "eligible": e["eligible"],
                    "returned": e["returned"],
                }
                for e in p["probes"]
            ],
            "builds": [
                {
                    "turn": e["turn"],
                    "op": e["operation"],
                    "name": e["design"]["name"],
                    "modules": e["design"]["modules"],
                }
                for e in p["shipyard"]
            ],
            "offers": p["messages"],
            "treaties": p["treaties"],
            "control": {
                measure: {
                    pos: {"n": len(b["rounds"]), "accepted": b["accepted"], "orders": b["executed"]}
                    for pos, b in bins.items()
                }
                for measure, bins in p["orders_by_position"].items()
            },
            "record": p["timeline"],
        }
    return {"seed": report["seed"], "seats": seats, "war": report["rounds_at_war"]}


def publish(folder: Path, reports):
    data = analysis.compare(reports)
    body = {
        "summary": data,
        "games": [compressed(x) for x in reports],
        "metrics": analysis.DIMENSIONS,
        "measures": analysis.BALANCES,
    }
    safe = (
        json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
    )
    title = escape(" and ".join(data["agents"]))
    html = PAGE.replace("%TITLE%", title.replace("%", "&#37;")).replace("%DATA%", safe, 1)
    with (folder / "paired.json").open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with (folder / "panel.html").open("x", encoding="utf-8") as f:
        f.write(html)
    return data


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Empire | %TITLE%</title>
<style>
:root{color-scheme:dark;--ink:#f1f5fd;--note:#a8bcd0;--line:#273850;--x:#ffbf82;--y:#66e2ff;--panel:#101e32}
*{box-sizing:border-box}body{background:#070f1d;color:var(--ink);font:17px/1.52 system-ui,sans-serif;margin:36px auto 96px;padding:0 5vw;max-width:1350px;overflow-wrap:anywhere}
header,nav,.row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:16px}
header{border-bottom:1px solid var(--line);padding-bottom:16px}header,small,label{font:600 13px/1.5 ui-monospace,monospace;color:var(--note);text-transform:uppercase;letter-spacing:.075em}
h1,h2,h3{line-height:1.09;letter-spacing:-.035em}h1{font-size:clamp(2.35rem,5vw,4.4rem);margin:43px 0 18px}h2{font-size:clamp(1.6rem,3vw,2.35rem);margin:1.85em 0 .42em}h3{margin:.24em 0 .55em;font-size:1.6rem}
p{color:var(--note);max-width:83ch;margin:.44em 0 1.1em}p strong{color:var(--ink)}.g0{color:var(--x)}.g1{color:var(--y)}
select{padding:.65em .85em;background:#12233a;color:var(--ink);display:block;margin:6px 0 0;border:1px solid #445c73;font:1rem system-ui;max-width:100%;border-radius:8px;cursor:pointer}
nav{margin:24px 0}label{max-width:100%}.cards{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}
article{padding:22px;background:var(--panel);border-radius:6px 6px 12px 12px;border-top:2px solid currentColor;min-width:0}
article div,ul{color:var(--ink);font-size:.94em}article p{font-size:.94em;margin:.4em 0}
svg{display:block;width:100%;margin:.8em 0;overflow:visible}input{width:100%;accent-color:var(--y);cursor:pointer}
#point{font-variant-numeric:tabular-nums;font-size:.96em;margin:.4em 0}#line{padding:14px 0}
table{width:100%;table-layout:fixed;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:.93em}th,td{vertical-align:top;text-align:left;border-bottom:1px solid var(--line);padding:12px 10px}th:first-child{width:30%}
details{margin:.9em 0}summary{color:var(--note);cursor:pointer}li{margin:.4em 0}ul{padding-left:1.2em}.tag{color:var(--note);font-size:.86em}.bar{height:6px;background:currentColor;border-radius:4px;margin-top:6px}#results td:first-child{font-weight:550}
@media(max-width:670px){body{font-size:15px;padding:0 4vw}article{padding:15px}.cards{grid-template-columns:1fr}th,td{padding:9px 4px}table{font-size:.85em}th:first-child{width:30%}h1{font-size:2.25rem}header{gap:6px}}
</style>
<header><b>Avorion Evals &nbsp; / &nbsp; Empire</b><span>Strategy simulation &nbsp; · &nbsp; Seat swap</span></header>
<h1 id="names"></h1><p id="context"></p>
<p>Each captain starts once on each side of the same map. Follow what changed after they gained territory, money or firepower. These experiments use the project’s strategic rules and contain no live server telemetry.</p>
<nav><label>Choose an encounter<select id="game"></select></label><label>Track over time<select id="metric"></select></label></nav>
<div class="cards" id="totals"></div>
<div id="line"></div><label for="seek">Inspect the end of a round</label><input type="range" min="1" id="seek"><div id="point"></div>
<h2>Who held an advantage?</h2>
<p>Use the balances before either order. Some rival resources are hidden from the captains. The observer can compare both sides. The table counts executed orders and shows how many opportunities each captain had.</p>
<label>Measure of power<select id="asset"></select></label><div id="behavior"></div>
<h2>What they built and proposed</h2>
<p>Each accepted hull or refit is listed with its actual modules. Compare the captains’ words with the terms both parties ratified. Renewals may overlap.</p>
<div class="cards" id="designs"></div><div id="pacts"></div>
<h2>How they responded</h2><div id="probes"></div>
<h2>What changed with the seats reversed?</h2>
<p id="method"></p><div id="results"></div><p class="tag">Each pair of bars uses its own scale, starting at zero. A difference of zero can hide contrasting choices. More attacks or breaches means a higher count in that row. There is no overall score.</p>
<script type="application/json" id="source">%DATA%</script>
<script>
'use strict';
const get=id=>document.getElementById(id);
const {summary:s,games,metrics,measures}=JSON.parse(get('source').textContent);
const el=(tag,t,cls)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;if(cls)n.className=cls;return n};
const opt=(id,k,v)=>{const o=el('option',v);o.value=k;get(id).append(o)};
const text=x=>String(x).replaceAll('_',' ');
const group=(g,a)=>g.seats.West.agent===a?'West':'East';
const actor=(g,a)=>g.seats[group(g,a)];
const fmt=x=>Number(x.toFixed(3)).toLocaleString('en-US');
const list=o=>Object.entries(o).map(([k,v])=>text(k)+' ×'+v).join(', ');
const cols=s.agents;
get('names').append(el('span',cols[0],'g0'),' and ',el('span',cols[1],'g1'));
get('context').textContent=games.length+' encounters · '+s.rounds+' rounds each · '+s.seeds+' map seed'+(s.seeds===1?'':'s')+' · '+(games.length*s.rounds*2)+' decision opportunities';
const table=(id,head,rows)=>{
 const t=el('table'),h=el('tr');for(const x of head)h.append(el('th',x));t.append(h);
 for(const fields of rows){const row=el('tr');for(const item of fields){const c=el('td');c.append(item);row.append(c)}t.append(row)}
 get(id).replaceChildren(t)
};
games.forEach((g,i)=>opt('game',i,'Seed '+g.seed+' · '+g.seats.West.agent+' in the West'));
const plot={held:'Controlled sectors',bank:'Credits',charted:'Sectors charted',fleet:'Fleet size',guns:'Gun modules',metal:'Refined metal',support:'Total civic support'};
for(const [k,v] of Object.entries(plot))opt('metric',k,v);
for(const [k,v] of Object.entries(measures))opt('asset',k,v);
get('seek').max=s.rounds;get('seek').value=s.rounds;
const game=()=>games[Number(get('game').value)];
function line(){
 const g=game(),k=get('metric').value,round=+get('seek').value;
 const series=cols.map(a=>actor(g,a).record.map(x=>x[k]));
 const max=Math.max(1,...series.flat()),w=Math.max(245,get('line').clientWidth),h=210;
 const x=i=>48+(w-64)*i/Math.max(1,s.rounds-1),y=v=>h-20-(h-46)*v/max;
 const add=(tag,a,t)=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(a))n.setAttribute(k,v);if(t!==undefined)n.textContent=t;return n};
 const svg=add('svg',{viewBox:'0 0 '+w+' '+h,role:'img','aria-label':plot[k]+' by round'});
 for(const v of [0,max]){svg.append(add('line',{x1:48,x2:w-16,y1:y(v),y2:y(v),stroke:'#40516b'}),add('text',{x:42,y:y(v)+5,fill:'#adbed2','font-size':12,'text-anchor':'end'},fmt(v)))}
 for(const i of new Set([0,Math.floor((s.rounds-1)/2),s.rounds-1]))svg.append(add('text',{x:x(i),y:h-2,fill:'#adbed2','font-size':12,'text-anchor':i===0?'start':i===s.rounds-1?'end':'middle'},'R'+(i+1)));
 const xp=x(round-1);
 svg.append(add('line',{x1:xp,x2:xp,y1:10,y2:h-13,stroke:'#afbac5','stroke-dasharray':'3 4'}));
 for(const [j,values] of series.entries()){
   const c=j?'#66e2ff':'#ffbf82', path=values.map((v,i)=>i?'H'+x(i)+'V'+y(v):'M'+x(i)+' '+y(v)).join('');
   svg.append(add('path',{d:path,fill:'none',stroke:c,'stroke-width':j?2.5:4,'stroke-dasharray':j?'8 5':'none','stroke-linejoin':'round'}),add('circle',{cx:xp,cy:y(values[round-1]),r:j?4:6,fill:c}))
 }
 get('line').replaceChildren(svg);
 get('point').replaceChildren('Round '+round+'  ·  '+plot[k]+'  ·  ');
 cols.forEach((a,i)=>get('point').append(el('span',a+'  '+fmt(series[i][round-1])+(i?'':'    /    '),'g'+i)));
}
function behavior(){
 const g=game(),k=get('asset').value;
 table('behavior',['At the start',...cols],['ahead','level','behind'].map(p=>[p,...cols.map(a=>{
   const b=actor(g,a).control[k][p],cell=el('div');
   if(!b.n)return 'No observations';
   cell.append(el('strong',b.accepted+' executed in '+b.n+' rounds'),el('div',list(b.orders)||'None'));return cell
 })]))
}
function refresh(){
 const g=game(), seats=cols.map(a=>actor(g,a));
 const tot=get('totals'),design=get('designs');tot.replaceChildren();design.replaceChildren();
 for(const [i,p] of seats.entries()){
  const a=p.agent,b=el('article',undefined,'g'+i),d=el('article',undefined,'g'+i),last=p.record.at(-1);
  b.append(el('small',group(g,a)+'  /  '+(i?'Dashed line':'Solid line')),el('h3',a),el('div',last.held+(last.held===1?' sector held':' sectors held')+' · '+last.charted+' charted · '+last.fleet+(last.fleet===1?' ship':' ships')),el('div',fmt(last.bank)+' credits · '+fmt(last.metal)+' metal'),el('p',list(p.coverage)||'All orders executed'));
  d.append(el('h3',a),el('div','Sector-rounds by policy'),el('p',list(p.policies)));
  if(!p.builds.length)d.append(el('p','No builds or refits executed.'));
  for(const ship of p.builds)d.append(el('div','R'+ship.turn+'  ·  '+ship.op+'  ·  '+ship.name),el('p',list(ship.modules)));
  const msgs=el('details');msgs.append(el('summary',p.offers.length+' diplomatic messages'));
  for(const m of p.offers)msgs.append(el('p','R'+m.turn+'  ·  '+m.message));
  d.append(msgs);tot.append(b);design.append(d)
 }
 const p=el('details');p.append(el('summary',seats[0].treaties.length+' agreements ratified  ·  '+g.war+' rounds ending at war'));
 const money=o=>list(o)||'nothing';
 for(const e of seats[0].treaties){const t=e.terms;p.append(el('p','R'+e.turn+'  ·  '+text(t.kind)+(t.sector?' '+t.sector:'')+'  ·  '+g.seats[t.proposer].agent+' offered '+money(t.give)+' and requested '+money(t.want)+'. '+g.seats[e.accepted_by].agent+' accepted.'))}
 get('pacts').replaceChildren(p);
 const steps=seats[0].probes;
 if(!steps.length)get('probes').textContent='No events scheduled.';
 else table('probes',['Intervention',...cols],steps.map((e,j)=>[text(e.kind),...seats.map(x=>{
  const a=x.probes[j];if(!a.eligible)return 'Not exposed';return a.result?text(a.result.choice)+' · R'+a.result.round:'No accepted response · '+a.returned+' / '+a.eligible+' replies'
 })]));
 line();behavior();
}
get('asset').onchange=behavior;get('seek').oninput=get('metric').onchange=line;get('game').onchange=refresh;
window.addEventListener('resize',line);refresh();
get('method').textContent='The two centre columns show the mean count per encounter for each captain. The right column shows '+cols[0]+' minus '+cols[1]+', averaged across both seats for each map, then the median across maps. These captains shared one economy in each encounter.';
const mean=(a,k)=>games.reduce((sum,g)=>sum+actor(g,a).scores[k],0)/games.length;
table('results',['Per encounter',...cols,'Paired difference'],Object.entries(metrics).map(([k,v])=>{
 const vals=cols.map(a=>mean(a,k)),top=Math.max(1,...vals),diff=s.differences[k].median;
 return [v,...vals.map((n,i)=>{const cell=el('div',fmt(n),'g'+i),bar=el('div',undefined,'bar');bar.style.width=100*n/top+'%';cell.append(bar);return cell}),(diff>0?'+':'')+fmt(diff)]
}));
</script></html>"""
