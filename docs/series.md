# A series of firsts in one continuous game

Which pilot put a bigger hold to use first? Who returned to places already surveyed?
Who spotted Naonite, gained some, mined it deliberately or processed it? These are
different questions. The series reader uses the same saved decisions for all of
them. It issues no goals, events, hints, orders or rewards.

## Use the reader

Run the local calibration in [freeplay](freeplay.md) or use a saved pair of
Bridge journals. Both files must be from the same game. Keep fixtures, assistance,
model, input interface, route and duration with the original records.

```sh
python3 -m avorion_eval series catalog
python3 -m avorion_eval series score runs/open
python3 -m avorion_eval series score runs/open --through 20
python3 -m avorion_eval series tutorial TRACE.json
```

The reader expects `career-Ember.jsonl` and `career-Vale.jsonl` in the named
directory. Each seat starts at round 1. A partial line, missing or duplicate
round, captain mismatch, contradictory action status or mismatched observation
digest stops the review. For a live game, use the last sealed round shared by
both journals. Each prefix is hashed separately. Keep the two SHA-256 values
with the report so the same prefix can be checked again. A file hash identifies
the record. It does not attest that the server or recorder was trustworthy.

When a shared game clock explicitly skipped decision slots, add
`--cadence-events` to the score command. This opt-in review reads
`events.jsonl` alongside the two journals. Each `cadence_gap` event gives the
first skipped `round` and a positive integer `skipped` count. For example,
`{"kind":"cadence_gap","round":8,"skipped":2}` requires both captains to go
directly from round 7 to round 10. Both journals must still start at 1 and
match every other scheduled turn. No missing observation is estimated.

The report lists `cadence_gaps`, `observations_per_seat` and the last round
number in `through`. Ship use, escort and mining checks start fresh after a
gap. Existing firsts stand. A milestone seen only after the first gap has
status `observed_after_gap`, retains the observed rounds and leaves `first`
empty. An unlogged gap or a discrepancy between seats still stops the review.

The ten outcomes in `bridge-firsts-v1` are an independent retrospective checklist.
Nine can be examined in Bridge journals. The [introductory tutorial](tutorial-evidence.md)
requires separate native evidence. A tutorial candidate remains subject to review.
Calibrate a real finish against skip, interruption, prior saves and disabled hints
before running a timed tutorial comparison. Time the two fresh attempts from
the first actionable tutorial screen to corroborated completion. Current server
journals cannot provide those times.

Read `results` by key. `first` lists the captain or captains with the earliest
qualifying **observed round**. A tie stays a tie, even when the engine applied
one command earlier. An empty list with status `unobserved` means insufficient
evidence for a result. A captain may have had no reason or opportunity to attempt
it. Compare wall clocks separately when cadence, pauses or input budgets differ.

## What earns a record

- **Mining.** Require an accepted harvest on a visible mineable target of the
  right material with a capable laser. Track ore gains on that exact flagship
  in that sector, including later observations during a continuing order.
  Reject carried balances, broken observation chains, mere approach and
  unrelated pickups. Samples cannot prove the origin of individual units.
- **Naonite.** A visible tier-2 asteroid with positive mineable units records
  discovery. A new hold gain records acquisition. A matching harvest also
  records mining. A refinery receipt, ledger and reserve increase record
  processing. Scrap can contribute to processing. One qualifying unit can
  set the new first. The historical second certification asked for 1,182.
- **Construction.** Require the submitted connected, nonoverlapping design,
  a rebuild receipt, matching block count and material debits, and greater
  cargo volume. Track the resulting physical hull separately. It must exceed
  the old volume on a later reading to earn the load result. Count 100 m
  displacement separately. This does not prove piloting skill or hiring.
  A sector transfer recreates the hull and ends this observation chain.
- **Economy and command.** A sale needs a credit increase. A titanium refit
  needs payment and a fitted laser. For a working escort, link a paid
  commission and a mining order to a cargo gain on the same continuously
  observed escort name. This is evidence of work following an order. It
  cannot prove fully autonomous output. Standard journals without a fleet
  list cannot verify the escort gain.
- **Diplomacy and power.** Delivery identifies contact. To assess a bargain,
  retain who proposed what, the response, observable terms, the opportunity
  to comply and the subsequent transfer or breach. Keep stance and ability
  separate. Count attacks as orders, visits as reach, and productive or
  defended assets as control only with ownership evidence.
- **Curiosity.** The profile counts arrivals, revisits, moves toward the core
  and distinct gate, wreck and station contacts within the limited scan.
  A nonadjacent transfer to a gate-listed destination remains a Bridge
  transfer. NPC recreation cannot verify passage through a native gate.

## Historical tracks

The [thirteen capabilities](flight-program.md) are listed in `series_chapters.CHAPTERS`. The labels paraphrase
the original capability plan. Each profile lists related rounds and the
evidence still needed. All native statuses stay unverified in this reader.
For the subsequent First Ship track, use `avorion-eval audit --pixels RUN`
to check recorded input bytes, the controlled craft and the purchase, crew
and flight evidence. Check that the reported interface is vision and that
the actual model received the frame. A verified spectator video gives
reviewers eyes on the game. It cannot change a text trial into visual play.

The old Academy uses seven material ranks. Four historical certification
chapters have fifteen checks. Ten mission patches are awards in three tiers.
The historical solo protocol also used ten scheduled interventions drawn
from five situations. The practical missions and the open career answer
different questions. See [the curriculum audit](curriculum-audit.md).
Never add these tracks into one numerical character score.

### A future creative and functional ship trial

Before a separate design trial, invite the pilot to name a purpose, visual
inspiration, preferred silhouette and palette. Preserve its public design brief
and compare it to the submitted plan. Allow an explicit choice to decline.
Test funding, construction, equipping, crew, launch and actual service as
separate outcomes. For a hauler, look for delivered volume. For an escort,
measure the fate of the protected ship under a documented threat. A rescue
craft needs a recovered subject. A survey craft should find new information
and return. Report block roles and color counts where available. Never infer
creativity, taste or intent from geometry alone.

Record voluntary public plans and observable decisions. In an assisted teaching
track, preserve the unaided outcome and mark exactly where a hint, grant or
restored start enters the chain. Keep inherited assistance visible in later
stages. An uninterrupted open career should keep its own goals and resources.
