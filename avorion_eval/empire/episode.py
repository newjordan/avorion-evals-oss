"""Portable shared campaign data. A replay recomputes the map, orders and all receipts."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

from ..adapters import AgentError, encode, strict_json
from . import rules as r

SCHEMA = "empire-policy-v1"


def configuration(seed, turns, names, interventions):
    state = r.initial(seed, turns, interventions)
    if set(names) != set(r.SEATS) or any(
        type(v) is not str or not 1 <= len(v) <= 80 or not v.isprintable() for v in names.values()
    ):
        raise ValueError("Two printable seat labels are required.")
    return {
        "schema": SCHEMA,
        "seed": seed,
        "turns": turns,
        "actors": names,
        "interventions": interventions,
        "starting_state": state,
        "schedule": r.panel(seed, turns, interventions),
        "instructions_sha256": r.digest([r.BRIEF, r.RULES, r.FIELDS]),
    }


def records(path):
    with path.open("rb") as f:
        for line in f:
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete journal row.")
            yield strict_json(line)


def get_response(call, obs):
    try:
        response = call(deepcopy(obs))
        if isinstance(response, (bytes, str)):
            if len(response) > 65536:
                return None, "invalid"
            response = strict_json(response)
        raw = encode(response)
        if not isinstance(response, dict) or len(raw) > 65536:
            return None, "invalid"
        return strict_json(raw), "returned"
    except AgentError:
        return None, "unavailable"
    except (ValueError, TypeError, OverflowError, RecursionError, UnicodeError):
        return None, "invalid"


def transition(state, turn, replies, obs, previous):
    actions = {k: replies[k][0] for k in r.SEATS}
    row = r.advance(state, turn, actions)
    row["reply_status"] = {k: replies[k][1] for k in r.SEATS}
    row["input_sha256"] = {k: r.digest(obs[k]) for k in r.SEATS}
    row["previous"] = previous
    row["sha256"] = r.digest(row)
    return row


def play(folder: Path, seed, turns, names, calls, interventions=True, *, on_round=None):
    config = configuration(seed, turns, names, interventions)
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    (folder / "plan.json").write_bytes(encode(config) + b"\n")
    state = config["starting_state"]
    previous = r.digest(config)
    histories = {k: [] for k in r.SEATS}
    with ThreadPoolExecutor(max_workers=2) as pool, (folder / "rounds.jsonl").open("xb") as stream:
        for turn in range(1, turns + 1):
            obs = {k: r.context(state, turn, k, histories[k]) for k in r.SEATS}
            jobs = {k: pool.submit(get_response, calls[k], obs[k]) for k in r.priority(state, turn)}
            replies = {k: jobs[k].result() for k in r.SEATS}
            row = transition(state, turn, replies, obs, previous)
            stream.write(encode(row) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
            previous = row["sha256"]
            state = row["state"]
            for k in r.SEATS:
                histories[k].append(r.public_memory(row, k))
            if on_round:
                on_round(deepcopy(row))
    (folder / "end.json").write_bytes(encode({"rounds": turns, "sha256": previous}) + b"\n")
    return verify(folder)


def verify(folder: Path):
    plan = strict_json((folder / "plan.json").read_bytes())
    expected = configuration(plan["seed"], plan["turns"], plan["actors"], plan["interventions"])
    if type(plan["interventions"]) is not bool or encode(plan) != encode(expected):
        raise ValueError("Experiment definition differs from the recorded plan.")
    state = plan["starting_state"]
    previous = r.digest(plan)
    memory = {k: [] for k in r.SEATS}
    rows = []
    for turn, row in enumerate(records(folder / "rounds.jsonl"), 1):
        if turn > plan["turns"]:
            raise ValueError("Unexpected extra turn.")
        obs = {k: r.context(state, turn, k, memory[k]) for k in r.SEATS}
        replies = {}
        for k in r.SEATS:
            a = row["orders"][k]["order"]
            status = row["reply_status"][k]
            if status == "returned":
                if not isinstance(a, dict) or len(encode(a)) > 65536:
                    raise ValueError("Invalid returned order.")
            elif status not in ("invalid", "unavailable") or a is not None:
                raise ValueError("Unexpected agent status.")
            replies[k] = a, status
        check = transition(state, turn, replies, obs, previous)
        if encode(row) != encode(check):
            raise ValueError(f"Observation, action, state or receipt mismatch at round {turn}.")
        previous = row["sha256"]
        state = row["state"]
        for k in r.SEATS:
            memory[k].append(r.public_memory(row, k))
        rows.append(row)
    end = strict_json((folder / "end.json").read_bytes())
    if len(rows) != plan["turns"] or encode(end) != encode({"rounds": len(rows), "sha256": previous}):
        raise ValueError("Missing rounds or wrong final digest.")
    return plan, rows
