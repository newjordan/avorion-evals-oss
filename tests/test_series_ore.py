"""Synthetic raw career journals. These tests require neither a game nor a provider."""

import copy
import json
import unittest

from avorion_eval.career import MATERIALS
from avorion_eval.series_ore import ore_marks


def sample(metal, units=0, reserve=0, laser="titanium"):
    return {
        "id": "private-flagship",
        "hull": 582,
        "aiState": "Harvest",
        "miningLaserMaterial": laser,
        "cargoUnits": units,
        "hold": {metal.title() + " Ore": units} if units else {},
        "resourcesByMaterial": {m: reserve if m == metal else 0 for m in MATERIALS},
    }


def decision(
    n=1,
    action="mine",
    metal="naonite",
    before=0,
    after=0,
    laser="titanium",
    reserve=0,
    earned=0,
    remaining=1100,
):
    """Mirror the controller's two endpoint readings and explicit action receipt."""
    a = sample(metal, before, reserve, laser)
    b = sample(metal, after, reserve + earned, laser)
    obj = {
        "id": "private-asteroid",
        "lowMat": MATERIALS.index(metal),
        "mineable": remaining,
        "obvious": True,
    }
    order = {"action": action, "intent": "private objective"}
    outcome = {}
    effect = None
    if action == "mine":
        order["target"] = obj["id"]
        outcome["phase"] = "harvest"
    elif action == "continue":
        outcome["unchanged"] = True
    elif action == "refine":
        effect = True
        outcome = {
            "transport": "harness_economy",
            "refined": {metal: earned},
            "total": earned,
            "ledger": b["resourcesByMaterial"].copy(),
        }
    return {
        "turn": n,
        "action": action,
        "decision_action": action,
        "submitted": order,
        "command_status": "accepted",
        "accepted_action": action,
        "executed_action": action if effect else None,
        "effect_observed": effect,
        "engine_error": False,
        "ship_lost": False,
        "sector": [-240, -220],
        "hold": a["hold"].copy(),
        "after": b,
        "observation": {
            "round": n,
            "captain": "private-captain",
            "sector": [-240, -220],
            "ship": a,
            "scan": {"asteroids": [obj]},
            "mined_since_launch": {metal: before},
        },
        "outcome": outcome,
        "material_acquired": {metal: max(before, after)},
        "logbook": "private notes",
        "client": {
            "status": "returned",
            "route_check": "explicit Codex model flag",
            "returncode": 0,
        },
    }


def rounds(rows):
    return {key: turn for key, (turn, _) in ore_marks(rows).items()}


class OreTests(unittest.TestCase):
    def test_only_requested_marks_and_correct_tiers(self):
        all_marks = set()
        for i, metal in enumerate(MATERIALS):
            laser = MATERIALS[max(0, i - 1)]
            mining = decision(2, metal=metal, after=10, laser=laser)
            refining = decision(3, "refine", metal, before=10, earned=8, laser=laser)
            marks = rounds([mining, refining])
            self.assertEqual(marks[metal + "_mined"], 2)
            self.assertEqual(marks.get(metal + "_refined"), 3 if i <= 3 else None)
            all_marks.update(marks)
        self.assertEqual(
            all_marks,
            {
                "iron_mined",
                "iron_refined",
                "titanium_mined",
                "titanium_refined",
                "naonite_found",
                "naonite_acquired",
                "naonite_mined",
                "naonite_refined",
                "trinium_mined",
                "trinium_refined",
                "xanion_mined",
                "ogonite_mined",
                "avorion_mined",
            },
        )

    def test_delayed_gain_then_refine_in_one_reading(self):
        # A harvest may stay active across several 30-second continues. Ore can
        # enter the hold and be consumed by the refinery on that same watch.
        series = [decision(4, metal="titanium", laser="iron", remaining=4735)]
        series.extend(
            decision(n, "continue", "titanium", laser="iron", remaining=4735)
            for n in (5, 6, 7)
        )
        series.append(
            decision(
                8,
                "refine",
                "titanium",
                before=125,
                earned=166,
                laser="iron",
                remaining=4538,
            )
        )
        self.assertEqual(rounds(series), {"titanium_mined": 8, "titanium_refined": 8})

    def test_gain_on_continue_after_the_observation(self):
        r = decision(2, "continue", after=9)
        self.assertEqual(
            rounds([decision(), r]),
            {
                "naonite_found": 1,
                "naonite_acquired": 2,
                "naonite_mined": 2,
            },
        )

    def test_disappearing_rock_can_finish_harvesting(self):
        second = decision(2, "continue", before=2, after=2)
        second["observation"]["scan"]["asteroids"] = []
        second["after"]["aiState"] = "Idle"
        self.assertEqual(rounds([decision(), second])["naonite_mined"], 2)

    def test_earliest_only_and_no_private_strings(self):
        rows = [decision(after=3), decision(2, before=3, after=5)]
        prior = copy.deepcopy(rows)
        marks = ore_marks(rows)
        self.assertTrue(
            all(
                n == 1 and type(detail) is str and detail
                for n, detail in marks.values()
            )
        )
        self.assertNotIn("private", json.dumps(marks))
        self.assertEqual(rows, prior)

    def test_find_requires_nonempty_tier_two_and_real_identity(self):
        for field, value in (
            ("lowMat", 1),
            ("lowMat", 2.0),
            ("lowMat", "2"),
            ("mineable", 0),
            ("mineable", -1),
            ("mineable", True),
            ("mineable", 1.5),
            ("id", ""),
        ):
            r = decision()
            r["observation"]["scan"]["asteroids"][0][field] = value
            self.assertNotIn("naonite_found", ore_marks([r]))
        # Finding a rock does not require being able to harvest it.
        self.assertEqual(rounds([decision(laser="iron")]), {"naonite_found": 1})

    def test_duplicate_target_is_ambiguous(self):
        r = decision(after=5)
        rocks = r["observation"]["scan"]["asteroids"]
        rocks.append(rocks[0].copy())
        self.assertEqual(rounds([r]), {"naonite_acquired": 1})

    def test_acquisition_is_distinct_from_harvest(self):
        for change in (
            "approach",
            "empty receipt",
            "other target",
            "underpowered",
            "other ore",
            "rejection",
            "escort",
        ):
            r = decision(after=1)
            if change == "approach":
                r["outcome"]["phase"] = "approach"
            elif change == "empty receipt":
                r["outcome"] = {}
            elif change == "other target":
                r["submitted"]["target"] = "other-asteroid"
            elif change == "underpowered":
                r["observation"]["ship"]["miningLaserMaterial"] = "iron"
            elif change == "other ore":
                r["observation"]["scan"]["asteroids"][0]["lowMat"] = 1
            elif change == "rejection":
                r.update(command_status="rejected", accepted_action=None)
            else:
                r.update(
                    action="fleet_order",
                    decision_action="fleet_order",
                    accepted_action="fleet_order",
                )
                r["submitted"].update(
                    action="fleet_order", order="mine", ship="private-escort"
                )
            marks = rounds([r])
            self.assertEqual(marks["naonite_acquired"], 1)
            self.assertNotIn("naonite_mined", marks, change)

    def test_already_held_or_counted_ore_is_not_a_gain(self):
        r = decision(before=4, after=4)
        r["material_acquired"]["naonite"] = 999
        self.assertEqual(rounds([r]), {"naonite_found": 1})
        for key in ("Naonite", "Scrap Naonite", "naonite ore", "Naonite Ore, extra"):
            r = decision(after=7)
            r["after"]["hold"] = {key: 7}
            self.assertEqual(rounds([r]), {"naonite_found": 1})

    def test_stale_or_invalid_hold_is_not_evidence(self):
        for invalid in (
            True,
            1.2,
            -1,
            "1",
            None,
            [],
            {},
            float("inf"),
            float("nan"),
            2**500,
        ):
            r = decision(after=1)
            r["after"]["hold"]["Naonite Ore"] = invalid
            self.assertEqual(rounds([r]), {"naonite_found": 1})
        r = decision(after=2)
        r["after"]["cargoUnits"] = 0
        self.assertNotIn("naonite_acquired", ore_marks([r]))

    def test_missing_readings_do_not_imply_a_healthy_active_ship(self):
        for key in ("hull", "cargoUnits"):
            r = decision(after=3)
            del r["after"][key]
            self.assertNotIn("naonite_mined", ore_marks([r]))
        first = decision()
        del first["after"]["aiState"]
        self.assertNotIn(
            "naonite_mined", ore_marks([first, decision(2, "continue", after=2)])
        )
        failed = decision(2, "continue", after=2)
        failed["effect_observed"] = False
        self.assertNotIn("naonite_mined", ore_marks([decision(), failed]))
        r = decision(after=3)
        del r["observation"]["round"]
        self.assertEqual(ore_marks([r]), {})

    def test_interrupted_chains_do_not_credit_carried_cargo(self):
        first = decision()
        third = decision(3, "continue", before=12, after=12)
        for gap in (
            [],
            [None],
            [decision(2), decision(2)],
            [dict(decision(2), engine_error=True)],
            [dict(decision(2), ship_lost=True)],
            [dict(decision(2), skipped=True)],
            [dict(decision(2), client={"status": "cooldown"})],
        ):
            marks = rounds([first, *gap, third])
            self.assertEqual(marks, {"naonite_found": 1})

    def test_same_flagship_and_sector_required(self):
        for field in ("ship", "sector", "captain"):
            r = decision(2, "continue", before=3, after=3)
            if field == "ship":
                r["observation"]["ship"]["id"] = r["after"]["id"] = "private-new-ship"
            elif field == "sector":
                r["observation"]["sector"] = r["sector"] = [0, 0]
            else:
                r["observation"]["captain"] = "private-other"
            self.assertEqual(rounds([decision(), r]), {"naonite_found": 1})
        for action in ("travel", "build"):
            r = decision(1, action, after=7)
            self.assertEqual(rounds([r]), {"naonite_found": 1})

    def test_an_intervening_order_cancels_the_harvest_link(self):
        rows = [
            decision(),
            decision(2, "fly"),
            decision(3, "continue", before=5, after=5),
        ]
        self.assertEqual(rounds(rows), {"naonite_found": 1, "naonite_acquired": 3})
        wrong = decision(2, "continue", before=5, after=5)
        wrong["observation"]["scan"]["asteroids"][0]["lowMat"] = 1
        self.assertNotIn("naonite_mined", ore_marks([decision(), wrong]))

    def test_refining_scrap_is_independent_of_mining(self):
        r = decision(11, "refine", reserve=7, earned=4)
        r["observation"]["scan"]["asteroids"] = []
        r["observation"]["ship"].update(hold={"Scrap Naonite": 10}, cargoUnits=10)
        r["hold"] = {"Scrap Naonite": 10}
        self.assertEqual(rounds([r]), {"naonite_refined": 11})

    def test_receipt_and_positive_matching_reserve_delta_are_required(self):
        paths = [
            (("after", "resourcesByMaterial", "naonite"), 7),
            (("after", "resourcesByMaterial", "naonite"), 13),
            (("outcome", "ledger", "naonite"), 12),
            (("outcome", "refined", "naonite"), 0),
            (("outcome", "refined", "naonite"), True),
            (("outcome", "total"), 2),
            (("outcome", "total"), True),
            (("observation", "ship", "resourcesByMaterial", "naonite"), False),
            (("after", "id"), "new-hull"),
            (("executed_action",), None),
            (("effect_observed",), False),
            (("accepted_action",), None),
            (("command_status",), "rejected"),
        ]
        for path, invalid in paths:
            r = decision(8, "refine", before=5, reserve=7, earned=4)
            parent = r
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = invalid
            self.assertNotIn("naonite_refined", ore_marks([r]), path)

    def test_malformed_rows_and_flags(self):
        self.assertEqual(ore_marks([{}, None, 1, "text", [], False]), {})
        for key in (
            "turn",
            "engine_error",
            "ship_lost",
            "skipped",
            "effect_observed",
            "client",
            "observation",
            "submitted",
            "outcome",
            "after",
            "sector",
            "action",
        ):
            for raw in (0, 1.0, "false", [], {}):
                if key == "outcome" and raw == {}:
                    continue  # Valid container. A blank receipt cannot establish harvest.
                r = decision(after=3)
                r[key] = raw
                self.assertEqual(ore_marks([r]), {}, (key, raw))
        for key, value in (
            ("status", "error"),
            ("status", "cooldown"),
            ("route_check", 0),
            ("returncode", False),
        ):
            r = decision(after=3)
            r["client"][key] = value
            self.assertEqual(ore_marks([r]), {})

    def test_duplicate_or_reversed_round_is_not_first(self):
        duplicate = decision(1, after=5)
        self.assertEqual(ore_marks([duplicate, duplicate]), {})
        self.assertEqual(
            rounds([decision(4), decision(3, after=5)]), {"naonite_found": 4}
        )


if __name__ == "__main__":
    unittest.main()
