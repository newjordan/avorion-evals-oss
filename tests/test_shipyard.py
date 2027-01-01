"""Synthetic Bridge recordings and standalone geometry. No engine or network required."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from avorion_eval.shipyard import analyze, design_profile, main, render


def plan():
    return {
        "blocks": [
            {
                "type": "Hull",
                "pos": [0, 0, 0],
                "size": [4, 2, 4],
                "material": "Titanium",
                "color": "ff2277cc",
            },
            {
                "type": "Engine",
                "pos": [0, 0, -3],
                "size": [2, 2, 2],
                "material": "Titanium",
                "color": "002277CC",
            },
            {"type": "CargoBay", "pos": [0, 0, 3], "size": [4, 2, 2], "color": "112233"},
            {"type": "Thruster", "pos": [2.5, 0, 0], "size": [1, 1, 1]},
            {"type": "Generator", "pos": [0, 1.5, 0], "size": [2, 1, 2]},
        ]
    }


class Geometry(unittest.TestCase):
    def test_volume_and_layout(self):
        original = plan()
        p = design_profile(original)
        self.assertEqual(original, plan())
        self.assertEqual(p["block_count"], 5)
        self.assertEqual(p["dimensions"], [5, 3, 8])
        self.assertEqual(p["layout"][0]["pos"], [2, 1, 4])
        self.assertEqual(p["total_volume"], 61)
        self.assertEqual(p["volume_by_type"]["CargoBay"], 16)
        self.assertEqual(
            p["volume_by_role"], {"Propulsion": 9, "Structure": 32, "Power": 4, "Cargo": 16}
        )
        self.assertEqual(p["volume_by_material"], {"Titanium": 40, "Iron": 21})
        self.assertEqual(p["color_count"], 2)
        self.assertEqual((p["components"], p["overlap_pairs"]), (1, 0))

    def test_contacts_and_overlap(self):
        # The first two boxes meet at a corner. The third sits inside the first.
        blocks = [{"pos": [n, n, n], "size": [s, s, s]} for n, s in [(0, 2), (2, 2), (0, 1), (5, 1)]]
        p = design_profile({"blocks": blocks})
        self.assertEqual((p["components"], p["overlap_pairs"]), (2, 1))
        self.assertEqual(p["total_volume"], 18)

    def test_career_palette(self):
        blocks = [
            {"type": kind, "pos": [i, 0, 0], "size": [1, 1, 1]}
            for i, kind in enumerate(("Gyro", "Shield", "IntegrityFieldGenerator"))
        ]
        p = design_profile({"blocks": blocks})
        self.assertEqual(p["volume_by_role"], {"Propulsion": 1, "Protection": 2})
        self.assertEqual(p["volume_by_type"]["IntegrityFieldGenerator"], 1)

    def test_layout_comparison(self):
        other = plan()
        other["blocks"].reverse()
        for b in other["blocks"]:
            b.update(pos=[n + 0.4 for n in b["pos"]], color="aaeebb", material="Iron")
        fp = design_profile(plan())["fingerprint"]
        self.assertEqual(fp, design_profile(other)["fingerprint"])
        changed = deepcopy(other)
        changed["blocks"][1]["pos"][0] -= 5
        self.assertNotEqual(fp, design_profile(changed)["fingerprint"])
        other["blocks"][1]["type"] = "Hull"
        self.assertNotEqual(fp, design_profile(other)["fingerprint"])

    def test_reject_invalid_geometry_without_guessing(self):
        for d in ({}, {"blocks": []}, {"blocks": [1]}, {"blocks": [{}]}):
            with self.assertRaises(ValueError):
                design_profile(d)
        for bad in (
            [1, 0, 1],
            [1, -2, 3],
            [1, 2],
            [1, 2, 3, 4],
            [1, True, 1],
            ["1", 2, 3],
            [float("nan"), 2, 3],
            [1e300, 1e300, 1e300],
        ):
            d = plan()
            d["blocks"][1]["size"] = bad
            with self.subTest(size=bad), self.assertRaises(ValueError):
                design_profile(d)


class Recording(unittest.TestCase):
    def test_local_brief_checks_do_not_replace_recorded_outcome(self):
        d = plan()
        d["blocks"].pop()  # Remove generator. The cargo bay is forbidden on interceptors.
        row = {"tier": "shipyard", "spec": "interceptor", "design": d, "ok": True}
        report = analyze([row])
        item = report["attempts"][0]
        self.assertEqual(item["block_checks"], {"missing": ["Generator"], "forbidden": ["CargoBay"]})
        self.assertTrue(item["recorded_bridge"]["ok"])
        self.assertIn("Missing required types", render(report))
        self.assertIsNone(analyze([d])["attempts"][0]["block_checks"])

    def test_career_only_uses_submitted_build_objects(self):
        rows = [
            {"action": "mine", "design": plan()},
            {"action": "build", "design": "larger_hold"},
            {"action": "build", "order_ok": True, "design": None},
        ]
        empty = analyze(rows)
        self.assertEqual(empty["summary"]["attempts"], 0)
        self.assertIn("No build orders with a submitted design", render(empty))
        rows.append(
            {
                "action": "build",
                "design": plan(),
                "order_ok": True,
                "ok": True,
                "command_status": "accepted",
                "outcome": {"built": True},
                "turn": 4,
                "stats": {"thrust": 5000},
            }
        )
        report = analyze(rows)
        self.assertEqual(report["summary"]["attempts"], 1)
        self.assertEqual(report["summary"]["graded"], 0)
        self.assertIsNone(report["summary"]["accepted"])
        self.assertIsNone(report["summary"]["over_budget"])
        self.assertEqual(report["summary"]["with_engine_stats"], 0)
        self.assertEqual(report["attempts"][0]["profile"]["total_volume"], 61)
        self.assertNotIn("accepted", render(report).lower())

    def test_engine_and_bridge_evidence(self):
        record = {
            "tier": "shipyard",
            "spec": "miner_mk1",
            "design": plan(),
            "stats": {"mass": 5, "volume": 12, "thrust": 200, "acceleration": 40},
            "cost": 250_000,
            "function": 0.83,
            "form": 0.31,
            "total": 0.674,
            "requirement_scores": {"thrust": 1.0, "cargoHold": 0.5},
            "ok": True,
        }
        item = analyze([record])["attempts"][0]
        self.assertEqual(item["profile"]["total_volume"], 61)
        self.assertEqual(item["recorded_engine"]["stats"], {"mass": 5, "volume": 12, "thrust": 200})
        self.assertEqual(item["recorded_bridge"]["acceleration"], 40)
        self.assertEqual(item["recorded_bridge"]["requirement_scores"]["cargoHold"], 0.5)
        self.assertEqual(item["budget"], {"source": "brief", "limit": 250_000, "remaining": 0})
        record.update(max_cost=230_000, ok=False)
        result = analyze([record])
        self.assertEqual(result["summary"]["over_budget"], 1)
        self.assertEqual(result["attempts"][0]["budget"]["source"], "recorded")
        self.assertEqual(result["attempts"][0]["budget"]["remaining"], -20_000)

    def test_standalone_plan_cannot_self_grade(self):
        d = dict(plan(), stats={"volume": 100}, ok=True, cost=22)
        report = analyze([d])
        item = report["attempts"][0]
        self.assertIsNone(item["recorded_bridge"]["ok"])
        self.assertEqual(item["recorded_engine"], {"stats": {}, "cost": None})
        self.assertIsNone(item["budget"]["remaining"])
        html = render(report)
        self.assertEqual(html.count("<svg "), 2)
        self.assertIn("No engine or Bridge evaluation recorded", html)

    def test_mixed_tiers_and_failures(self):
        base = {"tier": "shipyard", "task": "interceptor", "ok": False, "stats": {}, "cost": 0}
        report = analyze(
            [
                {"tier": "comms"},
                base,
                dict(base, design={"blocks": []}),
                dict(base, design={"blocks": [{}]}),
                dict(base, design=plan()),
                dict(base, design=plan(), ok=True, stats={"mass": 42}, cost=10),
            ]
        )
        summary = report["summary"]
        self.assertEqual(summary["attempts"], 5)
        self.assertEqual(summary["available"], 2)
        self.assertEqual(summary["with_engine_stats"], 1)
        self.assertEqual(summary["accepted"], 1)
        self.assertEqual(summary["rejected"], 4)
        self.assertEqual(summary["by_brief"]["interceptor"]["distinct_layouts"], 1)
        self.assertEqual(
            [a["design_status"] for a in report["attempts"]],
            ["missing", "empty", "invalid", "available", "available"],
        )
        self.assertIsNone(report["attempts"][0]["recorded_engine"]["cost"])
        self.assertIsNone(report["attempts"][0]["budget"]["remaining"])

    def test_drop_free_text_and_identifiers(self):
        private = "/omitted/private-data/<script>"
        design = dict(plan(), name=private)
        design["blocks"][0].update(type=private, material=private, color=private)
        r = analyze(
            [
                {
                    "tier": "shipyard",
                    "task": private,
                    "design": design,
                    "render": private,
                    "model": private,
                    "reason": private,
                    "captain_thought": private,
                    "id": private,
                    "stats": {private: 3, "mass": private},
                    "requirement_scores": {private: 42},
                }
            ]
        )
        self.assertIn("Other", r["attempts"][0]["profile"]["volume_by_type"])
        for out in json.dumps(r), render(r):
            for marker in ("private-data", "<script>", "captain_thought", "fingerprint"):
                self.assertNotIn(marker, out)


class Command(unittest.TestCase):
    def test_cli_both_formats_and_no_overwrite(self):
        row = {"tier": "shipyard", "design": plan(), "task": "interceptor"}
        for name, data in [
            ("plan.json", json.dumps(plan(), indent=2)),
            ("career-example.jsonl", json.dumps({"action": "build", "design": plan()})),
            ("results.jsonl", '{"tier":"comms"}\n\n' + json.dumps(row)),
        ]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                source, out = Path(folder) / name, Path(folder) / "out"
                source.write_text(data, encoding="utf-8")
                argv = ["--input", str(source), "--out", str(out)]
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(main(argv), 0)
                    self.assertEqual(main(argv), 2)
                saved = json.loads((out / "shipyard.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["summary"]["available"], 1)
                self.assertEqual((out / "report.html").read_text(encoding="utf-8"), render(saved))

    def test_no_report_for_ambiguous_or_unrelated_input(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(io.StringIO()):
            source, out = Path(folder) / "results.jsonl", Path(folder) / "out"
            for raw in (
                '{"tier":"comms"}',
                '{"tier":"shipyard","tier":"comms"}',
                '{"tier":"shipyard"}\n{',
                '{"blocks":[NaN]}',
                "[]",
            ):
                source.write_text(raw, encoding="utf-8")
                self.assertEqual(main(["--input", str(source), "--out", str(out)]), 2)
                self.assertFalse(out.exists())
