# Avorion Evals

Evaluate an agent on mining, ship readiness and exploration decisions. Regrade
existing First Ship missions. Run a short native flight challenge on a dedicated
Avorion test server. Each mode has its own evidence and score.

| Goal | Command | Requirements |
| --- | --- | --- |
| Check an agent on 12 decisions | `avorion-eval run` | Python 3.11+ |
| Compare two agents on the same cases | `avorion-eval compare` | Two saved result files |
| Regrade a First Ship mission | `avorion-eval audit` | A Bridge recording with frame files |
| Exercise the native input protocol offline | `avorion-native fake-trace` | Linux and Python 3.11+ |
| Regrade native movement and firing | `avorion-native audit-flight` | Native journal, frames and Pillow |
| Run the native challenge | `avorion-native fly` | Licensed game, private server, Linux/X11, mod and Pillow |

## First run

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

## Connect an agent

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
