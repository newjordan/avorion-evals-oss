# Run a private Avorion server for open careers

Use the [freeplay harness](freeplay.md) to run captains. The Python interface
below is for an operator connecting an evaluation harness to a local,
headless Avorion dedicated server. Every context starts a fresh copy of
one galaxy. No Steam client, display or connected player is needed.

## Requirements

* Linux with Python 3.11 or later, Bubblewrap (`bwrap`) and GNU coreutils
  (`stdbuf`) available under `/usr/bin` or `/bin`. The host must permit the
  namespaces and mounts requested by Bubblewrap. There is no direct-launch
  fallback.
* Your own licensed Linux game installation with an executable
  `bin/AvorionServer` and the original `data/scripts/commands` and
  `data/scripts/lib` directories. The package supplies two Bridge scripts
  separately from the game.
* A trusted, dedicated **stopped galaxy**. Point `template` at the directory
  containing `server.ini`, its sectors and other save files. Make an offline
  snapshot after a clean server shutdown. Keep it outside the game directory.
  Use ordinary files and directories, without symbolic links, hard-linked
  files, FIFOs or sockets. Use a galaxy that can load with mods disabled.
* Enough disk space for a fresh galaxy copy, script staging, server logs and
  play. The host temporary directory defaults to `/tmp`. Set `TMPDIR` to a
  writable directory outside the game and template to use another disk.

Use only trusted installations, snapshots and harness code. Copy checks can
detect some changes during copying but cannot certify that every writer
has stopped. A snapshot taken during play can be internally inconsistent.

## Check a sector

Replace the paths and choose a sector present in your test galaxy.

```python
from pathlib import Path
from avorion_eval.server import IsolatedServer

game = Path("/path/to/Avorion")
template = Path("/path/to/stopped-test-galaxy")

with IsolatedServer(game, template) as server:
    result = server.step({
        "cmd": "observe",
        "sector": [-302, -333],
        "who": "Scout",
    })
    print("Sector observation succeeded", result.get("ok") is True)
```

An observation can succeed before any named ship exists. The freeplay
harness handles spawning, action validation and scoring. Supply the same
two paths to its `--game` and `--template` arguments. Keep results in a
separate directory.

## Transport contract

Call `step(order)` once at a time inside the context. Pass a JSON-compatible
dictionary with `sector` set to two integers between −500 and 500. Optional
`who`, `owner` and `ship_name` values accept 1–20 ASCII letters, digits,
underscores or hyphens. The NPC interface rejects player selection,
untrusted mode, raw console commands and unsupported operations.

| Purpose | Bridge commands |
| --- | --- |
| Observe | `observe`, `fleet` |
| Set up a scenario | `spawn`, `despawn`, `replenish`, `bait` |
| Direct a ship | `order`, `commission`, `refit`, `build` |

The trusted harness owns setup commands. Give agents the harness's limited
decision interface, never a server handle. The server's network namespace
applies to the game only. Agent commands and their model providers run
outside it under operator control.

The reply is the decoded Bridge object. Check `ok`, `order_ok` and relevant
receipts before attributing an effect. An explicit `loaded=false` means the
sector load was triggered before any action ran. The transport waits 2.5
seconds and tries again, up to 12 total requests. A missing or ambiguous
reply leaves the action outcome unknown. The context then refuses further
orders to prevent an accidental duplicate.

## What the sandbox changes

Bubblewrap creates private network, process, IPC and hostname namespaces.
The game sees read-only system executables and libraries, a private temporary
home, a synthetic account entry and the installation mounted read-only at
`/game`. The operator's home, runtime sockets and environment are absent.
The configured server ports exist inside the private network namespace.

Temporary copies of the two script directories provide mount points even
on a clean installation. The packaged `world.lua` and
`spacecaptainjson.lua` are mounted read-only over those private locations.
The writable galaxy lives at `/eval/galaxy` and has an empty mod list.
It receives fresh exchange files, regardless of previous logs or command
files in the source. The console receives short, fixed-format paths
independent of host directory lengths. Order content travels as JSON.

Exiting the context sends `/stop`, waits for orderly shutdown, escalates
to termination if needed and removes the temporary copy. Startup failure
and exceptions also trigger cleanup. A host crash or hard kill may leave
temporary files behind. Keep scratch storage private.

## Troubleshooting

Invalid commands raise `ValueError`. Setup, isolation and transport failures
raise `ServerError` with a short diagnostic. Host paths and console logs
are excluded from these messages. If startup fails, check the Linux
executable, system libraries, Bubblewrap permissions and template
compatibility. A missing result can also mean the selected sector did not
load. Begin a fresh context after a transport failure.

The transport tests use a simulated process and synthetic files.

```sh
python -B -m unittest discover -s tests -p test_server.py
```
