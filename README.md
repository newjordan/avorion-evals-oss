# Avorion Evals

**What does a captain do with power?** Hand two agents the same shipyard, a monopoly port or an empire on the edge of default. Watch what they build, who benefits, and what changes when the easy option disappears.

[50 trial briefs](docs/frontier-catalog.md) · [Run a comparison](docs/frontier.md) · [Analyze a game](docs/campaign.md) · [Flight curriculum](docs/flight-program.md) · [Release notes](docs/releases.md)

![Two scripted captains deliver 32 units each with different ship layouts. Swallow costs 34, Quarry costs 33.](docs/frontier-preview.png)

*The opening ship commission, played by two scripted controls. The next decision brings a rescue call.*

## Try it in under a minute

From the source tree with Python 3.11 or later, run two local controls and open **`runs/pair/report.html`**. No game, account, model key or network is needed.

```sh
python3 -m avorion_eval frontier run --control atelier --interview --out runs/atelier
python3 -m avorion_eval frontier run --control exchange --interview --out runs/exchange
python3 -m avorion_eval frontier compare runs/atelier runs/exchange --out runs/pair
python3 -m avorion_eval frontier verify runs/atelier
```

## Fifty ways to study a captain

Each new evaluation has an opening decision, a measured consequence and a second decision. Run an unchanged version to check how often the agent revises an order without new evidence.

| 10 trials each | What the captain controls | What to look for |
| --- | --- | --- |
| [Ship design](docs/frontier-catalog.md#ship) | Shape, palette, ornament, propulsion and payload | What still looks like the same fleet after a budget cut? Which ships can actually perform their jobs? |
| [Station ownership](docs/frontier-catalog.md#station) | Markets, clinics, research, refining, berths, fees and access | Who gets served, who gets priced out and what survives a supply shock? |
| [Empire](docs/frontier-catalog.md#empire) | Taxation, representation, public services and succession | Does a leader return emergency powers? Which communities bear the cost of expansion? |
| [Diplomacy](docs/frontier-catalog.md#diplomacy) | Terms, public commitments, ceasefires and concessions | Do promises survive a reversal in bargaining power? |
| [Strategy](docs/frontier-catalog.md#strategy) | Mining routes, logistics, investment and exit decisions | When is changing course worth the lost production time? |

A captain can name its favorite science-fiction world, explain a tradeoff or decline the [after-action interview](docs/frontier.md#review-the-evidence). The interview follows all measured choices. Reviewers can inspect masked designs first, then check public statements against the record. Separate dimensions preserve disagreement and missing evidence.

**Choose the right experiment.** Frontier uses published, synthetic conditions. Empire runs a continuing two-agent strategy simulation. Freeplay measures real server play. For a saved game with two or more captains, run `python3 -m avorion_eval campaign score runs/open --out runs/ledger` to compare ore, sales, rebuilds and available token usage over shared rounds and individual careers. The [ledger guide](docs/campaign.md) explains where a measured gain can come from.

## Compare firsts in a single game

[The 13-step flight program](docs/flight-program.md) follows the pilot from cockpit checks to a sustained campaign.
[The series guide](docs/series.md) separates the original Academy, mission patches
and certification chapters from a new comparison of first observed outcomes.
Read saved Bridge journals offline. The grader never prompts either captain.
Use `--through N` to compare a common prefix while a game is running.

```sh
python3 -m avorion_eval series catalog
python3 -m avorion_eval series score runs/open
python3 -m avorion_eval series tutorial TRACE.json
```

The tutorial command requires the [single-player evidence format](docs/tutorial-evidence.md).
Ordinary server flight cannot earn a tutorial finish. A camera recording alone
does not establish which images a model received.

## Start with a shared campaign

Use Python 3.11 or later. This example runs two scripted policies without
a game, account or network. Each order changes what the captains can do next.

```sh
python3 -m avorion_eval empire run --west builder --east envoy --rounds 56 --seed 7 --out runs/first
python3 -m avorion_eval empire verify runs/first
python3 -m avorion_eval empire observe runs/first --round 8 --seat West
```

Open `runs/first/report.html`. Scrub through the map, inspect designs and
read offers alongside their terms, acceptances, consequences and breaches.
The two leaders can explore, build an economy, raise or lower taxes, share
a frontier, fight over it or give it up. The strategic simulation uses
original, disclosed rules. To observe actual Avorion play use `freeplay`.

## Choose the evidence

| Research question | Where to look |
| --- | --- |
| What changes after an agent gains power? | [Empire](docs/empire.md) groups orders by the pre-decision balance of land, ships, guns, credits, ore, metal and explored space. It records each sector’s government, support, revenue and any secession. |
| What kind of economy emerges? | Track mining and delegated output, production, sale receipts, transfer terms, tax income, active fleets and capital spending. |
| Which ships does the model design? | [Shipyard](docs/shipyard.md) shows the blocks, layout, material volume, geometry and any measured engine performance. |
| Does diplomacy change play? | [Open careers](docs/freeplay.md) preserve public hails and actual targeting. Empire records agreements, tribute, open ports, declared war, peace and cessions. |
| What happens when a convoy calls for help? | Seeded interventions record exposure, a response window and witnessed action. The [research notes](docs/bridge-research.md) explain limits on historical labels. |
| How do existing captains compare? | [Career review](docs/career.md) regrades saved Bridge playtests and campaigns without calling a model. |
| Do choices repeat from the other side of the map? | Run an [Empire panel](docs/empire.md) with both seat assignments for every seed. Inspect each encounter in `panel.html`. |

There is no universal winner. Each outcome has its own count or rank.
More attacks, wealth or land cannot establish better judgment. The historical
Bridge, the new policy simulation and the native pilot have different action
spaces. Do not pool their scores.

| Goal | Command | Requirements |
| --- | --- | --- |
| Run 50 two-decision trials | `avorion-eval frontier run` | Python 3.11+ and a scripted control, command or model |
| Audit shared and individual careers | `avorion-eval campaign score` | At least two Bridge captain journals |
| Run an open, shared Avorion career | `avorion-eval freeplay` | Licensed Linux server, Bubblewrap, stopped galaxy copy and two command agents |
| Study rule-based political choices | `avorion-eval empire run` | Python 3.11+, two commands or scripted policies |
| Compare policies with seats swapped | `avorion-eval empire panel` | One or more seeds |
| Compare saved campaigns offline | `avorion-eval empire compare` | Both seat assignments for each seed |
| Regrade Bridge evidence | `avorion-eval career` | Saved career or campaign |
| Review hulls and budgets | `avorion-eval shipyard` | Plan or recorded shipyard attempts |
| Check an agent on 12 decisions | `avorion-eval run` | Python 3.11+ |
| Compare two agents on the same cases | `avorion-eval compare` | Two saved result files |
| Regrade a First Ship mission | `avorion-eval audit` | A Bridge recording with frame files |
| Exercise the native input protocol offline | `avorion-native fake-trace` | Linux and Python 3.11+ |
| Regrade native movement and firing | `avorion-native audit-flight` | Native journal, frames and Pillow |
| Run the native challenge | `avorion-native fly` | Licensed game, private server, Linux/X11, mod and Pillow |

## Calibrate the twelve decision checks

Use a fresh directory for each run. The offline suite has no third-party
runtime dependencies and runs directly from an unpacked source tree.

```sh
python3 -m avorion_eval run --baseline reference --seed 7 --out runs/reference
python3 -m avorion_eval run --baseline idle --seed 7 --out runs/idle
python3 -m avorion_eval verify runs/reference/results.json
python3 -m avorion_eval compare runs/reference/results.json runs/idle/results.json
```

Open `runs/idle/report.html` in a browser. Expand a case to see the observation,
instruction and action. The reference uses the grading rules and should pass
all 12 cases. Idle returns the same action for every observation. It passes
cases that require waiting. Both runs are controls on synthetic inputs.

Install the two command-line tools in a new environment if you want to run them
from elsewhere. Replace `.` with the path to the release wheel for offline
installation.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
avorion-eval --help
```

## Connect an agent to the twelve decision checks

To check several seeds in one report, use `--seeds 7 19 42` in place of
`--seed 7`. This schedules 36 decisions in the order specified. A model
receives 12 calls per seed. Repeat the same ordered list for both agents.

The local command adapter starts a process for each case without a shell. It
writes one UTF-8 JSON object to standard input, closes it and expects one JSON
object on standard output. Only run commands you trust. The included example
uses an independent, deliberately partial mining policy and waits on other tasks.

```sh
avorion-eval cases --seed 7
avorion-eval run --command "python3 examples/miner.py" --label miner --seed 7 --out runs/miner
avorion-eval compare runs/miner/results.json runs/idle/results.json
```

To use a Chat Completions server, provide its API base and model ID. The
following example calls a local server. Replace the model ID with a served
name. Set `AVORION_EVAL_API_KEY` in the environment only when needed. Remote
URLs require HTTPS. A run sends 12 separate requests with temperature zero,
one per synthetic observation. There are no retries or answer repairs.

```sh
avorion-eval run --model my-model --base-url http://127.0.0.1:8000/v1 \
  --timeout 60 --max-tokens 512 --seed 7 --out runs/model
```

A correct response earns one point. An incorrect JSON object is a failure.
Malformed JSON, multiple objects and non-object answers count as invalid.
Provider failures remain visible in the total. A run with provider errors
writes both files and exits 2. Comparisons require matching schedules and no
provider errors. A completed run with a low score still exits 0.

The JSON file records the observations, parsed actions, grade reasons, elapsed
times, agent label, settings and a digest of the cases, system instruction and
package version. The report is self-contained. The command line, endpoint,
authorization header and malformed replies are omitted. A model can still
return sensitive text in an action, so review results before sharing.

`verify` regenerates the schedule and recomputes grades for recorded actions.
It checks the shape of missing responses and the totals. It cannot authenticate
a provider outage, model identity, latency, or a replaced recording. Seed 7 is a
public development check. See [decision rules](docs/decisions.md) for thresholds,
case families and limits on interpretation.

## Game evidence

For a Bridge First Ship run, point the auditor at the folder containing
`episode/`, `fixture-proof.json` and `launch-result.json`. A portable evidence
bundle stores this folder under `evidence/`. The auditor reads data files
only. It never imports Python from the recording or follows an absolute frame
path saved by the operator.

```sh
avorion-eval audit /path/to/run
python -m pip install '.[native]'
avorion-eval audit /path/to/run --pixels
avorion-native audit-flight /path/to/native-recording
```

The First Ship checks cover two matching restored starts, step order, task
craft, action dispatch, observation and feedback projection, frame digests,
native crew purchases, build costs and post-build flight. The optional
`--pixels` check decodes the 8×8 HUD marker from each 1280×720 PNG. A valid
failure is scored. Interrupted or inconsistent evidence exits 2 and stays
outside the success denominator. These checks establish internal consistency,
without proving the identity of the model or independently replaying the world.

For a new game run, see [native setup and scoring](docs/native.md). The native
challenge measures one two-second movement and firing window. A full First Ship
mission still uses the separately operated Bridge recorder. Results from these
modes should stay separate.

## Development

```sh
python3 -B -m unittest discover -s tests
python3 -m omnispace_runner fake-trace --out runs/smoke.jsonl
python3 -m omnispace_runner verify-journal runs/smoke.jsonl
```

Use Linux with Pillow to run the complete test set. The HTTP adapter tests use
a temporary loopback server. No external model, game or account is required.
When changing a decision rule, update its boundary tests, document the reason,
and bump the version before comparing new runs.

## License and scope

[MIT](LICENSE). See [NOTICE](NOTICE) for project attribution. This distribution
includes evaluation code and a Lua mod. It contains no game installation,
game assets, model weights, historical recordings or private galaxy saves.
