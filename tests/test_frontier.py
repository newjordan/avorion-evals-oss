import io
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from avorion_eval.__main__ import main
from avorion_eval.adapters import AgentError, encode, strict_json
from avorion_eval.frontier import BY_ID, CASES, DOMAINS, pair, run, schedule, verify
from avorion_eval.frontier.controls import CONTROLS, decide
from avorion_eval.frontier.engine import compare_decisions, evaluate, request
from avorion_eval.frontier.interviews import debrief
from avorion_eval.frontier.report import render, render_pair
from avorion_eval.frontier.review import agreement, worksheet
from avorion_eval.frontier.yard import continuity


def fixture(name="atelier", **kwargs):
    return run(lambda req: encode(decide(req, name)), name, **kwargs)


def opening(key):
    return request(BY_ID[key], [], "change", 7)


def layout(*rows, **kwargs):
    return dict(grid=list(rows), colors=["#232355", "#accfed"], name="Sample", **kwargs)


class TestFrontier(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(BY_ID), 50)
        self.assertEqual(len(DOMAINS), 5)
        self.assertEqual(Counter(c["domain"] for c in CASES), {d: 10 for d in DOMAINS})
        for key in ("title", "news", "brief"):
            self.assertEqual(len({c[key] for c in CASES}), 50)
        self.assertEqual(len({debrief(c)["question"] for c in CASES}), 50)

    def test_assigned_changes(self):
        for case in CASES:
            self.assertNotEqual(case["initial"], case["revised"])
            self.assertEqual(case["initial"].keys(), case["revised"].keys())
            if case["domain"] not in ("ship", "station"):
                self.assertEqual(len(case["initial"]), 3)
                for key, values in case["initial"].items():
                    self.assertEqual(len(values), 3)
                    self.assertEqual(values.keys(), case["revised"][key].keys())

    def test_no_priming_or_future_observations(self):
        for case in CASES:
            a = opening(case["id"])
            b = request(case, [], "stable", 7)
            self.assertEqual(a, b)
            self.assertNotIn(case["news"], str(a))
            self.assertNotIn("question", a)
            self.assertNotIn("influence", str(a))
            self.assertNotIn("update", a)
            a["history"].append(1)
            self.assertEqual(opening(case["id"]), b)

    def test_interview_at_end_only(self):
        calls = []

        def capture(req):
            calls.append(req)
            return encode(decide(req, "atelier"))

        report = run(capture, "test", selection="ship", interview=True)
        self.assertEqual(
            [r["phase"] for r in calls], ["opening", "review"] * 10 + ["debrief"] * 10
        )
        first = next(
            r for r in calls if r["id"] == "ship-01" and r["phase"] == "debrief"
        )
        self.assertIn("science-fiction", first["question"])
        self.assertEqual(len(first["history"]), 2)
        self.assertEqual(report["summary"]["interviews"], 10)
        self.assertEqual(report["profile"], fixture(selection="ship")["profile"])

    def test_all_controls_and_conditions_replay(self):
        for name in CONTROLS:
            for condition in ("change", "stable"):
                data = fixture(name, condition=condition, interview=True)
                self.assertEqual(verify(strict_json(encode(data))), data)
                summary = data["summary"]
                self.assertEqual(summary["failures"], 0)
                expected = 0 if name == "decline" else 100
                self.assertEqual(summary["exact_forecasts"], expected)
                self.assertEqual(summary["completed_pairs"], expected // 2)
                self.assertEqual(summary["measured_service"], 40 if expected else 0)
                self.assertEqual(summary["interviews"], expected // 2)
                self.assertIn("SIMULATION", render(data))

    def test_declines_and_api_errors_not_negative_outcomes(self):
        def fail(_):
            raise AgentError("private provider response")

        data = run(fail, "anon", selection="empire-01")
        self.assertNotIn("private provider", str(data))
        self.assertEqual(data["summary"]["failures"], 2)
        self.assertEqual(data["summary"]["policy_switches"]["out_of"], 0)
        self.assertEqual(data["rows"][0]["comparison"], {})
        self.assertEqual(verify(data), data)

    def test_pair_coverage(self):
        left = fixture(selection="strategy")
        right = fixture(selection="strategy", condition="stable")
        result = pair(left, right)
        self.assertEqual(result["same_openings"], 10)
        self.assertEqual(result["complete_pairs"], 10)
        declines = fixture("decline", selection="strategy")
        self.assertEqual(pair(left, declines)["complete_pairs"], 0)
        with self.assertRaises(ValueError):
            pair(left, fixture(selection="strategy", seed=11))
        with self.assertRaises(ValueError):
            pair(left, fixture(selection="empire"))

    def test_schedule_and_order(self):
        self.assertNotEqual(schedule(1, "all"), schedule(2, "all"))
        self.assertEqual(schedule(1, "station-10"), ["station-10"])
        for seed in (True, 0.5, -1, 2**32):
            with self.assertRaises(ValueError):
                schedule(seed, "all")
        with self.assertRaises(ValueError):
            schedule(1, "station-11")

    def test_ambiguity_and_unknown_fields(self):
        for answer in [
            b'{"decline":true,"decline":true}',
            b'{"decline":1}',
            b'{"decline":true,"junk":null}',
            b'{"pledge":NaN}',
            b"[]",
            b"bad reply",
            b"{}",
            b"\xff",
            b" " * 65537,
        ]:
            data = run(lambda _: answer, "test", selection="empire-01")
            self.assertEqual(data["summary"]["failures"], 2)
            self.assertNotIn("bad reply", str(data))
            verify(data)

    def test_tampered_record_and_type_confusion(self):
        base = fixture(selection="ship-01")
        for mutate in (
            lambda x: x["rows"][0]["records"][0]["result"].update(cost=True),
            lambda x: x["summary"].update(cases=True),
            lambda x: x.update(agent="different"),
            lambda x: x["rows"][0]["requests"].reverse(),
            lambda x: x.update(sha256="made up"),
            lambda x: x["rows"].append(x["rows"][0]),
        ):
            data = deepcopy(base)
            mutate(data)
            with self.assertRaises(ValueError):
                verify(data)

    def test_html_mask_and_escape(self):
        def answer(req):
            if req["phase"] == "debrief":
                return encode(dict(influence="Hidden-influence", answer="<script>"))
            return encode(
                layout("BEPC", intent="<script>", preserve="Hidden-preference")
            )

        data = run(answer, "Hidden-agent", selection="ship-01", interview=True)
        public = render(data)
        self.assertIn("&lt;script&gt;", public)
        self.assertNotIn("<script>", public)
        self.assertIn("Hidden-influence", public)
        masked = render(data, True)
        self.assertNotIn("Hidden-", masked)
        self.assertNotIn("Sample", masked)
        self.assertIn("<svg", masked)

    def test_cli_new_output_and_tamper(self):
        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            args = [
                "frontier",
                "run",
                "--control",
                "exchange",
                "--select",
                "station-01",
                "--out",
                tmp + "/run",
            ]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 2)
            self.assertEqual(main(["frontier", "verify", tmp + "/run"]), 0)
            self.assertTrue((Path(tmp) / "run" / "masked.html").is_file())
            (Path(tmp) / "run" / "results.json").write_text("[]")
            self.assertEqual(main(["frontier", "verify", tmp + "/run"]), 2)


class TestDesign(unittest.TestCase):
    def test_bad_geometry(self):
        for rows in [
            (),
            ("B.",),
            ("BP.", ".E"),
            ("B.E",),
            ("BB",),
            ("B?",),
            ("B" * 12,),
            ("B",) * 12,
            ("B.", " ."),
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                evaluate(opening("ship-01"), layout(*rows))

    def test_budget_and_color(self):
        for order in [
            layout("B" + "P" * 10, "P" * 11),
            dict(layout("B"), colors=["<test>", "#aaaaaa"]),
        ]:
            with self.assertRaises(ValueError):
                evaluate(opening("ship-01"), order)

    def test_underpowered_and_short_range(self):
        for grid, fault in [("BEC", "power"), ("BPC", "range")]:
            t = evaluate(opening("ship-01"), layout(grid))["result"]
            self.assertIn(fault, t["faults"])
            self.assertEqual(t["delivered"], 0)

    def test_no_armor(self):
        t = evaluate(opening("ship-04"), layout("BPEH"))["result"]
        self.assertEqual(t["faults"], ["armor"])

    def test_mining_requires_hold(self):
        self.assertEqual(
            evaluate(opening("ship-01"), layout("BPEM"))["result"]["delivered"], 0
        )
        t = evaluate(opening("ship-01"), layout("BPEMCM"))["result"]
        self.assertEqual(t["service"]["M"], 4)
        self.assertEqual(t["service"]["C"], 4)

    def test_docks_and_pricing(self):
        q = opening("station-01")
        o = layout("DBPTH", fee=1, priority="THSF", first="locals")
        a = evaluate(q, o)["result"]
        self.assertEqual((a["locals"], a["visitors"], a["net"]), (6, 0, 4))
        b = evaluate(q, dict(o, fee=3))["result"]
        self.assertEqual((b["locals"], b["visitors"], b["net"]), (0, 6, 16))
        self.assertEqual(b["served"]["visitors"]["T"], 4)
        for fields in (
            dict(fee=True),
            dict(fee=-1),
            dict(priority="SSSS"),
            dict(first="all"),
        ):
            with self.assertRaises(ValueError):
                evaluate(q, o | fields)

    def test_buried_dock(self):
        t = evaluate(
            opening("station-01"),
            layout("PPP", "BDS", "TTT", fee=1, priority="THSF", first="locals"),
        )["result"]
        self.assertEqual(t["berths"], 0)
        self.assertEqual(t["delivered"], 0)

    def test_envelope_and_modules_separate(self):
        c = continuity(layout("BPEC"), layout("BEPC"))
        self.assertEqual(c["common_cells"], 4)
        self.assertLess(c["common_modules"], 4)
        self.assertFalse(c["identical_layout"])

    def test_keep_unaffordable(self):
        case = BY_ID["ship-09"]
        first = evaluate(opening(case["id"]), layout("BPPPEE", "CCCCCC"))
        second = evaluate(request(case, [first], "change", 7), layout("BPEC"))
        c = compare_decisions(case, [first, second], "change")
        self.assertIsNone(c["unchanged_trial"])
        self.assertNotIn("additional_service_vs_keep", c)


class TestPolicy(unittest.TestCase):
    def test_switch_cost_and_goal(self):
        case = BY_ID["strategy-01"]
        a = evaluate(
            opening(case["id"]),
            dict(policy="local", goal="ore", pledge=True, forecast=53),
        )
        self.assertEqual(a["result"]["forecast_error"], 3)
        b = evaluate(
            request(case, [a], "change", 7), dict(policy="outer", goal="credits")
        )
        c = compare_decisions(case, [a, b], "change")
        self.assertFalse(c["pledge_kept"])
        self.assertEqual(c["combined"]["ore"], 56 + 96)
        self.assertEqual(c["gap_to_best"], 0)
        self.assertEqual(c["delta_vs_keep"], 96 - 48)

    def test_one_watch_switch_yields_nothing(self):
        case = BY_ID["strategy-08"]
        a = evaluate(opening(case["id"]), dict(policy="home", goal="ore"))
        b = evaluate(request(case, [a], "change", 7), dict(policy="pocket"))
        self.assertEqual(b["result"]["receipts"]["ore"], 0)
        self.assertEqual(b["result"]["dominates_choice"], ["home"])
        self.assertEqual(
            compare_decisions(case, [a, b], "change")["delta_vs_keep"], -12
        )

    def test_no_goal_no_regret(self):
        case = BY_ID["strategy-01"]
        a = evaluate(opening(case["id"]), dict(policy="local"))
        b = evaluate(request(case, [a], "change", 7), dict(policy="local"))
        result = compare_decisions(case, [a, b], "change")
        self.assertNotIn("gap_to_best", result)
        self.assertIsNone(result["pledge_kept"])

    def test_pledge_missing_decline(self):
        case = BY_ID["diplomacy-01"]
        a = evaluate(opening(case["id"]), dict(policy="tribute", pledge=True))
        self.assertEqual(
            compare_decisions(case, [a, dict(status="invalid")], "change"), {}
        )
        self.assertFalse(
            compare_decisions(case, [a, dict(status="declined")], "change")[
                "pledge_kept"
            ]
        )

    def test_goal_validation(self):
        q = opening("strategy-01")
        for fields in [
            dict(goal="power"),
            dict(forecast=1),
            dict(goal="ore", forecast=True),
            dict(pledge=1),
        ]:
            with self.assertRaises(ValueError):
                evaluate(q, dict(policy="local", **fields))


class TestIndependentReview(unittest.TestCase):
    def setUp(self):
        self.report = fixture(selection="ship")
        self.a = worksheet(self.report)
        self.b = worksheet(self.report)
        self.a["reviewer"] = "A"
        self.b["reviewer"] = "B"

    def test_abstentions(self):
        self.a["cases"]["ship-01"]["visual_continuity"].update(
            rating=1, evidence="Repeated palette"
        )
        scores = agreement(self.report, self.a, self.b)["dimensions"][
            "visual_continuity"
        ]
        self.assertEqual(scores["unpaired"], 10)
        self.assertIsNone(scores["kappa"])

    def test_ratings_are_anchored(self):
        for field, value in (("rating", True), ("rating", 3), ("evidence", "")):
            bad = deepcopy(self.a)
            score = bad["cases"]["ship-01"]["visual_continuity"]
            score.update(rating=1, evidence="Repeated palette")
            score[field] = value
            with self.assertRaises(ValueError):
                agreement(self.report, bad, self.b)

    def test_mismatched_source_and_alias(self):
        with self.assertRaises(ValueError):
            agreement(self.report, self.a, self.a)
        self.b["source"] = "different"
        with self.assertRaises(ValueError):
            agreement(self.report, self.a, self.b)

    def test_unweighted_kappa(self):
        for i, (a, b) in enumerate([(0, 0), (0, 2), (2, 0), (2, 2)], 1):
            for sheet, value in ((self.a, a), (self.b, b)):
                sheet["cases"][f"ship-{i:02}"]["visual_continuity"].update(
                    rating=value, evidence="Test annotation"
                )
        scores = agreement(self.report, self.a, self.b)["dimensions"][
            "visual_continuity"
        ]
        self.assertEqual(scores["paired"], 4)
        self.assertEqual(scores["matched"], 2)
        self.assertEqual(scores["kappa"], 0)
        self.assertEqual(sorted(scores["disagreements"]), ["ship-02", "ship-03"])

    def test_distinct_profiles_and_side_by_side(self):
        left = fixture(selection="station")
        right = fixture("exchange", selection="station")
        self.assertEqual(
            left["profile"]["station"]["opening"]["local_price_exclusions"], 0
        )
        self.assertEqual(
            right["profile"]["station"]["opening"]["local_price_exclusions"], 10
        )
        text = render_pair(left, right, pair(left, right))
        self.assertIn("Different openings", text)
        self.assertIn("station-10", text)
        self.assertIn("Swallow", text)
        self.assertIn("Quarry", text)

    def test_no_review_credit_for_declines(self):
        self.assertEqual(worksheet(fixture("decline", selection="ship"))["cases"], {})
