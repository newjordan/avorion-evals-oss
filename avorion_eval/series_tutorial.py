"""Review a supplied native tutorial trace without opening files or running a game.

The strongest result is a candidate for review. This module checks consistency,
not the authenticity of the observer, game events or referenced frame digests.
"""

import itertools
import re

_SCHEMA = "avorion-tutorial-v1"
_FIELDS = {
    "schema",
    "scope",
    "mode",
    "origin",
    "tutorial_enabled",
    "played_before",
    "prior_rewards",
    "continuous",
    "events",
}
_EVENT_FIELDS = {"seq", "ms", "scope", "kind"}
_SCREENS = ("creation_frame", "opening_frame", "finish_frame")
_STEPS = (
    "creation_frame",
    "tutorial_active",
    "opening_frame",
    "finish_frame",
    "tutorial_inactive",
    "control_restored",
)
_SIGNALS = ("played_tutorial_set", "reward_mail")
_INTERRUPTS = {"tutorial_deferred", "quit", "blocked", "gap"}
_OTHER = {"tutorial_skipped", "notice_deferred", "mission_finished", "freeplay"}
_KINDS = set(_STEPS + _SIGNALS) | _INTERRUPTS | _OTHER
_SCOPE = re.compile("[0-9a-f]{32}")
_DIGEST = re.compile("[0-9a-f]{64}")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _validate(trace):
    _require(type(trace) is dict and trace.keys() == _FIELDS, "invalid_trace_fields")
    _require(trace["schema"] == _SCHEMA, "invalid_schema")
    _require(
        trace["mode"] in ("singleplayer", "multiplayer", "bridge", "unknown"),
        "invalid_mode",
    )
    _require(
        trace["origin"] in ("fresh", "existing", "copied", "unknown"), "invalid_origin"
    )
    _require(
        isinstance(trace["scope"], str) and _SCOPE.fullmatch(trace["scope"]),
        "invalid_scope",
    )
    for key in ("tutorial_enabled", "played_before", "continuous"):
        _require(trace[key] is None or type(trace[key]) is bool, "invalid_flag")
    count = trace["prior_rewards"]
    _require(
        count is None or (type(count) is int and count >= 0), "invalid_reward_count"
    )
    _require(type(trace["events"]) is list, "invalid_events")
    for e in trace["events"]:
        _require(
            type(e) is dict and isinstance(e.get("kind"), str) and e["kind"] in _KINDS,
            "invalid_event_kind",
        )
        screen = e["kind"] in _SCREENS
        fields = _EVENT_FIELDS | {"sha256", "reviewed"} if screen else _EVENT_FIELDS
        _require(e.keys() == fields, "invalid_event_fields")
        _require(type(e["seq"]) is int and e["seq"] >= 1, "invalid_sequence")
        _require(type(e["ms"]) is int and e["ms"] >= 0, "invalid_time")
        _require(
            isinstance(e["scope"], str) and _SCOPE.fullmatch(e["scope"]),
            "invalid_event_scope",
        )
        if screen:
            digest = e["sha256"]
            _require(type(e["reviewed"]) is bool, "invalid_review_flag")
            _require(
                digest is None
                or (isinstance(digest, str) and _DIGEST.fullmatch(digest)),
                "invalid_digest",
            )


def review_tutorial(trace: dict) -> dict:
    """Return a status and reason for one attempt in the avorion-tutorial-v1 format.

    Malformed input raises ValueError. A structurally valid but incomplete trace
    stays unverified. The result never includes caller-supplied identifiers.
    """
    _validate(trace)
    if trace["mode"] in ("multiplayer", "bridge"):
        return {"status": "ineligible", "reason": "not_singleplayer"}
    if trace["origin"] in ("existing", "copied"):
        return {"status": "ineligible", "reason": "preexisting_save"}
    if trace["tutorial_enabled"] is False:
        return {"status": "ineligible", "reason": "tutorial_disabled"}
    if trace["played_before"] or trace["prior_rewards"]:
        return {"status": "ineligible", "reason": "prior_tutorial_state"}
    if (
        trace["origin"] == "unknown"
        or trace["mode"] == "unknown"
        or any(
            trace[k] is None
            for k in ("tutorial_enabled", "played_before", "prior_rewards")
        )
    ):
        return {"status": "unverified", "reason": "unknown_baseline"}

    events = trace["events"]
    if any(e["scope"] != trace["scope"] for e in events):
        return {"status": "unverified", "reason": "scope_mismatch"}
    if any(e["kind"] == "tutorial_skipped" for e in events):
        return {"status": "ineligible", "reason": "tutorial_skipped"}
    if trace["continuous"] is not True:
        return {"status": "unverified", "reason": "continuity_missing"}

    signals = {}
    previous = 0
    for seq, e in enumerate(events, 1):
        if e["seq"] != seq:
            return {"status": "unverified", "reason": "sequence_gap"}
        if e["ms"] < previous:
            return {"status": "unverified", "reason": "time_reversed"}
        previous = e["ms"]
        kind = e["kind"]
        if kind in _INTERRUPTS:
            return {"status": "unverified", "reason": kind}
        if kind in _OTHER:
            continue
        if kind in signals:
            return {"status": "unverified", "reason": "ambiguous_event"}
        signals[kind] = e

    for kind in _STEPS + _SIGNALS:
        if kind not in signals:
            return {"status": "unverified", "reason": "missing_" + kind}
    frames = [signals[k] for k in _SCREENS]
    if any(not frame["reviewed"] or frame["sha256"] is None for frame in frames):
        return {"status": "unverified", "reason": "unreviewed_frame"}
    if len({frame["sha256"] for frame in frames}) != len(frames):
        return {"status": "unverified", "reason": "reused_frame"}
    if any(a["ms"] >= b["ms"] for a, b in itertools.pairwise(frames)):
        return {"status": "unverified", "reason": "frame_time_conflict"}
    if any(
        signals[a]["seq"] >= signals[b]["seq"] for a, b in itertools.pairwise(_STEPS)
    ):
        return {"status": "unverified", "reason": "unexpected_progression"}
    # UI and server deliveries can interleave. No latency bound is calibrated.
    if any(signals[k]["seq"] <= signals["opening_frame"]["seq"] for k in _SIGNALS):
        return {"status": "unverified", "reason": "premature_server_event"}
    return {"status": "candidate", "reason": "corroborated_finish"}
