import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from avorion_eval.__main__ import main
from avorion_eval.adapters import encode
from avorion_eval.campaign import render, score


def ship(n, uid="A"):
    return dict(
        id=uid,
        cargoUnits=n,
        cargoMax=10,
        cargoFree=8,
        hold={"Iron Ore": n},
        credits=100,
    )


def row(n, seat="One", pre=0, post=0, op="mine", receipt=None, **changes):
    value = dict(
        turn=n,
        command_status="accepted",
        action=op,
        accepted_action=op,
        submitted=dict(action=op, intent="private marker"),
        outcome=receipt or {},
        ship_lost=False,
        engine_error=False,
        observation=dict(round=n, captain=seat, ship=ship(pre), sector=[0, 0]),
        after=ship(post),
        client=dict(
            usage=dict(
                input_tokens=90,
                output_tokens=10,
                total_tokens=100,
                cached_input_tokens=40,
                reasoning_output_tokens=7,
            )
        ),
    )
    return value | changes


class TestCampaign(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write([row(1, "Two"), row(2, "Two")], "Two")

    def write(self, rows, name="One"):
        p = self.root / f"career-{name}.jsonl"
        p.write_bytes(b"".join(encode(r) + b"\n" for r in rows))
        return p

    def read(self, *rows):
        self.write(rows)
        return score(self.root)["observed"]["One"]

    def test_shared_window_and_later_turns(self):
        self.write([row(1, post=4), row(2, pre=7, post=8), row(3, pre=8, post=10)])
        self.write([row(1, "Three"), row(2, "Three", ship_lost=True)], "Three")
        data = score(self.root)
        self.assertEqual(data["common_rounds"], 2)
        self.assertEqual(data["shared"]["One"]["ore"], 8)
        self.assertEqual(data["observed"]["One"]["ore"], 10)
        self.assertEqual(data["shared"]["Three"]["last_state"], "lost")
        self.assertNotIn("private marker", str(data) + render(data))

    def test_preloaded_ore_spending_and_replacement(self):
        result = self.read(
            row(1, pre=6, post=9, material_acquired={"iron": 9}),
            row(2, pre=9, post=0),
            row(3, pre=4, post=5, material_acquired={"iron": 14}),
        )
        self.assertEqual(result["ore"], 8)
        self.assertEqual(result["counter_mismatch_rounds"], [])
        self.assertEqual(result["first_gain"], {"iron": 1})

    def test_ore_not_scrap_or_refined(self):
        a = row(1)
        a["after"]["hold"] = {
            "Naonite Ore": 2,
            "Iron": 10,
            "Scrap Iron": 4,
            "Ore": 1000,
        }
        a["after"]["cargoUnits"] = 1016
        result = self.read(a)
        self.assertEqual(result["ore"], 2)
        self.assertEqual(result["ore_by_tier"]["naonite"], 2)

    def test_gains_on_rejection(self):
        result = self.read(
            row(1, post=4, command_status="rejected", accepted_action=None)
        )
        self.assertEqual(result["ore"], 4)
        self.assertEqual(result["accepted_actions"], {})

    def test_counter_mismatch_not_silently_accepted(self):
        result = self.read(row(1, post=4, material_acquired={"iron": 5}))
        self.assertEqual(result["counter_mismatch_rounds"], [1])
        self.assertIsNone(result["ore_per_1000_tokens"])

    def test_unknown_hold_and_engine_error(self):
        result = self.read(row(1, after={}, engine_error=True))
        self.assertIsNone(result["ore"])
        self.assertEqual(result["inventory_gaps"], 1)
        self.assertIsNone(result["ore_per_1000_tokens"])

    def test_transfer_identical_and_boundary_gain(self):
        r = row(1, pre=2, after=ship(2, "B"), op="travel")
        self.assertEqual(self.read(r)["ore"], 0)
        r["after"] = ship(4, "B")
        result = self.read(r)
        self.assertEqual(result["ore"], 2)
        self.assertEqual(result["identity_boundary_ore"], {"iron": 2})

    def test_unknown_hull_change(self):
        r = row(1, after=ship(20, "B"))
        self.assertEqual(self.read(r)["inventory_gaps"], 1)

    def test_token_subsets_and_missing(self):
        self.assertEqual(self.read(row(1))["tokens"], 100)
        result = self.read(row(1, client={}), row(2))
        self.assertEqual(result["tokens"], 100)
        self.assertEqual(result["unmetered_rounds"], 1)
        self.assertIsNone(result["ore_per_1000_tokens"])
        self.assertIsNone(self.read(row(1, client={}))["tokens"])
        self.assertEqual(
            self.read(
                row(1, client={"usage": {"input_tokens": 70, "output_tokens": 2}})
            )["tokens"],
            72,
        )

    def test_bad_tokens(self):
        for field, value in [
            ("total_tokens", 1),
            ("total_tokens", True),
            ("input_tokens", -2),
            ("output_tokens", "2"),
            ("cached_input_tokens", 91),
            ("reasoning_output_tokens", 11),
        ]:
            r = row(1)
            r["client"]["usage"][field] = value
            with self.assertRaises(ValueError):
                self.read(r)

    def test_sale_requires_balance(self):
        r = row(1, op="trade", receipt=dict(sold=9, side="sell", credits_gained=30))
        self.assertEqual(self.read(r)["unmatched_trades"], 1)
        r["after"]["credits"] = 130
        self.assertEqual(self.read(r)["sale_receipts"], 30)
        r.update(command_status="rejected", accepted_action=None)
        self.assertEqual(self.read(r)["sale_receipts"], 0)

    def test_build_must_use_extra_volume(self):
        r = row(1, op="build", receipt=dict(paid=True, rebuilt=True, cost={"iron": 40}))
        r["after"].update(cargoMax=20, cargoFree=9)
        self.assertIsNone(self.read(r)["builds"][0]["used_extra_at"])
        a = row(2, pre=900)
        a["observation"]["ship"].update(cargoMax=20, cargoFree=10)
        self.assertIsNone(self.read(r, a)["builds"][0]["used_extra_at"])
        a["observation"]["ship"].update(cargoFree=9)
        result = self.read(r, a)
        self.assertEqual(result["builds"][0]["used_extra_at"], 2)
        self.assertEqual(result["build_materials"], {"iron": 40})

    def test_replaced_hull_cannot_earn_old_record(self):
        r = row(1, op="build", receipt=dict(paid=True, rebuilt=True, cost={"iron": 40}))
        r["after"].update(cargoMax=20)
        a = row(2, op="travel", after=ship(0, "B") | dict(cargoMax=25, cargoFree=0))
        self.assertIsNone(self.read(r, a)["builds"][0]["used_extra_at"])

    def test_contradictions(self):
        for r in (
            row(0),
            row(1, "Other"),
            row(1, accepted_action="trade"),
            row(1, command_status="unknown"),
            row(1, post=True),
            row(1, post=-1),
            row(True),
            row(1, ship_lost=1),
        ):
            with self.assertRaises(ValueError):
                self.read(r)
        for a, b in (
            (row(1), row(3)),
            (row(1), row(1)),
            (row(1, ship_lost=True), row(2)),
        ):
            with self.assertRaises(ValueError):
                self.read(a, b)

    def test_safe_prefix(self):
        p = self.write([row(1)])
        with p.open("ab") as f:
            f.write(b'{"unfinished"')
        with self.assertRaises(ValueError):
            score(self.root)
        self.assertEqual(score(self.root, 1)["common_rounds"], 1)
        self.write([row(1)])
        with self.assertRaises(ValueError):
            score(self.root, 2)
        self.write([row(1, ship_lost=True)])
        self.assertEqual(score(self.root, 2)["common_rounds"], 1)

    def test_invalid_json_and_empty(self):
        p = self.write([])
        for content in (b"", b'{"turn":1,"turn":2}\n', b'{"turn":NaN}\n'):
            p.write_bytes(content)
            with self.assertRaises(ValueError):
                score(self.root)

    def test_cli_verify_journal_provenance(self):
        self.write([row(1)])
        out = str(self.root / "report")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            args = ["campaign", "score", str(self.root), "--out", out]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 2)
            check = ["campaign", "verify", str(self.root), out]
            self.assertEqual(main(check), 0)
            self.write([row(1, private_changed=True)])
            self.assertEqual(main(check), 2)

    def test_invalid_target_categories_and_usage(self):
        from avorion_eval.targets import CHANNELS

        rows = []
        for i in range(1, 5):
            sample = row(
                i, op="salvage", command_status="invalid", accepted_action=None
            )
            sample["submitted"]["target"] = "private-id"
            if i < 4:
                scan = {k: [] for k in CHANNELS}
                if i < 3:
                    scan["loot"] = [dict(id="private-id")]
                sample["observation"]["scan"] = scan
            rows.append(sample)
        rows[1]["client"] = {}
        r = self.read(*rows)
        self.assertEqual(r["wrong_kind"], 2)
        self.assertNotIn("private-id", str(r))
        self.assertEqual(
            [x["code"] for x in r["invalid_targets"]],
            ["wrong_kind", "wrong_kind", "not_in_scan", "incomplete_scan"],
        )
        self.assertEqual(r["invalid_targets"][1]["occurrence"], 2)
        self.assertIsNone(r["invalid_targets"][1]["tokens"])

    def test_eligible_target_is_not_blamed_for_another_error(self):
        from avorion_eval.targets import CHANNELS

        r = row(1, op="attack", command_status="invalid", accepted_action=None)
        r["submitted"]["target"] = "friendly"
        r["observation"]["scan"] = {
            k: [{"id": "friendly"}] if k in ("friendlies", "loot") else []
            for k in CHANNELS
        }
        self.assertEqual(self.read(r)["invalid_targets"], [])
