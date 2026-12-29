"""Audit local mission evidence without executing or importing any run contents.

The caller supplies a run directory. Historical absolute image paths are labels
only. Image reads are restricted to regular files in the local episode/frames.
The result intentionally omits filenames, raw observations and model text.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
from pathlib import Path, PurePosixPath

from .crew_transaction import audit_purchase
from .decision import extract_json
from .feedback import feedback
from .fixture import start_signature
from .observation import instruments
from .mission import score


class EvidenceError(ValueError):
    """A safe diagnostic whose message contains only audit-defined text."""


def _require(ok, reason):
    if not ok:
        raise EvidenceError(reason)


def _bytes(path: Path, limit=16 * 1024 * 1024) -> bytes:
    _require(not path.is_symlink() and path.is_file(), "missing_or_unsafe_file")
    _require(path.stat().st_size <= limit, "file_too_large")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit, "file_too_large")
    return data


def _unique(pairs):
    value = dict(pairs)
    _require(len(value) == len(pairs), "duplicate_json_key")
    return value


def _finite(text):
    value = float(text)
    _require(math.isfinite(value), "nonfinite_number")
    return value


def _object(text):
    value = json.loads(text, object_pairs_hook=_unique,
                       parse_constant=_finite, parse_float=_finite)
    _require(isinstance(value, dict), "expected_json_object")
    return value


def _read(path):
    return _object(_bytes(path).decode("utf-8"))


def _same(left, right):
    # JSON booleans and numbers are distinct even though True == 1 in Python.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False)


def _start(root, episode):
    proof = _read(root / "fixture-proof.json")
    start = _read(episode / "start.json")
    craft = start["raw"]["ship"]["id"]
    _require(proof["first_ship_restore_verified"] is True and
             proof["task_craft_id"] == craft and
             _same(proof["sector"], start["raw"]["sector"]), "fixture_mismatch")
    signature = start_signature(start["raw"], proof["sector"])
    starts = proof["starts"]
    _require(_same(signature, start["signature"]) and
             signature["sha256"] == start["expected_hash"] and
             isinstance(starts, list) and len(starts) >= 2 and
             all(_same(entry["first_ship_signature"], signature) for entry in starts),
             "start_signature_mismatch")
    return craft


def _frame(folder, row, phase, craft, used, pixels):
    frame = row[phase + "_frame"]
    vision, alignment = frame["vision"], frame["view_alignment"]
    _require(frame["ok"] is True and vision["ok"] is True and
             vision["fiducial_ok"] is True and vision["fiducial_nonce"] is not None and
             _same(vision["fiducial_nonce"], vision["fiducial_expected"]) and
             frame["phase"] == phase and _same(frame["turn"], row["turn"]) and
             alignment["aligned"] is True and alignment["controlled_entity_id"] == craft and
             row[phase]["ship"]["id"] == craft and _same(frame["state"], row[phase]),
             "frame_state_or_alignment_mismatch")
    recorded = PurePosixPath(vision["path"])
    _require(recorded.parent.name == "frames" and recorded.suffix == ".png" and
             ".." not in recorded.parts and "\\" not in str(recorded) and ":" not in recorded.name and
             (recorded.parent.parent.name == "episode" or len(recorded.parts) == 2),
             "unsafe_frame_path")
    # Only the basename crosses the boundary from historical to local paths.
    data = _bytes(folder / recorded.name, 32 * 1024 * 1024)
    digest = hashlib.sha256(data).hexdigest()
    _require(data.startswith(b"\x89PNG\r\n\x1a\n") and digest == vision["sha256"],
             "frame_hash_or_format_mismatch")
    _require(digest not in used, "reused_frame")
    if pixels:
        from ..pixels import frame_nonce
        try:
            nonce = frame_nonce(data)
        except ImportError as exc:
            raise EvidenceError("install_native_extra_for_pixels") from exc
        except (OSError, ValueError) as exc:
            raise EvidenceError("invalid_frame_pixels") from exc
        _require(nonce == vision["fiducial_nonce"], "frame_nonce_mismatch")
        _require(nonce not in used, "reused_frame_nonce")
        used.add(nonce)
    used.add(digest)
    return data


def _purchase(row, craft, player):
    decision = row["decision"] or {}
    result = row.get("result", {})
    if result.get("request_dispatched") is not True:
        _require("purchase_audit" not in row, "purchase_without_dispatch")
        return 0
    quote = result["hiring_preflight"]
    _require(decision["action"] == "hire_crew" and
             type(decision["quantity"]) is int and 1 <= decision["quantity"] <= 100 and
             decision["quantity"] == quote["quantity"], "purchase_request_mismatch")
    actual = audit_purchase(
        row["before"], row["after"], craft_id=craft, player_index=player,
        station_id=decision["station_id"], offer_index=decision["offer_index"],
        quantity=quote["quantity"], quoted_total=quote["native_cost"],
        money_conversion="positive_total_truncation_v1")
    _require(actual["purchase_corroborated"] and _same(actual, row["purchase_audit"]),
             "purchase_evidence_mismatch")
    return 1


def _check_input(messages, row, config, image, previous):
    _require(isinstance(messages, list) and
             [message["role"] for message in messages] == ["system", "user"] and
             isinstance(messages[0]["content"], str) and messages[0]["content"].strip(),
             "invalid_request_messages")
    parts = messages[1]["content"]
    _require(isinstance(parts, list) and parts and parts[0]["type"] == "text",
             "missing_instrument_reading")
    turn, budget = row["turn"], config["turns"]
    expected = instruments(row["before"])
    expected["episode"] = {"turn": turn, "turn_budget": budget,
                           "decisions_remaining_including_this": budget - turn + 1}
    if previous is not None:
        prior = feedback(previous)
        if "input_contract" not in config:
            # The initial text pilot predated these two docking diagnostics.
            prior["result"].pop("order_error", None)
            prior["result"].pop("in_light_area", None)
        expected["previous_action"] = prior
    _require(_same(_object(parts[0]["text"]), expected), "request_instrument_mismatch")
    expected_images = []
    if config["interface"] == "vision":
        url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
        expected_images.append({"type": "image_url", "image_url": {"url": url}})
    _require(parts[1:] == expected_images, "request_image_mismatch")


def _transaction(episode, row, config, image, request_ids, previous):
    prefix = f"{row['turn']:03d}-"
    request = _read(episode / (prefix + "request.json"))
    response = _read(episode / (prefix + "response.json"))
    dispatch = _read(episode / (prefix + "dispatch.json"))
    request_id = request["request_id"]
    _require(isinstance(request_id, str) and request_id and request_id not in request_ids and
             request_id == row["request_id"] and _same(request["config"], config),
             "request_mismatch")
    request_ids.add(request_id)
    _check_input(request["messages"], row, config, image, previous)
    _require(type(response["unfinished"]) is bool and isinstance(response["text"], str),
             "invalid_response")
    decision = None if response["unfinished"] else extract_json(response["text"])
    _require(_same(decision, row["decision"]), "decision_mismatch")
    witness = {key: value for key, value in row.items()
               if key not in {"after", "after_frame", "purchase_audit", "build_access_gate"}}
    _require(_same(dispatch, witness), "dispatch_mismatch")
    if decision is None:
        status = "unfinished" if response["unfinished"] else "unparseable"
        _require(row.get("decision_status") == status and "result" not in row,
                 "invalid_empty_decision")
    elif "decision_status" in row:
        _require(row["decision_status"] == "illegal_action" and "result" not in row,
                 "invalid_dispatch_status")
    else:
        _require(isinstance(row.get("result"), dict) and decision.get("action") in
                 ("build", "fly", "idle", "hire_crew", "dock_tractor"), "invalid_dispatch")


def _audit(root, result, pixels):
    episode = root / "episode"
    frames = episode / "frames"
    for directory in (root, episode, frames):
        _require(not directory.is_symlink() and directory.is_dir(), "missing_or_unsafe_directory")
    summary = _read(episode / "summary.json")
    config = _read(episode / "config.json")
    launch = _read(root / "launch-result.json")
    status = summary["status"]
    _require(status in ("budget_completed", "craft_destroyed", "invalid_or_interrupted"),
             "unknown_episode_status")
    result["episode_status"] = status
    _require(launch["status"] == status and launch["source_unchanged"] is True and
             _same(launch["episode"], summary), "launch_record_mismatch")

    budget = config["turns"]
    _require(type(budget) is int and 1 <= budget <= 100, "invalid_turn_budget")
    driver = config.get("driver_kind", "model")
    _require(driver in ("scripted_control", "model") and
             summary.get("driver_kind", "model") == driver and
             config["interface"] in ("instruments", "vision"), "invalid_driver_or_interface")
    _require("input_contract" not in config or
             config["input_contract"] == "first_ship_input_v2_native_order_feedback",
             "unknown_input_contract")
    result.update(driver_kind=driver, interface=config["interface"], budget=budget)
    interrupted = status == "invalid_or_interrupted"
    names = summary["rows"]
    _require(isinstance(names, list) and len(names) <= budget, "invalid_summary_rows")
    count = len(names)
    result["turns"] = count
    _require((interrupted or count > 0) and
             (status != "budget_completed" or count == budget), "incomplete_turn_budget")
    calls = summary.get("decision_calls", summary["model_calls"])
    _require(type(calls) is int and count <= calls <= min(budget, count + int(interrupted)) and
             type(summary["model_calls"]) is int and
             summary["model_calls"] == (0 if driver == "scripted_control" else calls),
             "decision_count_mismatch")

    expected = [f"{i:03d}-outcome.json" for i in range(1, count + 1)]
    _require(names == expected, "noncontiguous_summary_rows")
    for suffix in ("outcome", "dispatch", "request", "response"):
        recorded = {p.name for p in episode.glob(f"*-{suffix}.json")}
        required = {f"{i:03d}-{suffix}.json" for i in range(1, count + 1)}
        allowed = required.copy()
        if interrupted and count < budget and suffix != "outcome":
            allowed.add(f"{count + 1:03d}-{suffix}.json")
        _require(required <= recorded <= allowed, "unexpected_or_missing_turn_files")

    craft = _start(root, episode)
    rows, used_frames, request_ids = [], set(), set()
    for turn, name in enumerate(expected, 1):
        row = _read(episode / name)
        _require(type(row["turn"]) is int and row["turn"] == turn, "turn_mismatch")
        image = _frame(frames, row, "before", craft, used_frames, pixels)
        _frame(frames, row, "after", craft, used_frames, pixels)
        result["frames_checked"] += 2
        if pixels:
            result["pixel_nonces_checked"] += 2
        _transaction(episode, row, config, image, request_ids, rows[-1] if rows else None)
        result["purchases"] += _purchase(row, craft, config["player_index"])
        rows.append(row)

    mission = score(rows, expected_craft_id=craft, episode_status=status)
    _require(_same(mission, summary["mission_grade"]) and
             _same(mission, _read(episode / "mission-score.json")), "mission_score_mismatch")
    if interrupted and str(summary.get("error", "")).startswith(("TimeoutError:", "InterruptedError:")):
        result.update(status="interrupted", errors=["episode_interrupted"])
        return
    _require(mission["valid"] is True, "invalid_mission_evidence")
    result.update(valid=True, passed=mission["passed"], checks=mission["checks"],
                  status="passed" if mission["passed"] else "failed",
                  credited_flight_m=mission["credited_flight_m"])


def audit(run: Path, *, pixels: bool = False) -> dict:
    """Return a compact, JSON-safe local mission audit for a Bridge run root.

    A valid mission can fail. Interrupted or inconsistent records are unscored.
    Neither the model endpoint nor the author of the supplied data is attested.
    """
    result = dict(valid=False, passed=False, status="invalid", errors=[], turns=0,
                  credited_flight_m=0.0, checks={}, driver_kind=None, interface=None,
                  purchases=0, episode_status=None, budget=None,
                  frames_checked=0, pixel_nonces_checked=0, research_admitted=False)
    try:
        _audit(Path(run), result, pixels)
    except EvidenceError as error:
        result["errors"].append(str(error))
    except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError,
            OverflowError, RecursionError):
        result["errors"].append("missing_or_malformed_evidence")
    return result
