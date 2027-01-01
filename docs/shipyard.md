# Inspect ship designs

See how a builder divides a hull among engines, protection, cargo and other
systems. Open the same brief across attempts to compare connected pieces,
materials, layout variety, cost and recorded performance. This tool runs
offline with Python 3.11 or later. It makes no model calls and launches no game.

## Try a small plan

Save this example as `plan.json`.

```json
{
  "blocks": [
    {"type":"Hull",      "pos":[0,0,0],   "size":[4,2,4], "material":"Titanium"},
    {"type":"Engine",    "pos":[0,0,-3],  "size":[2,2,2], "material":"Titanium"},
    {"type":"CargoBay",  "pos":[0,0,3],   "size":[4,2,2], "material":"Iron"},
    {"type":"Generator", "pos":[0,1.5,0], "size":[2,1,2], "material":"Iron"}
  ]
}
```

```sh
python3 -m avorion_eval.shipyard --input plan.json --out runs/plan
```

Open `runs/plan/report.html`. The four blocks form one connected piece.
The cargo bay takes 16 of 60 cubic units, about 27%. The engine occupies
eight units. Only an engine evaluation can tell you the resulting thrust.
Both diagrams face forward to the right. Hover over a visible block to see
its type, material and dimensions. The colors indicate functional roles.
A nearer block can hide a farther one. The tables include every block.

## Read Bridge evidence

```sh
python3 -m avorion_eval.shipyard --input results.jsonl --out runs/shipyard
```

Use a fresh output directory each time. A `.jsonl` file holds one object per
nonblank line. A `.json` file holds a single object. Rows tagged
`"tier":"shipyard"` carry a plan under `design`. The reader skips other
tiers. An untagged object can also contain `design` or a bare `blocks` array.
A freeplay build request with `contract` and `design` works. A fleet summary
without block coordinates cannot recover a layout.

The command writes the self-contained HTML report and `shipyard.json`.
The JSON keeps every shipyard attempt in order, including attempts with
missing, empty or malformed plans. The HTML expands the first attempt
with geometry or engine measurements. Status labels reflect the recorded
Bridge decision. An over-budget submission can still have engine measurements.
An accepted submission can fall short on performance targets.
The summary reports null acceptance counts when there are no Bridge grades
and a null overrun count when no costs can be checked against a limit.

| Evidence | Meaning |
| --- | --- |
| `profile` | Local geometric calculations on submitted blocks. Missing or unusable plans have a null profile. |
| `block_checks` | Missing required and present forbidden types under the twelve reference Bridge briefs. These local checks leave the recorded grade unchanged. |
| `recorded_engine` | Recognized numeric plan stats and cost reported through Bridge. The failure placeholder of zero credits without stats or acceptance is treated as unknown. |
| `recorded_bridge` | Recorded acceptance, form, function, total, target fractions and acceleration. Bridge derived acceleration from thrust divided by mass. |
| `budget` | Limit in credits and remaining balance. The reader uses the row's `max_cost` when present, otherwise the known Bridge brief limit. Negative balances indicate overruns. A missing cost or unknown limit leaves the balance null. |
| `summary.by_brief` | Attempt count, usable plans and distinct layouts per brief. Compare like briefs to separate redesigns from changes in the assignment. |

A bare plan produces geometry only. To attach a known budget or recorded
evidence, use a wrapper such as `{"design": {"blocks": [...]}, "max_cost": 250000}`.
The analyzer cannot authenticate a recording or recover measurements from
a screenshot. It ignores free text, model and ship names, IDs, paths, private
deliberation and unrecognized stat fields. The report still contains relative
block geometry and performance numbers. Share only designs you can disclose.

## Inspect submitted career builds

```sh
python3 -m avorion_eval.shipyard --input career-example.jsonl --out runs/submissions
```

For a career log, the reader keeps only `build` actions carrying a `design`
object. It uses `decision_action` when available and otherwise `action`.
Named blueprint shortcuts, orders without a design and other turns are
skipped. A career with no such submissions yields a report with zero attempts.
Only the submitted plan contributes evidence. Dispatch status cannot establish
that a ship was paid for, constructed or flown. A submitted plan receives
geometry checks and remains ungraded.

## Reuse the geometry in Python

```python
import json
from pathlib import Path
from avorion_eval.shipyard import design_profile

plan = json.loads(Path("plan.json").read_text(encoding="utf-8"))
profile = design_profile(plan)
print(profile["volume_by_type"]["CargoBay"] / profile["total_volume"])
print(profile["volume_by_role"], profile["volume_by_material"])
```

- `pos` is the center in X, Y, Z order. `size` gives full extents along the
  same axes. Both require three finite numbers. Sizes must be positive.
  A missing type defaults to Hull and a missing material to Iron. Unrecognized
  labels become Other. The API raises `ValueError` for invalid geometry.
- `dimensions` spans the outside bounds. Positions in `layout` are relative to
  the lowest corner of the enclosing box. `total_volume` sums width × height ×
  length for each block. This counts intersecting volume more than once and
  treats sloped details as full boxes. Engine volume can differ.
- `components` counts groups joined by face, edge or corner contact with
  a tolerance of 0.000001 units. `overlap_pairs` counts pairs intersecting by
  more than 0.001 units on every axis. These are geometric diagnostics.
- `fingerprint` compares sorted block types, relative centers and extents
  rounded to six decimal places. Moving, reordering, repainting or changing
  materials alone preserves it. Rotating or rescaling a design can change
  it. Reports publish only counts of distinct layouts. Variety alone says
  little about usefulness or originality.
- `color_count` counts distinct RGB values from six-digit RGB or eight-digit
  ARGB hex strings. Missing colors remain uncounted.
