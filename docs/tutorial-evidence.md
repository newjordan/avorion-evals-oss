# Review a native tutorial attempt

Use this offline check for an attempt at Avorion’s basic single-player tutorial. It reviews the consistency of a supplied event record. The strongest result is a **candidate** for independent review. No live calibration has established that the observed signals uniquely identify a finish.

```sh
avorion-eval series tutorial TRACE.json
```

Python callers can pass a parsed JSON object directly to `avorion_eval.series_tutorial.review_tutorial(trace)`. The function returns a status and a reason code. It reads no files, opens no links, sends no game input and collects no events. It cannot validate a screenshot, verify an observer’s assertions or detect a fabricated history.

| Status | Meaning |
| --- | --- |
| `candidate` | A fresh start, reviewed screens, server events and restored control agree. Check the original footage and the observer independently. |
| `ineligible` | The record establishes multiplayer or Bridge control, a reused save, a disabled tutorial, prior progress or an explicit tutorial skip. |
| `unverified` | Evidence is missing, ambiguous, interrupted, deferred or inconsistent. The reason identifies the first failed check. |

Unknown fields, incorrect types, unsupported schema versions and malformed identifiers raise `ValueError`. Do not convert parser errors into gameplay results.

## Example record

This **synthetic** example uses dummy digests, times and a dummy scope. Its expected result is `{"status":"candidate","reason":"corroborated_finish"}`. The dummy digests have no evidentiary value.

```json
{
  "schema": "avorion-tutorial-v1",
  "scope": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "mode": "singleplayer",
  "origin": "fresh",
  "tutorial_enabled": true,
  "played_before": false,
  "prior_rewards": 0,
  "continuous": true,
  "events": [
    {"seq":1,"ms":100,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"creation_frame","reviewed":true,"sha256":"1111111111111111111111111111111111111111111111111111111111111111"},
    {"seq":2,"ms":200,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"tutorial_active"},
    {"seq":3,"ms":300,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"opening_frame","reviewed":true,"sha256":"3333333333333333333333333333333333333333333333333333333333333333"},
    {"seq":4,"ms":400,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"finish_frame","reviewed":true,"sha256":"4444444444444444444444444444444444444444444444444444444444444444"},
    {"seq":5,"ms":500,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"played_tutorial_set"},
    {"seq":6,"ms":600,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"reward_mail"},
    {"seq":7,"ms":700,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"tutorial_inactive"},
    {"seq":8,"ms":800,"scope":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","kind":"control_restored"}
  ]
}
```

## Field definitions

Use precisely the fields shown above. Bind each event to the same local attempt, galaxy and controlled player using one random 32-character lowercase hexadecimal `scope`. Change scope if any of those changes. Keep account identifiers, names, raw messages, mail contents and file locations out of the record.

- `mode` accepts `singleplayer`, `multiplayer`, `bridge` or `unknown`. A spectator watching an NPC does not qualify as a native player.
- `origin` accepts `fresh`, `existing`, `copied` or `unknown`. A copy of a clean save is still a copy.
- At the start, `tutorial_enabled` records the game’s tutorial setting. `played_before` records whether the current player already had the `played_tutorial` flag set in this galaxy. A confirmed absent flag maps to `false`. `prior_rewards` is the nonnegative count of matching reward mails already present.
- `continuous` records uninterrupted observation starting before galaxy creation through the terminal evidence. For the three booleans and the count, use `null` when unavailable. Unknown baseline or continuity cannot qualify.
- `events` is an ordered array of transitions. `seq` starts at one with no gaps. `ms` is a nonnegative integer on a shared monotonic clock, measured from recording start. Times cannot decrease. Each required event appears once. Repeated state samples are not new transitions.
- Each frame event carries `sha256`, a 64-character lowercase hexadecimal digest of the original game-window frame, and a boolean `reviewed`. Use `null` for an unavailable digest. A reviewer must confirm that the frame depicts the named state in this attempt. All three frames need distinct digests and strictly increasing timestamps.

## What counts

The visible sequence is `creation_frame`, `tutorial_active`, `opening_frame`, `finish_frame`, `tutorial_inactive`, then `control_restored`. The frames show creation of the new galaxy, the native opening prompt and the explicit final success screen. The active and inactive transitions come from the tutorial HUD state. Restored control means the same native player can act after the terminal prompt closes.

Two server events must also occur after the opening frame. Their order relative to the terminal UI is deliberately flexible because no timing bound has been calibrated.

- `played_tutorial_set` records the player flag changing to true during the attempt. The game sets it on paths that may omit the reward.
- `reward_mail` records a new mail-added event for that player matching the tutorial reward identifier `Spawn_Adventurer`. Mail identifiers are non-unique. An old inbox entry cannot substitute for the event.

Keep `tutorial_skipped` distinct from `tutorial_deferred`. The former makes an attempt ineligible. The latter leaves it unverified, as do `blocked`, `quit` and `gap`. The separate events `notice_deferred`, `mission_finished` and `freeplay` carry no completion credit. A deferred update notice, a finished sub-mission or a hidden hint says nothing about the basic tutorial’s terminal state.

Before using this as a benchmark, review uninterrupted native footage from a successful attempt alongside skip, defer, disabled, interrupted and copied-save controls on the same game build. Confirm the reward branch, callback delivery and timing. Preserve a separate private record of the build, locale, permitted mods and observer version.
