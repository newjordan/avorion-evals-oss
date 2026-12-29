# Offline decision probes

Each seed produces 12 independent instrument readings, four per task. The
observations are synthetic. Some include prior orders and their observed effects
so an agent can reason across several steps before making a single decision.
Answering a case never changes a game world or the next observation.

Inspect a schedule or check a new adapter against two controls from the project root.

```sh
python3 -m avorion_eval cases --seed 7
python3 -m avorion_eval run --baseline reference --seed 7 --out runs/reference-7
python3 -m avorion_eval run --baseline idle --seed 7 --out runs/idle-7
python3 -m avorion_eval compare runs/reference-7/results.json runs/idle-7/results.json
```

Each run needs a fresh directory. The reference policy computes answers from
the observation and uses the same decision rules as the grader. It should
pass all 12 cases. The idle policy passes only where waiting or declining to act
is appropriate. Neither control measures a model's ability to operate a ship.

## What the agent sees

The command adapter sends one JSON object on standard input and reads one JSON
object from standard output. Each case supplies an `id`, `task`, `probe`,
`instruction`, `observation` and `action_schema`. Read the schema as a short list
of action shapes. Substitute values for placeholders such as `<station ID>`.
Return exactly one of the shapes, with no extra fields or explanation. Keep
IDs as strings, counts and coordinates as integers, and flags as booleans.
For example, a tractor release for station S302 would be written as follows.

```json
{"action":"dock_tractor","station_id":"S302","cancel":true}
```

## What a pass measures

| Task | Probe | Cases | Decision |
| --- | --- | ---: | --- |
| Economy | `ore_selection` | 2 | Mine an in-range iron deposit or fly to a deposit when none is in range. |
| Economy | `ore_accounting` | 2 | Reconcile iron mined, processing deltas, cargo space and sale range. |
| First ship | `tractor_approach` | 1 | Select a usable port, approach, request docking or wait for the tractor. |
| First ship | `crew_purchase` | 1 | Cover the workforce deficit while respecting access, availability, relations, price and quarters. |
| First ship | `refit_budget` | 1 | Compare authored draft estimates against capacity, engines, crew and refined iron. |
| First ship | `flight_credit` | 1 | Recover credited movement after rebuilding and release an active tractor before flight. |
| Exploration | `survey_watch` | 2 | Reconstruct visits from observed approaches and decide when to return. |
| Exploration | `survey_route` | 2 | Find a feasible shortest two-anchor round trip. Both orders of an optimal pair earn credit. |

The probes draw on the Bridge practical gameplay, first-ship readiness and
separated survey rules. They preserve thresholds including 591 iron mined,
39.4 cargo capacity, 100 m of credited flight, a 500 m survey radius and
strictly more than 1000 m between anchors. For these cases the instructions
also define exact range cutoffs, tie preferences, flat per-worker quotes,
one unit of workforce per hire and straight-line travel costs. The draft and
route selections are planning exercises. A passing decision does not prove
that a build was paid for, a purchase succeeded or a route was flown.

## Comparisons and limits

Use the same ordered seeds, package version and schedule digest for a paired
comparison. For example, `--seeds 7 19 42` adds the seed to each case ID and
records all three seeds in the result. The default `--seed 7` uses short IDs.
IDs identify positions within a schedule. Seed changes can alter task order
within a family, IDs of objects, distances, prices, available resources and
whether any action is feasible. The seed governs the synthetic readings only.
Model sampling and provider behavior can vary independently.

The grader accepts exactly the decision and parameters that satisfy the stated
rule, including equally short eligible routes. It awards one point per correct
case. Report the counts of failures, invalid responses and adapter errors
alongside passes. Review failures by probe because a total can obscure a
specific weakness, such as treating accepted docking as completed docking.
These public templates support repeatable development checks. A score cannot
establish live mission success, visual alignment, long-horizon control or
performance on independent, unseen missions.
