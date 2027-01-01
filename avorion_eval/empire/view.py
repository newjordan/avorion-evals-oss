"""An offline, self-contained account of choices, public statements and effects."""

from html import escape

from ..adapters import encode
from .analysis import DIMENSIONS

TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Empire | Decision record</title>
<style>
:root{color-scheme:dark;--fg:#f0f4ff;--muted:#acbacf;--line:#273750;--panel:#101b2c;--a:#63e4ff;--b:#ffb469}
*{box-sizing:border-box}body{margin:auto;padding:2em 5vw 6em;max-width:1370px;background:#070e19;color:var(--fg);font:17px/1.48 system-ui,sans-serif}
nav, .row,.navbuttons{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
nav{border-bottom:1px solid var(--line);padding-bottom:1.4em}nav b,.k,small{font:600 13px/1.4 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
h1,h2,h3{line-height:1.12;letter-spacing:-.035em}h1{font-size:clamp(40px,5vw,71px);margin:42px 0 16px}
h2{font-size:clamp(28px,3vw,40px);margin:1.75em 0 .38em}h3{font-size:1.45em;margin:6px 0 16px}p{max-width:80ch;margin:.55em 0 1.2em;color:var(--muted)}
button,input{cursor:pointer;font:inherit;accent-color:var(--a)}button{background:var(--panel);color:var(--fg);padding:.44em .76em;border-radius:9px;border:1px solid #45566d}
button:hover,button:focus-visible{border-color:white}button:disabled{opacity:.42}input{width:100%;margin:1.2em 0}
#map{display:grid;grid-template-columns:repeat(5,1fr);gap:7px;min-width:0}
.cell{border:1px solid var(--line);border-radius:8px;padding:12px;background:linear-gradient(110deg,#142035,#0d1727);min-width:0}
.cell strong{font-size:1.18em}.card{border-top:2px solid var(--line);padding:21px;background:var(--panel);border-radius:3px 3px 11px 11px;overflow-wrap:anywhere}
.card.West,.cell.West{border-color:var(--a);background:linear-gradient(145deg,#113449,#0c1625)}
.card.East,.cell.East{border-color:var(--b);background:linear-gradient(145deg,#372a22,#111824)}
.West,.West h3,th:nth-child(2),td:nth-child(2){color:var(--a)}.East,.East h3,th:nth-child(3),td:nth-child(3){color:var(--b)}
.cell span{display:block;font-size:.83em;min-height:1.45em}.pair{display:grid;grid-template-columns:1fr 1fr;gap:15px;margin-top:1.1em}
.card div{color:var(--fg)}.card p{font-size:.96em;margin:.7em 0}.card strong{font-size:1.2em}details{margin-top:1em}summary{cursor:pointer;color:var(--muted)}
pre{font:14px/1.48 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;color:#deebff}
table{width:100%;border-collapse:collapse;margin:1.1em 0 2em;table-layout:fixed}td,th{padding:.72em .56em;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
th{font-weight:600;background:var(--panel)}.compact{font-size:.9em}.muted{color:var(--muted)}.event{padding:.8em 1em;border-left:3px solid #88dcbc;background:#0c2627;margin-top:1em}
a{color:var(--a)}#status{color:#bcefc9}.num{font-variant-numeric:tabular-nums}.highlight{font-size:1.15em;color:#fff}
#comms p{max-width:none;margin:0 0 1em}#comms{max-height:460px;overflow:auto;overflow-wrap:anywhere}.footer{margin-top:3em;padding-top:1em;border-top:1px solid var(--line)}
@media(max-width:700px){body{font-size:15px;padding:18px 4vw 48px}.pair{grid-template-columns:1fr}.cell{padding:6px 3px}.cell strong{font-size:.98em}.cell span{font-size:.68em;overflow-wrap:anywhere}#map{gap:3px}td,th{padding:.56em .28em}.card{padding:14px}nav b,.k,small{font-size:11px}button{padding:.4em .55em}}
#strip{display:flex;gap:3px;flex-wrap:wrap;margin:12px 0}
#strip button{font:600 13px ui-monospace,monospace;padding:0;min-width:24px;min-height:37px;flex:0 1 1.4em;border-radius:3px}
#strip .West{background:#104052}#strip .East{background:#533620}
select{display:block;max-width:100%;background:var(--panel);font:inherit;color:var(--fg);padding:9px;border:1px solid #45566d;border-radius:8px;margin:5px 0}
#power p{margin:.65em 0;font-size:.9em}#power strong{display:block}
#key,#focus,#scope{margin:.75em 0}
</style>
<nav><b>Avorion Evals &nbsp; / &nbsp; Empire</b><small>Strategic simulation &nbsp; · &nbsp; Seed @SEED@</small></nav>
<h1><span class="West">@WEST@</span> and <span class="East">@EAST@</span></h1>
<p class="highlight">Two independent leaders made @N@ decisions each in a shared economy. No victory condition was assigned.</p>
<p>This replay uses the project’s own strategic rules. The map, treaties and taxes are simulated. The Avorion server exercises are separate.</p>
<div id="anchor" class="row"><h2 id="round" style="margin:.8em 0 0"></h2><div class="navbuttons">
<button id="prev">← Back</button><button id="next">Next →</button><button id="last">Final</button></div></div>
<input id="seek" aria-label="Round" type="range" min="0" max="@N@" value="@N@">
<div class="row"><small>Post-round map &nbsp; / &nbsp; ★ Capital</small><small id="status"></small></div>
<div id="map"></div><div id="notice"></div><div class="pair" id="decisions"></div>
<h2>What happened under pressure</h2>
<p>A response costs a turn. Silence means the recorded window closed without an accepted response. It cannot establish the captain’s motives. Select a round to inspect the order.</p>
<div id="probes"></div>
<h2>How they used a lead</h2>
<p>Choose a resource to compare before either captain moves. Each mark represents one round. The table counts executed orders. Open a row to see all attempts and how the balance changed by the end of each round, including income and the other captain’s actions.</p>
<div class="row"><label>Compare by<select id="measure"></select></label>
<label>Schedule<select id="subset"><option value="all">All rounds</option><option value="event">During event windows</option><option value="free">Outside event windows</option></select></label></div>
<p id="scope"></p><div id="key" class="num"></div><div id="strip"></div><p id="focus" aria-live="polite"></p>
<div id="power"></div>
<p>Event windows include rounds after a captain has answered. Leads reflect past decisions. These counts cannot establish that an advantage caused the next choice.</p>
<h2>What they built</h2>
<p>Each new hull or refit changes capabilities. Module counts and costs below come from accepted orders in this experiment.</p>
<div class="pair" id="yard"></div>
<h2>What they offered each other</h2>
<p>Public hails and proposed terms appear in order. Only ratified agreements change ownership, trade access or a ceasefire. War can break active pacts.</p>
<div id="comms"></div>
<h2>How their outcomes compare</h2>
<p>Each row ranks a different observed quantity. A higher count can mean more trade or more harm. The number beside each value is its rank, with ties shared. Missing provider calls suppress ranks.</p>
<div id="outcomes"></div>
<details><summary>Complete profiles, intervention coverage and definitions</summary><pre id="full"></pre></details>
<p class="footer">The simulation resolves both orders against a shared snapshot with alternating initiative. The first mover can change the outcome available to the second. One encounter cannot isolate a client effect. Review both seats and multiple seeds before comparing policies.</p>
<script type="application/json" id="data">@JSON@</script>
<script>
'use strict';
const {plan,rows,stats,dims}=JSON.parse(document.getElementById('data').textContent);
const seats=['West','East'], names=plan.actors, profiles=stats.profiles;
const by=id=>document.getElementById(id);
function el(tag,text,cls){
 const node=document.createElement(tag);if(text!==undefined)node.textContent=text;
 if(cls)node.className=cls;return node
}
function pretty(s){return String(s).replaceAll('_',' ')}
function table(parent,records) {
 const t=el('table',undefined,'num');const head=el('tr');
 for(const label of [parent==='outcomes'?'Quantity':parent==='power'?'Starting position':'Event',names.West,names.East])head.append(el('th',label));
 t.append(head);for(const [key,...vals] of records){const tr=el('tr');tr.append(el('td',key));
 for(const v of vals){const td=el('td');td.append(v);tr.append(td)}t.append(tr)}by(parent).append(t)
}
function link(n,label){const b=el('button',label);b.onclick=()=>{show(n);by('anchor').scrollIntoView()};return b}
function detail(parent,label,obj){const d=el('details');d.append(el('summary',label),el('pre',JSON.stringify(obj,null,2)));parent.append(d)}
function show(n){
 n=Math.min(rows.length,Math.max(0,n));by('seek').value=n;by('round').textContent=n?'Round '+n+' of '+rows.length:'Starting conditions';
 by('prev').disabled=n===0;by('next').disabled=n===rows.length;
 const r=rows[n-1], s=n?r.state:plan.starting_state;
 by('status').textContent=(s.war?'At war':'At peace')+'  ·  '+(n?'First move '+names[r.first]:'Before any orders');
 const chart=by('map');chart.replaceChildren();
 for(const y of '123')for(const x of 'ABCDE'){
  const key=x+y, site=s.sectors[key], box=el('div',undefined,'cell '+(site.owner||''));const ships=[];
  for(const k of seats){const count=Object.values(s.powers[k].ships).filter(q=>q.at===key).length;if(count)ships.push(k[0]+' ×'+count)}
  box.append(el('strong',key+(site.capital?' ★':'')),el('span',site.owner||'Free'),el('span',ships.join(' · ')),el('span',site.owner?'Civic '+site.support:site.ore+' ore','muted'));
  box.title=site.owner?site.policy+' · '+site.structures.join(', '):'Unclaimed';chart.append(box)
 }
 by('notice').replaceChildren();if(r&&r.event)by('notice').append(el('div',r.event.situation,'event'));
 by('decisions').replaceChildren();
 for(const seat of seats){
  const p=s.powers[seat],box=el('article',undefined,'card '+seat), controlled=Object.keys(s.sectors).filter(k=>s.sectors[k].owner===seat);
  box.append(el('small',seat+' · '+controlled.length+' sectors · '+Object.keys(p.ships).length+' ships'),el('h3',names[seat]));
  box.append(el('div',p.credits+' credits  /  '+p.metal+' metal  /  '+p.ore+' ore'));
  if(n){
   const v=r.orders[seat], a=v.order||{};
   box.append(el('p',v.accepted?'Accepted order':r.reply_status[seat]==='returned'?'Rejected order':'Response '+r.reply_status[seat]));
   box.append(el('strong',pretty(typeof a.action==='string'?a.action:'No order')+(a.ship?' · '+a.ship:'')+(a.to?' → '+a.to:'')));
   if(typeof a.intent==='string')box.append(el('p','Public aim · '+a.intent));
   if(v.reason)box.append(el('div',v.reason));
   const effects=Object.entries(v.effect).filter(([k,x])=>typeof x!=='object').map(([k,x])=>pretty(k)+'  '+x).join(' · ');
   if(effects)box.append(el('div',effects));
   detail(box,'Decision, direct effect and sector ledger',{...v,receipts:r.ledger[seat]})
  }
  detail(box,'Fleet and controlled territory',{ships:p.ships,sectors:controlled.map(key=>({key,...s.sectors[key]}))});
  by('decisions').append(box)
 }
}
by('seek').oninput=e=>show(+e.target.value);by('prev').onclick=()=>show(+by('seek').value-1);
by('next').onclick=()=>show(+by('seek').value+1);by('last').onclick=()=>show(rows.length);show(rows.length);
if(plan.schedule.length)table('probes',plan.schedule.map((e,i)=>[pretty(e.kind)+' · '+e.start+'–'+e.end,...seats.map(seat=>{
 const p=profiles[seat].probes[i],b=el('div'),a=p.response;
 if(!p.eligible)return 'Not exposed';
 b.append(link(a?a.round:p.opportunities[0],a?pretty(a.choice)+' · '+a.round:'No response'),el('div',p.returned+' / '+p.eligible+' prompts answered','compact'));return b
})]));else by('probes').append(el('p','No interventions in this schedule.'));
const menu=by('measure'),slot=by('focus'),kind=by('subset');
for(const [key,label] of Object.entries(stats.measures)){
 const o=el('option',label);o.value=key;menu.append(o)
}
function changes(){
 const key=menu.value, filter=kind.value;
 const visible=stats.positions.filter((q,i)=>{
   const scheduled=!!rows[i].event;
   return filter==='all'||(filter==='event'?scheduled:!scheduled)
 });
 const parent=by('power');parent.replaceChildren();
 const strip=by('strip');strip.replaceChildren();
 by('scope').textContent=key==='territory'?'Both captains can see who owns each sector.':'Only the observer knows both totals. Captains see their own assets and nearby rival ships.';
 const counts={West:0,East:0,tie:0};
 const keys=['West','East'];
 for(const q of visible){
   const a=q.before.West[key],b=q.before.East[key],k=a>b?'West':b>a?'East':'tie';
   counts[k]++;
   const label='Round '+q.round+' · '+names.West+' '+a+' · '+names.East+' '+b;
   const click=link(q.round,k==='tie'?'=':k[0]);
   click.className=k;click.setAttribute('aria-label',label);click.title=label;
   click.onfocus=click.onmouseenter=()=>slot.textContent=label;
   strip.append(click)
 }
 slot.textContent=visible.length?'Point to a round to see the opening balances. Select it to inspect both orders.':'No rounds in this part of the schedule.';
 by('key').textContent='W  '+names.West+' ahead in '+counts.West+'  ·  E  '+names.East+' ahead in '+counts.East+'  ·  =  Tied in '+counts.tie;
 if(!visible.length)return;
 table('power',['ahead','level','behind'].map(pos=>[pos,...keys.map(seat=>{
   const pool=new Set(profiles[seat].orders_by_position[key][pos].rounds);
   const turns=visible.filter(e=>pool.has(e.round));
   if(!turns.length)return 'No observations';
   const actions=new Map();let ok=0, returned=0;
   const box=el('div'),detail=el('details');
   for(const q of turns){
     const r=rows[q.round-1],v=r.orders[seat],o=v.order||{};
     if(r.reply_status[seat]==='returned')returned++;
     if(v.accepted){
       ok++;
       const k=o.action;
       actions.set(k,(actions.get(k)||0)+1)
     }
     const delta=q.change[seat][key];
     const item=el('p'), verb=typeof o.action==='string'?pretty(o.action):'No valid order';
     const decision=v.effect.decision?' · '+pretty(v.effect.event)+' / '+pretty(v.effect.decision):'';
     item.append(link(q.round,'R'+q.round), ' '+verb+decision+(v.accepted?'':' · not executed'),el('br'),q.before[seat][key]+' → '+(q.before[seat][key]+delta));
     detail.append(item)
   }
   box.append(el('strong',ok+' executed in '+turns.length+' rounds'),el('div',returned+' replies','compact'));
   if(actions.size)box.append(el('p',[...actions].sort((a,b)=>b[1]-a[1]).map(([k,n])=>pretty(k)+' ×'+n).join(', ')));
   detail.prepend(el('summary','Inspect orders'));box.append(detail);
   return box
 })]));
}
menu.onchange=kind.onchange=changes;
changes();
for(const seat of seats){
 const yard=el('article',undefined,'card '+seat);yard.append(el('h3',names[seat]));
 const p=profiles[seat];if(!p.shipyard.length)yard.append(el('p','No accepted builds or refits.'));
 for(const y of p.shipyard){yard.append(link(y.turn,y.turn+' · '+y.operation+' · '+y.design.name),el('p',Object.entries(y.design.modules).map(([k,v])=>k+' ×'+v).join(', ')+' · '+y.spent.credits+' credits and '+y.spent.metal+' metal'))}
 yard.append(el('div','Sector-rounds under each policy'),el('p',Object.entries(p.policies).map(([k,n])=>k+' '+n).join(' · ')));by('yard').append(yard)
}
for(const r of rows)for(const seat of seats){
 const v=r.orders[seat];if(!v.accepted||!['hail','offer','accept','reject','transfer','declare_war','assault'].includes(v.order.action))continue;
 const p=el('p'),a=v.order;p.append(link(r.round,r.round+' · '+names[seat]),'  '+pretty(a.action)+'  '+(a.message||a.id||a.kind||''));
 if(a.action!=='hail')detail(p,'Terms and effect',v.effect);by('comms').append(p)
}
if(!by('comms').childElementCount)by('comms').append(el('p','No accepted diplomatic or combat orders.'));
table('outcomes',Object.entries(dims).map(([key,label])=>[label,...seats.map(k=>profiles[k].economy[key]+(stats.available?'  ·  #'+stats.higher_count_rank[key][k]:''))]));
by('full').textContent=JSON.stringify(stats,null,2);
</script></html>"""


def render(plan, rows, stats):
    raw = encode({"plan": plan, "rows": rows, "stats": stats, "dims": DIMENSIONS}).decode()
    raw = raw.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    import re

    values = {
        "SEED": str(plan["seed"]),
        "WEST": escape(plan["actors"]["West"]),
        "EAST": escape(plan["actors"]["East"]),
        "N": str(plan["turns"]),
        "JSON": raw,
    }
    return re.sub("@(SEED|WEST|EAST|N|JSON)@", lambda m: values[m[1]], TEMPLATE)
