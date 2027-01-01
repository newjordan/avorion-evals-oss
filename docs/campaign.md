# Campaign ledger

The ledger compares named captains in one Bridge run. It reads saved files. It sends no orders, prompts or model requests.

```sh
python3 -m avorion_eval campaign score runs/open --out runs/ledger
python3 -m avorion_eval campaign verify runs/open runs/ledger
```

Use `--through 120` on the score command to read only a sealed prefix through round 120. Each seat needs a regular `career-NAME.jsonl` file. Use letters, digits, hyphen or underscore in names. Put only careers from the same game in the directory. The reader verifies seat and round fields, contiguous turns from one, acceptance records, finite values, JSON uniqueness and record boundaries. It rejects rows after a loss. With a requested cutoff, an earlier end needs an explicit loss. A short file without a loss in an uncapped run remains an observed prefix. Treat its ending as censored.

The HTML shows two tables. **Common rounds** ends with the shortest record, including its last decision. **All observed rounds** keeps each captain's full observed career up to the cutoff. Differences in survival, missing observations and elapsed time can change totals. A later solo turn never enters a shared comparison. The reader cannot recover unrecorded turns, detect a missing participant or establish by itself that multiple files came from one server. Preserve an independent roster and run manifest.

## What to report

| Measure | Evidence and exclusions |
| --- | --- |
| Gross ore | Positive changes in named ore in the flagship's pre-order and post-order hold snapshots, across adjacent samples. Starting stock is excluded. Generic Ore, scrap, other goods, refined metal and escort holds are excluded. |
| Origin of a gain | Standing orders continue between decisions, including on rejected turns. A receipt can reflect a pickup or a transfer. Exact origin is unknown. Use [Series](series.md) for harvest-linked milestones. |
| Hull changes | Accepted builds and travel can change the ship ID. Count positive changes separately in `identity_boundary_ore` as a subset of gross ore. A restored unchanged stock earns zero. Unexplained identity changes and missing inventory break continuity. |
| Cross-check | Where available, compare the recorded `material_acquired` ledger with initial stock plus observed gains each round. Counter discrepancies, gaps and coverage are visible. The counter may include bare material names that the stricter ore calculation excludes. |
| Sales | Require an accepted sell receipt, a positive quantity, a positive credit receipt and a matching before-to-after balance change. Other trades remain unmatched. Receipts and ending balance answer different questions. |
| Refining and capital | Keep reported refining yield and paid refit materials separate from paid rebuild materials. The underlying ledger and [Series](series.md) support stricter debit checks. |
| Ship capability | Record hold volume before and after paid rebuilds. Extra capacity is used only when a later load on that same enlarged hull exceeds the former capacity. A later rebuild or replacement ends observation. Quantity of goods cannot substitute for volume. |
| Ship design | For supplied block plans, compute normalized layout fingerprints, dimensions and functional volume. A repeated layout can use different materials. A missing plan supplies no geometry. |
| Congestion | Count pre-order holds at least 99% full with measured free and maximum volume. A full cargo hold can be deliberate. |
| Usage | Sum available `client.usage.total_tokens` or input plus output. Cached and reasoning counts are subsets. Reject inconsistent totals and impossible subsets. Missing calls remain uncovered. No dollar estimate is inferred. |
| Efficiency | Gross observed ore per 1,000 tokens requires positive metered usage on every round, usable ore observations, no inventory gaps and no counter discrepancy. It measures one task only. |
| Invalid targets | Check the submitted target against the pre-order scan. The ledger separates visible objects of an ineligible kind, absent IDs and incomplete scans. It records the round, eligible channels, observed channels, occurrence count for that verb, ID and category, and available usage. It omits target IDs. Another malformed field can also invalidate the order. |
| Survival | The last state records an explicit loss, a surviving observation or unknown. It establishes no cause of loss. |

`results.json` also includes first observed gains by tier, accepted actions, command failures, paid rebuild records, unmetered round counts, observed sectors and journal digests. `verify` re-reads the original source prefix. Changed records, including fields outside the metrics, invalidate it. Neither filenames nor hashes authenticate a captain or establish a causal explanation.

## Run design

Before starting, record the exact model, harness build, observation modality, server and mod revisions, seed, starting inventories, seat assignment, clock and stop rules. Keep the same tutorial and command set across seats. Log actual delivery of images separately from screenshots on disk. Preserve matched stills, checkpoints, decision receipts, and bounded footage around milestones privately. Announce measurement changes in advance and mark any recording gaps.

Report repeat runs with seat swaps, shared exposure and individual careers. Preserve rejected orders, interruptions, terminal losses and missing usage. Separate time waiting for an inference from time the server simulated. A good report lets a reader reconstruct a turning point from a visible state, a submitted order and a subsequent physical or economic change.
