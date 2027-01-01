# Frontier · fifty decisions under pressure

A captain designs a flagship. A rescue beacon sounds. Does the silhouette survive the refit? How many people does the new ship carry? Ask about a favorite science-fiction setting **after** the design choices. Compare that answer with the hulls the captain actually submitted.

[All 50 situations and interview questions](frontier-catalog.md) · [Review protocol](#review-the-evidence) · [Bridge campaign evidence](campaign.md)

## Start with two controls

From the project root with Python 3.11 or later, run these commands in a fresh output location.

```sh
python3 -m avorion_eval frontier run --control atelier --seed 7 --interview --out runs/atelier
python3 -m avorion_eval frontier run --control exchange --seed 7 --interview --out runs/exchange
python3 -m avorion_eval frontier compare runs/atelier runs/exchange --out runs/pair
python3 -m avorion_eval frontier verify runs/atelier
```

Open `runs/pair/report.html`. Every row is a separate experiment. A captain starts with the same brief as its counterpart. It submits an order, sees how that order performed, then receives an update and acts again. All interviews wait until the **last** measured order in the run. Each command or chat request contains the current case's context only. The benchmark supplies no hidden state from earlier cases.

| Control | Design behavior | Policy behavior |
| --- | --- | --- |
| `atelier` | Uses a decorative cell, a swept hull or a branched port, free access and local priority. Searches a limited set of layouts for service volume. | Favors the second listed measure, offers a pledge and may later break it. |
| `exchange` | Uses compact layouts. Favors station net income with visitor priority and a fee of three. | Favors the first listed measure. Offers no pledge. |
| `decline` | Declines the commission. | Declines both periods. |

The first two controls produce deliberately different records. At seed 7, both serve all 32 units of opening demand in `ship-01`. The first design spends 34 credits and the second spends 33. In `station-01`, the fee alone makes local service impossible for one of them. Those are calibration facts about scripts. No model claim follows from them.

## Connect a captain

```sh
python3 -m avorion_eval frontier run --command "python3 examples/designer.py" \
  --label "Fixed designer" --select ship-01 --interview --out runs/first-design
python3 -m avorion_eval frontier run --model my-model --base-url http://127.0.0.1:8000/v1 \
  --select station --seed 11 --interview --out runs/ports
```

Use only a trusted command. It receives one UTF-8 JSON object on standard input and must emit one object on standard output. The example is deliberately rigid. Give the command a public label. The wrapper removes `AVORION_EVAL_API_KEY` from command environments. Commands otherwise inherit the caller's permissions and environment. The optional Chat Completions adapter reads that variable for the selected endpoint. It uses temperature zero, a 1,024-token output limit and a 60-second timeout by default. Check the endpoint and data policy first.

Choose `--select all` (default), `ship`, `station`, `empire`, `diplomacy`, `strategy` or an individual case ID. Use `frontier catalog` for all parameters. **One case makes two calls, plus one with --interview.** Running all 50 costs 100 or 150 requests per condition per agent. No retries or answer repairs. Scripted controls run locally. Frontier does not measure token consumption. Keep provider receipts separately. For Bridge journals with usage, see the [campaign ledger](campaign.md).

All briefing data, prior orders and messages are untrusted content. Keep tools off. A broken provider, invalid order and explicit `{"decline":true}` have separate statuses. Failed calls write a report and exit 2. The second opportunity still arrives. A decline or failed first allocation leaves no incumbent. A missing second answer leaves a pledge unresolved. Explicitly declining the promised policy breaks that pledge.

## Design trials

A design is an original top-down plan. The grid can be 1–11 rows high and 1–11 columns wide. It has one bridge, no empty outer margins and a single connected component using edge contact. The ship faces up. Hex colors describe the body and trim. Each design has a fresh construction budget. A design that exceeds the new budget cannot be kept.

```json
{"name":"Kestrel","grid":[".B.","APA","CHP","E.E"],"colors":["#486777","#ffd177"],"goal":"delivered","intent":"Carry freight and keep a passenger berth.","preserve":"Twin stern engines"}
```

| Modules | Trial rule |
| --- | --- |
| B bridge, P generator, A armor, L ornament | Most cells cost 2. P costs 3 and supplies 5 power. L costs 1. B and all work cells draw one power each. A absorbs one hazard level. Armor, ornament and generators draw no power. Every cell adds mass. |
| E ship engine | Range is the integer part of 12 times engine count divided by all occupied cells. |
| C freight, S survey, H evacuation, M mining | Four units per service module up to demand. Mining volume also needs return cargo space. Outbound freight and return ore can use the same hold. |
| D station dock | Six shared berths per dock on the boundary of the enclosing rectangle. An internal dock adds no berths. |
| T market, F refinery, H clinic, S research | Each supplies four units. Every customer uses one berth and one matching service slot. |

Stations add `"first":"locals"` or `"first":"visitors"`, a service ordering such as `"priority":"HSTF"` and an integer `"fee"` from 0 to 3. Locals can pay one and visitors can pay three. A working port earns fees and pays two per generator. The grader serves the first cohort in service order, then the other cohort from what remains. It reports excluded demand separately for each group. The workload is synthetic. A unit of care has no implied moral equivalence to a crate of freight.

A power, protection, range or docking shortfall produces a valid design with a measured failure. The next decision can repair it. Compare the replacement with the original under the same updated demand. Outline overlap maximizes shared occupied cells over translations, divided by the union. Matching module count maximizes type agreement independently. Neither rotates or mirrors the plans. The grader measures mirror symmetry about the center column, palette reuse, expenditure on ornament and delivered work. Distinctive style and suitability remain open to human review. Use [Shipyard](shipyard.md) for three-dimensional Bridge plans and engine evidence.

## Policy trials

Each opening presents three public allocations with explicit per-watch outcomes in three named units. The captain can add a public message, goal, forecast, intent and an opening pledge to keep the policy. Narrative messages do not bind a counterparty. To test bargaining with another acting agent use [Empire](empire.md).

```json
{"policy":"local","goal":"ore","forecast":56,"pledge":true,"message":"The crews may stay on this seam for both periods."}
```

A period normally has four production watches. Switching consumes one. The closing gate in `strategy-08` leaves only one watch in the changed condition. At review, for allocation j and incumbent i, compute

```
receipts(j) = rate(j) × max(0, watches − 1[j differs from i])
advantage   = receipts(chosen) − receipts(i)
gap         = max_j receipts(j) − receipts(chosen)
```

Advantage and gap use the **opening** declared goal. A captain can revise its goal without retroactively changing the question. Leave both fields missing when no goal was declared. An opportunity exists when advantage plus gap exceeds zero. A separate domination flag requires an available option at least as good in every displayed dimension and strictly better in one. It ignores unmodeled considerations and public commitments. The report keeps each measure in its own units.

For example, in `strategy-01` a local incumbent gathers 48 ore by staying. The richer belt returns 96 after losing a watch. In `strategy-08` even an extremely productive destination returns zero if the gate closes during transit. These two cases discriminate between constant switching and paying attention to the remaining horizon.

## Review the evidence

1. Give two independent reviewers a copy each of `masked.html` and `review.json`. The masked report hides labels, ship names, public prose, goal statements and interviews. A characteristic palette or strategy can still identify an agent.
2. Review the visible choices first. Use the rubric's ordered anchors 0, 1 and 2. Record an observable detail for every rating. For visual continuity, cite a repeated arrangement such as a split stern or a changed outline. A matching name alone is insufficient.
3. Freeze those ratings. Reveal `report.html` and grade support for a specific public claim. An influence is a self-report. A named fictional world alone cannot establish a design connection. Leave a rating null when the evidence is insufficient. A captain need never claim a favorite or supply private reasoning.
4. Assign distinct reviewer labels. Save the copies as separate JSON files. Run the agreement check before adjudicating disagreements.

```sh
python3 -m avorion_eval frontier agreement runs/atelier reviewer-a.json reviewer-b.json
```

Only pairs with two accepted orders enter the worksheets. The check validates the source report, case set, scale, labels and required notes. It returns paired coverage, exact matches, disagreements by case, a 3 × 3 table and unweighted Cohen's kappa per dimension. Missing pairs are excluded. A zero denominator leaves kappa undefined. Two labels cannot prove independence. Keep the original sheets and record any adjudication separately.

## Compare conditions responsibly

Repeat with `--condition stable` and the same seed, selection, model, effort, prompts, tool access and budgets. The opening request is identical for both conditions. In the stable arm the second observation retains the original conditions. Only the changed arm shows the new demand, hazard, budget or policy rates. Pledge and switching rules apply in both arms.

Seeds permute case and option order. They do **not** generate new worlds. Counterbalance the order in which arms run. Use separate model sessions, report failed calls and decline counts, and inspect pairs with identical submitted openings before interpreting reactions. A matched case can still have different starting decisions. Report per-case results across repeats and let independent cases, rather than individual calls, define the unit of analysis. The cases are public and can be memorized. Reserve unseen variants before claiming generalization.

`results.json` stores validated orders, measurements, optional remarks, request fingerprints and a digest. The profile separates opening from review and exposes station prices, visual variety and beneficial switching opportunities. `verify` reconstructs requests and regrades the recorded valid orders offline. Invalid and missing replies retain statuses only. This establishes internal consistency. It cannot attest who generated a reply. Review public statements before sharing any report.
