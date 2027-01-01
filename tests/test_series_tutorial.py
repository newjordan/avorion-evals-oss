"""Synthetic event metadata only. These tests make no claims about a live client."""

import copy
import unittest

from avorion_eval.series_tutorial import review_tutorial


def trace():
    kinds = [
        "creation_frame",
        "tutorial_active",
        "opening_frame",
        "finish_frame",
        "played_tutorial_set",
        "reward_mail",
        "tutorial_inactive",
        "control_restored",
    ]
    scope = "a" * 32
    events = []
    for i, kind in enumerate(kinds, 1):
        event = {"seq": i, "ms": i * 100, "scope": scope, "kind": kind}
        if kind.endswith("_frame"):
            event.update(sha256=str(i) * 64, reviewed=True)
        events.append(event)
    return {
        "schema": "avorion-tutorial-v1",
        "scope": scope,
        "mode": "singleplayer",
        "origin": "fresh",
        "tutorial_enabled": True,
        "played_before": False,
        "prior_rewards": 0,
        "continuous": True,
        "events": events,
    }


def renumber(events):
    for i, event in enumerate(events, 1):
        event.update(seq=i, ms=100 * i)


class TutorialReviewTests(unittest.TestCase):
    def test_candidate_is_limited_and_read_only(self):
        data = trace()
        saved = copy.deepcopy(data)
        self.assertEqual(
            review_tutorial(data),
            {"status": "candidate", "reason": "corroborated_finish"},
        )
        self.assertEqual(data, saved)

    def test_server_callbacks_can_straddle_ui(self):
        data = trace()
        events = data["events"]
        events.insert(3, events.pop(5))
        events.append(events.pop(5))
        renumber(events)
        self.assertEqual(review_tutorial(data)["status"], "candidate")

    def test_known_ineligible_attempts(self):
        for changes in (
            {"mode": "bridge"},
            {"mode": "multiplayer"},
            {"origin": "existing"},
            {"origin": "copied"},
            {"tutorial_enabled": False},
            {"played_before": True},
            {"prior_rewards": 1},
        ):
            with self.subTest(changes=changes):
                result = review_tutorial(trace() | changes)
                self.assertEqual(result["status"], "ineligible")

    def test_unknown_baseline_or_continuity(self):
        for changes in (
            {"mode": "unknown"},
            {"origin": "unknown"},
            {"tutorial_enabled": None},
            {"played_before": None},
            {"prior_rewards": None},
            {"continuous": False},
            {"continuous": None},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    review_tutorial(trace() | changes)["status"], "unverified"
                )

    def test_skip_defer_and_unrelated_notice_are_distinct(self):
        for kind, status in (
            ("tutorial_skipped", "ineligible"),
            ("tutorial_deferred", "unverified"),
            ("notice_deferred", "candidate"),
            ("blocked", "unverified"),
            ("gap", "unverified"),
            ("quit", "unverified"),
        ):
            with self.subTest(kind=kind):
                data = trace()
                data["events"].insert(3, {"kind": kind, "scope": data["scope"]})
                renumber(data["events"])
                self.assertEqual(review_tutorial(data)["status"], status)

    def test_every_required_event_matters(self):
        for i in range(len(trace()["events"])):
            data = trace()
            missing = data["events"].pop(i)["kind"]
            renumber(data["events"])
            with self.subTest(missing=missing):
                self.assertEqual(
                    review_tutorial(data),
                    {"status": "unverified", "reason": "missing_" + missing},
                )

    def test_unrelated_events_do_not_replace_finish(self):
        for kind in ("mission_finished", "freeplay", "notice_deferred"):
            data = trace()
            data["events"][3] = {"kind": kind, "scope": data["scope"]}
            renumber(data["events"])
            with self.subTest(kind=kind):
                self.assertEqual(
                    review_tutorial(data)["reason"], "missing_finish_frame"
                )

    def test_frame_reuse_review_and_scope(self):
        for changes, reason in (
            ({"sha256": "1" * 64}, "reused_frame"),
            ({"sha256": None}, "unreviewed_frame"),
            ({"reviewed": False}, "unreviewed_frame"),
            ({"scope": "b" * 32}, "scope_mismatch"),
            ({"seq": 8}, "sequence_gap"),
            ({"ms": 0}, "time_reversed"),
            ({"ms": 300}, "frame_time_conflict"),
        ):
            with self.subTest(changes=changes):
                data = trace()
                data["events"][3].update(changes)
                self.assertEqual(review_tutorial(data)["reason"], reason)

    def test_reordered_or_duplicated_receipts(self):
        for i, j, reason in (
            (5, 2, "premature_server_event"),
            (7, 6, "unexpected_progression"),
        ):
            data = trace()
            events = data["events"]
            events.insert(j, events.pop(i))
            renumber(events)
            self.assertEqual(review_tutorial(data)["reason"], reason)
        data = trace()
        data["events"].append(data["events"][5].copy())
        renumber(data["events"])
        self.assertEqual(review_tutorial(data)["reason"], "ambiguous_event")

    def test_bad_shape_types_or_unknown_fields(self):
        for bad in (
            None,
            [],
            {},
            {"schema": "unknown"},
            {"mode": []},
            {"prior_rewards": True},
            {"played_before": 0},
            {"events": [None]},
            {"continuous": "true"},
            {"scope": "not a nonce"},
            {"extra": "invalid"},
        ):
            data = trace() | bad if isinstance(bad, dict) and bad else bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review_tutorial(data)
        for changes in (
            {"kind": []},
            {"kind": "unknown"},
            {"sha256": "bad"},
            {"seq": True},
            {"ms": -1},
            {"reviewed": 1},
            {"extra": "invalid"},
        ):
            data = trace()
            data["events"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review_tutorial(data)
