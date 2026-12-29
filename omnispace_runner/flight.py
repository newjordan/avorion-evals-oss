"""Regrade the one-window native flight and firing conformance task."""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from avorion_eval.adapters import strict_json
from .avorion import _state_delta
from avorion_eval.pixels import frame_nonce
from .journal import read_events, verify_journal
from .types import InputProgram, flight_errors, semantic_hash, validate_program


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _frame(directory, observation, craft):
    frame = observation["frame"]
    _require(frame["alignment_verified"] is True and observation["ui_state"] == "gameplay"
             and frame["camera_entity_id"] == frame["controlled_entity_id"] == craft
             and frame["observation_id"] == observation["observation_id"]
             and frame["window_id"] and (frame["width"], frame["height"]) == (1280, 720),
             "frame identity or alignment mismatch")
    # Only use the basename under this recording. Never follow historical absolute paths.
    frames = directory / "frames"
    path = frames / Path(frame["artifact_path"]).name
    _require(not frames.is_symlink() and not path.is_symlink() and path.is_file()
             and path.suffix == ".png", "missing or unsafe frame")
    _require(path.stat().st_size <= 32 * 1024 * 1024, "oversized frame")
    data = path.read_bytes()
    _require(hashlib.sha256(data).hexdigest() == frame["sha256"],
             "frame hash mismatch")
    nonce = frame_nonce(data)
    _require(nonce == frame["nonce"], "HUD nonce mismatch")
    return frame


def _grade(directory):
    path = directory / "journal.jsonl"
    _require(not path.is_symlink() and path.is_file(), "missing journal")
    chain = verify_journal(path)
    _require(chain.ok, "invalid journal chain")
    events = list(read_events(path))
    episode = events[0]["episode_id"]
    _require(episode and all(e["episode_id"] == episode for e in events), "mixed episodes")

    def records(kind):
        return [e["payload"] for e in events if e["event_type"] == kind]

    def one(kind):
        items = records(kind)
        _require(len(items) == 1, "expected one " + kind)
        return items[0]

    _require(events[0]["event_type"] == events[-1]["event_type"] == "runner_state"
             and events[0]["payload"]["to"] == "reset" and events[-1]["payload"]["to"] == "complete"
             and events[-1]["step_index"] == 1, "expected one complete native step")
    assertions = records("quality_assertion")
    _require(len(assertions) >= 2 and all(item["valid"] is True for item in assertions),
             "failed quality check")
    reset, inference = one("reset_receipt"), one("model_inference")
    decision, receipt = one("decision"), one("step_receipt")
    _require(reset["protocol"] == "native_visual_v2" and (reset["environment_reset_verified"] is True
             or reset.get("reference_state_verified") is True)
             and reset["episode_id"] == receipt["episode_id"] == episode, "wrong protocol or episode")
    _require(inference.get("error") is None and inference["simulated_time_advanced_s"] == 0,
             "provider error or state drift")
    before, after = records("observation")
    pre, post = receipt["pre_state"], receipt["post_state"]
    craft = pre["craft_id"]
    _require(craft and craft == post["craft_id"] and pre["player_id"] == post["player_id"]
             and reset["initial_fingerprint"] == semantic_hash(pre) == before["state_fingerprint"], "craft or starting state mismatch")
    f0, f1 = (_frame(directory, obs, craft) for obs in (before, after))
    _require(f0["sha256"] != f1["sha256"] and f0["nonce"] != f1["nonce"]
             and f0["observation_id"] != f1["observation_id"]
             and f0["player_id"] == f1["player_id"] == pre["player_id"]
             and f0["sector"] == f1["sector"] and f0["window_id"] == f1["window_id"],
             "repeated or mismatched observations")
    request = inference["request"]
    _require(request["frame_sha256"] == f0["sha256"] and request["semantic_observation"] is None
             and request["episode_id"] == before["episode_id"] == after["episode_id"] == episode
             and request["observation_id"] == inference["observation_id"]
             == before["observation_id"] == receipt["observation_id"],
             "model observation mismatch")
    program = InputProgram.from_mapping(decision["validated_request"])
    _require(validate_program(program, episode_id=episode,
                              observation_id=before["observation_id"]).accepted
             and not flight_errors(program) and receipt["action_id"] == program.action_id
             and receipt["accepted"] is True and receipt["execution_engine_s"] == 2,
             "invalid action or execution window")
    valid_action = decision["validated"] is True
    if valid_action:
        raw = inference["raw_output"]
        parsed = InputProgram.from_mapping(strict_json(raw) if isinstance(raw, str) else raw)
        _require(parsed == program and not decision["validation_errors"], "action substitution")
    else:
        _require(all(e.kind.value == "wait" for e in program.events), "invalid action was executed")
    requested = records("requested_input_event")
    _require(len(requested) == len(program.events) and all(
        item["sequence"] == i and item["action_id"] == program.action_id
        and item["event"] == decision["validated_request"]["events"][i]
        for i, item in enumerate(requested)), "requested event mismatch")
    inputs, engine = records("client_receipt"), records("engine_event")
    _require(inputs == receipt["client_receipts"] and engine == receipt["engine_events"]
             and len(inputs) == len(program.events), "inconsistent event records")
    for i, (event, item) in enumerate(zip(program.events, inputs)):
        _require(item["sequence"] == i and item["requested"] == event.to_dict()
                 and item["client_seen"] is True and item["injected"] is True,
                 "input missing from client")
    _require(all(e["subject_entity_id"] == craft for e in engine), "wrong engine subject")
    _require(_state_delta(pre, post) == receipt["state_delta"] == one("state_delta")["delta"],
             "state delta mismatch")
    for state in (pre, post):
        _require(len(state["position"]) == 3 and all(type(v) in (float, int)
                 and math.isfinite(v) for v in state["position"]), "invalid position")
    distance = math.dist(pre["position"], post["position"])
    _require(math.isfinite(distance), "invalid displacement")
    actions = [item["requested"] for item in inputs]
    checks = {
        "valid_action": valid_action,
        "move_input": any(e["kind"] == "key_down" and e["key"] in "WASD" for e in actions),
        "moved_at_least_1m": distance >= 1,
        "aim_input": any(e["kind"] == "mouse_move_relative" and (e["dx"] or e["dy"])
                         for e in actions),
        "fire_input": any(e["kind"] == "button_down" and e["button"] == "left" for e in actions),
        "firing_observed": any(e["kind"] == "control_state" and e["payload"].get("firing") is True
                               for e in engine),
        "survived": post["hull"] > 0,
    }
    return {"valid": True, "passed": all(checks.values()), "checks": checks,
            "displacement_m": distance, "client_receipts": len(inputs),
            "frames_checked": 2, "journal_head": chain.final_hash}


def audit_flight(directory):
    try:
        data = _grade(Path(directory))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError,
            RecursionError, OverflowError, ImportError) as exc:
        data = {"valid": False, "passed": False, "error": str(exc)}
    return {"schema": "avorion-flight-check-v1", "research_admitted": False, **data}
