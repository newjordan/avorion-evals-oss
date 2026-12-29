# Native flight check

The native path is a short instrument check for an operator with a licensed
Avorion client and dedicated server. It targets the Bridge setup for Avorion
2.5.13 on Linux. The client and server live on one test machine. No part of the
installation, a save, a Steam account or a model is included.

## What counts

A trial uses one aligned current frame, one JSON input program and a two-second
server execution window followed by 250 ms of settling. The player must be
flying a craft with an armed, active left-button weapon group. A pass requires
all of the following in the same episode.

* A valid action with a movement key, a nonzero relative aim command and a
  left-button press. All controls must be released in the program.
* Client observations for the dispatched input types, matching craft and
  camera identities, two distinct frame digests and the expected HUD markers.
* At least one metre of endpoint displacement, a server control-state event
  with firing active and positive remaining hull.

The receipt for pointer movement confirms motion only. The game does not
report an exact aim delta through this hook. Firing does not establish a hit.
The clock measures the server window. Transport delay can shorten the portion
available for input. The mod freezes tagged scenario entities during inference.
Use a quiet sector because unrelated objects can continue moving.

## Offline checks

```sh
python -m pip install '.[native]'
avorion-native mod-path
avorion-native fake-trace --out runs/test.jsonl
avorion-native verify-journal runs/test.jsonl
avorion-native audit-flight /path/to/native-recording
```

A fake trace checks the runner and hash chain. Only a recording with
`journal.jsonl` and the accompanying `frames/*.png` can be regraded by
`audit-flight`. A journal hash chain is unsigned. An intact prefix can have
a valid chain while missing its terminal event. The flight auditor requires
a complete episode, checks the input and evidence links, and recomputes the
challenge. It accepts historical native visual v2 single-step releases with
that layout. Older releases used a prompt prescribing the event sequence and
did not drain earlier control events before dispatch. Keep them separate
from new trials.

## Prepare a private test galaxy

Use a separate test account or isolated Linux desktop, an empty test sector,
a dedicated server and a 1280×720 X11 display with no other applications.
The native adapter focuses the game and sends real keyboard and mouse input.
Keep the server private. Never use a personal save, a shared display or a
multiplayer world. Run one operator at a time. The tool locks its console
path, but older Bridge processes use a different lock.

Install Pillow, xdotool, libX11, libXtst and either ImageMagick's `import` or
`xwd` plus `ffmpeg`. Use a stable installation path for the package because
the server mod configuration contains an absolute path. Start with a
dedicated test galaxy created by your game, then shut the server down.
In the following Bash examples, set the variables to your local paths and
IDs. `DATA` is the server data directory. `CLIENT_MODS` is the client's local
mods directory. `GAME` is the game installation directory.

```bash
avorion-native install-mod --user-mods-dir "$CLIENT_MODS"
avorion-native configure-mod --galaxy-dir "$DATA/training"
```

The installer refuses to overwrite an unrelated mod or unmanaged modconfig.
Enable the mod in the test client. Start the server from the game directory
with a named pipe as standard input and a new, line-buffered server log. A
minimal foreground launch for an already private, configured server follows.
Use absolute paths and the server settings appropriate for your installation.

```bash
umask 077
CONSOLE=$(mktemp -d)
echo "$CONSOLE"
mkfifo "$CONSOLE/server.in"
exec 9<>"$CONSOLE/server.in"
cd "$GAME"
stdbuf -oL -eL bin/AvorionServer --galaxy-name training --datapath "$DATA" \
  <"$CONSOLE/server.in" >"$CONSOLE/server.log" 2>&1
```

In another terminal set `CONSOLE` to the printed directory. Join that server
through the test client and enter the sector. Set `PLAYER` to the test
player's numeric server index and `CLIENT_PID` to the actual game process.
Use the dedicated display name in place of `:99` if needed.

```bash
server=(--fifo "$CONSOLE/server.in" --server-log "$CONSOLE/server.log" --player-index "$PLAYER")
view=(--client-pid "$CLIENT_PID" --display :99)
avorion-native bootstrap "${server[@]}"
avorion-native preflight "${server[@]}" "${view[@]}"
```

Bootstrap creates or resets a marked evaluation craft, provisions equipment
and crew and assigns it to the player. Use it only during fixture setup.
Confirm that the correct ship is under manual control, close dialogs and
enable its weapons. Save the preflight `state_sha256` as the expected starting
state. Stop the server normally and wait for shutdown. Seal the stopped
training galaxy with a declared seed label, then create a fresh clone.

```bash
avorion-native seal "$DATA/training" --seed 7
avorion-native clone "$DATA/training" "$DATA/trial-001"
```

The seed labels the fixture and does not generate a new world. Never start
the sealed training galaxy again. Launch `trial-001` with the same server
command, changing the galaxy name and using a fresh console directory. Join
with the client. Update the Bash arrays with the new console paths and
client PID. Check preflight against the frozen fingerprint, including the
player and craft identities. If they differ, inspect the fixture and restore
procedure before attempting a run.

## Run and inspect

Set `EXPECTED` to the training fingerprint and use a fresh output path.

```bash
avorion-native preflight "${server[@]}" "${view[@]}"
avorion-native fly "${server[@]}" "${view[@]}" --snapshot "$DATA/training" \
  --expected-state "$EXPECTED" --scripted --out runs/control
avorion-native audit-flight runs/control
```

The scripted control presses W, adjusts aim and fires. For a visual agent,
start from another freshly cloned galaxy. Repeat the connection and preflight
steps and replace `--scripted` with `--model my-vision-model --base-url
http://127.0.0.1:8000/v1`. Change the output path for every attempt.
The selected Chat Completions provider receives the actual frame. Prefer
a local endpoint and keep the saved frames and journal private.

The agent sees the goal and constraints and chooses its input timings.
The live runner restricts keys to W, A, S and D, the left mouse button,
relative mouse motion and waits. At most 16 events are accepted, spaced by
at least 50 ms. A malformed response becomes a no-op. A provider error,
lost alignment, missing input receipt or inconsistent recording invalidates
the attempt. The CLI exits 2 on invalid evidence. Read `passed` for the task
outcome of a valid run.

The stopped reference hash and observed initial state are checked separately.
There is no independent proof that the running server loaded the named clone,
no model-weight attestation and no automatic admission to a research study.
