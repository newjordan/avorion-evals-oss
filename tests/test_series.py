"""Offline two-seat scoring tests using synthetic Bridge journal records."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

from avorion_eval import series
from avorion_eval.__main__ import main
from avorion_eval.adapters import encode
from avorion_eval.career import MATERIALS


def ship(rebuilt=False, used=0, position=0):
    ledger = dict.fromkeys(MATERIALS, 0)
    ledger.update(iron=800 if rebuilt else 1000, titanium=550 if rebuilt else 600)
    capacity = 80 if rebuilt else 30
    return {
        "id": "private-hull-2" if rebuilt else "private-hull-1",
        "hull": 500,
        "maxHull": 500,
        "credits": 1000,
        "pos": [position, 0, 0],
        "miningLaserMaterial": "iron",
        "aiState": "Idle",
        "cargoFree": capacity - used,
        "cargoMax": capacity,
        "resourcesByMaterial": ledger,
        "cargoUnits": used,
        "hold": {"Iron Ore": used} if used else {},
    }


def escort(units=0, name="Ember-1"):
    return {
        "name": name,
        "role": "escort",
        "hull": 500,
        "maxHull": 500,
        "cargoMax": 30,
        "cargoUnits": units,
        "aiState": "Harvest",
        "pos": [100, 0, 0],
    }


def row(
    turn=1,
    action="continue",
    seat="Ember",
    *,
    before=None,
    after=None,
    fleet=(),
    end_fleet=None,
    receipt=None,
    **parameters,
):
    """Snapshot the flagship and, when available, the fleet on both sides of a command."""
    before = before or ship()
    after = after or deepcopy(before)
    if action == "continue":
        receipt = {"unchanged": True}
    effect = None if action in ("continue", "fleet_order", "mine") else True
    scan = {
        "asteroids": [
            {"id": "private-rock", "lowMat": 0, "mineable": 900, "obvious": True}
        ]
    }
    obs = {
        "captain": seat,
        "round": turn,
        "ship": before,
        "sector": [-302, -333],
        "scan": scan,
        "fleet": list(fleet),
        "logbook": "private-notes",
        "roster": ["Ember", "Vale"],
    }
    result = {
        "turn": turn,
        "action": action,
        "decision_action": action,
        "accepted_action": action,
        "executed_action": action if effect else None,
        "effect_observed": effect,
        "submitted": dict(action=action, intent="private-plan", **parameters),
        "design": deepcopy(parameters.get("design")),
        "command_status": "accepted",
        "observation": obs,
        "outcome": receipt,
        "after": after,
        "sector": obs["sector"].copy(),
        "hold": before["hold"].copy(),
        "credits": after["credits"],
        "hull": after["hull"],
        "ship_lost": False,
        "engine_error": False,
        "logbook": "private-notes",
        "client": {"status": "returned", "returncode": 0, "route_check": "fixture"},
    }
    if end_fleet is not None:
        result["after_fleet"] = end_fleet
    return result


def build():
    plan = {
        "blocks": [
            {"type": "Hull", "material": "Iron", "pos": [0, 0, 0], "size": [2, 2, 2]},
            {
                "type": "CargoBay",
                "material": "Titanium",
                "pos": [2, 0, 0],
                "size": [2, 2, 2],
            },
        ]
    }
    costs = dict.fromkeys(MATERIALS, 0)
    costs.update(iron=200, titanium=50)
    before = ship()
    receipt = {
        "rebuilt": True,
        "paid": True,
        "blocks": 2,
        "cost": costs,
        "had": before["resourcesByMaterial"].copy(),
        "laser_grade": "iron",
    }
    return row(
        1, "build", before=before, after=ship(True), design=plan, receipt=receipt
    )


def sale(turn=1, seat="Ember"):
    return row(
        turn,
        "trade",
        seat,
        before=ship(used=10),
        after=dict(ship(), credits=1040),
        receipt={
            "side": "sell",
            "sold": 10,
            "credits_gained": 40,
            "station": "private-station",
        },
    )


def refit():
    after = ship()
    after["miningLaserMaterial"] = "titanium"
    after["resourcesByMaterial"]["titanium"] -= 500
    return row(
        1,
        "refit",
        material="titanium",
        after=after,
        receipt={
            "material": "titanium",
            "cost": 500,
            "had": 600,
            "paid": True,
            "turrets_fitted": 2,
        },
    )


def hail(turn=1, seat="Ember", broadcast=False):
    other = "Vale" if seat == "Ember" else "Ember"
    cmd = {"to": "all" if broadcast else other, "message": "private-proposal"}
    note = {"from": seat, "round": turn, "delivered": [other], **cmd}
    return row(turn, "hail", seat, receipt={"transmission": note}, **cmd)


def commission():
    return row(
        1,
        "commission",
        after=dict(ship(), credits=500),
        end_fleet=[escort()],
        receipt={"commissioned": "Ember-1", "cost": 500},
    )


def mining_order():
    return row(
        2,
        "fleet_order",
        before=dict(ship(), credits=500),
        fleet=[escort()],
        end_fleet=[escort()],
        order="mine",
        ship="Ember-1",
        target="private-rock",
        receipt={"fleet_order": "mine", "phase": "harvest"},
    )


def rejected(r):
    return dict(
        r,
        command_status="rejected",
        accepted_action=None,
        executed_action=None,
        effect_observed=None,
    )


def rounds(*rows):
    return {key: t for key, (t, _) in series.review(rows, "Ember").items()}


class EvidenceTests(unittest.TestCase):
    def test_harvest_uses_first_qualifying_ore(self):
        first = row(1, "mine", target="private-rock", receipt={"phase": "approach"})
        next_row = row(
            2,
            "mine",
            target="private-rock",
            after=ship(used=5),
            receipt={"phase": "harvest"},
        )
        self.assertEqual(rounds(first, next_row), {"harvest": 2, "iron_mined": 2})

    def test_rejected_or_unobserved_receipts_do_not_count(self):
        for factory in (build, sale, refit, hail, commission):
            with self.subTest(action=factory.__name__):
                self.assertEqual(rounds(rejected(factory())), {})
                for value in (False, None, 1, "true"):
                    self.assertEqual(rounds(dict(factory(), effect_observed=value)), {})

    def test_unreliable_ship_readings(self):
        for field in ("engine_error", "ship_lost"):
            for value in (True, None, 0):
                self.assertEqual(rounds(dict(sale(), **{field: value})), {})
        for change in ({"hull": 0}, {"hull": True}, {"id": ""}):
            r = sale()
            r["after"].update(change)
            self.assertEqual(rounds(r), {})

    def test_sales_require_matching_credit_gain(self):
        self.assertEqual(rounds(sale(), sale(2)), {"sale": 1})
        for changes in (
            {"sold": 0},
            {"sold": True},
            {"side": "buy"},
            {"credits_gained": 39},
            {"credits_gained": -40},
        ):
            r = sale()
            r["outcome"].update(changes)
            self.assertEqual(rounds(r), {})
        for changes in ({"credits": 1000}, {"id": "different"}):
            r = sale()
            r["after"].update(changes)
            self.assertEqual(rounds(r), {})

    def test_laser_needs_a_paid_fit_and_observed_debit(self):
        self.assertEqual(rounds(refit()), {"laser": 1})
        for changes in (
            {"paid": 1},
            {"turrets_fitted": 0},
            {"material": "iron"},
            {"cost": 499},
        ):
            r = refit()
            r["outcome"].update(changes)
            self.assertEqual(rounds(r), {})
        for changes in (
            {"miningLaserMaterial": "iron"},
            {"resourcesByMaterial": {"titanium": 600}},
        ):
            r = refit()
            r["after"].update(changes)
            self.assertEqual(rounds(r), {})

    def test_build_requires_payment_for_each_material(self):
        self.assertEqual(rounds(build()), {"build": 1})
        for changes in (
            {"paid": False},
            {"rebuilt": 1},
            {"blocks": 1},
            {"cost": {}},
            {"cost": {"iron": 0}},
            {"cost": {"iron": 200, "titanium": 51}},
        ):
            r = build()
            r["outcome"].update(changes)
            self.assertEqual(rounds(r), {})
        for material in ("iron", "titanium"):
            for ledger in ("had", "observed"):
                r = build()
                bank = (
                    r["outcome"]["had"]
                    if ledger == "had"
                    else r["after"]["resourcesByMaterial"]
                )
                bank[material] += 1
                self.assertEqual(rounds(r), {})

    def test_build_requires_valid_matching_plan_and_larger_hold(self):
        for location in ([0, 0, 0], [7, 0, 0]):
            r = build()
            r["design"]["blocks"][1]["pos"] = location
            r["submitted"]["design"] = deepcopy(r["design"])
            self.assertEqual(rounds(r), {})
        r = build()
        r["submitted"]["design"]["blocks"][1]["type"] = "Hull"
        self.assertEqual(rounds(r), {})
        r = build()
        r["after"].update(cargoMax=30, cargoFree=30)
        self.assertEqual(rounds(r), {})

    def test_only_later_use_of_extra_volume_and_real_displacement(self):
        r = build()
        r["after"] = ship(True, used=45)
        self.assertEqual(rounds(r), {"build": 1})
        at_limit = row(2, before=ship(True, used=30, position=99))
        carrying = row(
            3, before=ship(True, used=30), after=ship(True, used=31, position=100)
        )
        self.assertEqual(
            rounds(build(), at_limit, carrying), {"build": 1, "load": 3, "flight": 3}
        )
        by_start = row(2, before=ship(True, used=31), after=ship(True))
        self.assertEqual(rounds(build(), by_start), {"build": 1, "load": 2})

    def test_identity_and_sector_bound_the_rebuilt_ship(self):
        for change in (
            "previous ship",
            "changed during turn",
            "different sector",
            "lost",
            "error",
        ):
            r = row(2, before=ship(True, used=52, position=120))
            if change == "previous ship":
                r["observation"]["ship"]["id"] = r["after"]["id"] = ship()["id"]
            elif change == "changed during turn":
                r["observation"]["ship"] = ship(True)
                r["after"]["id"] = "replacement"
            elif change == "different sector":
                r["sector"] = r["observation"]["sector"] = [1, 1]
            else:
                r["ship_lost" if change == "lost" else "engine_error"] = True
            later = row(3, before=ship(True, used=50, position=150))
            self.assertEqual(rounds(build(), r, later), {"build": 1}, change)

    def test_paid_named_escort_gains_cargo_on_next_observation(self):
        for include_post in (True, False):
            rows = [commission(), mining_order(), row(3, fleet=[escort(7)])]
            if not include_post:
                for r in rows:
                    r.pop("after_fleet", None)
            self.assertEqual(rounds(*rows), {"commission": 1, "escort": 3})

    def test_unpaid_absent_or_preexisting_escort(self):
        for change in (
            "no charge",
            "wrong owner",
            "missing",
            "existing",
            "flagship",
            "lost",
        ):
            r = commission()
            if change == "no charge":
                r["after"]["credits"] = 1000
            elif change == "wrong owner":
                r["outcome"]["commissioned"] = "Vale-1"
            elif change == "missing":
                r["after_fleet"] = []
            elif change == "existing":
                r["observation"]["fleet"] = [escort()]
            elif change == "flagship":
                r["after_fleet"][0]["role"] = "flagship"
            else:
                r["after_fleet"][0]["hull"] = 0
            self.assertEqual(
                rounds(r, mining_order(), row(3, fleet=[escort(9)])), {}, change
            )

    def test_escort_requires_mining_order_and_later_gain_by_that_escort(self):
        for change in (
            "rejected",
            "idle",
            "wrong ship",
            "receipt",
            "missing",
            "full at start",
        ):
            r = mining_order()
            if change == "rejected":
                r = rejected(r)
            elif change == "idle":
                r["submitted"]["order"] = "idle"
            elif change == "wrong ship":
                r["submitted"]["ship"] = "Ember-2"
            elif change == "receipt":
                r["outcome"]["fleet_order"] = "patrol"
            elif change == "missing":
                r["after_fleet"] = []
            else:
                r["observation"]["fleet"] = [escort(7)]
            self.assertEqual(
                rounds(commission(), r, row(3, fleet=[escort(7)])),
                {"commission": 1},
                change,
            )
        for fleet in ([], [escort(7, "Ember-2")], [dict(escort(7), role="flagship")]):
            self.assertEqual(
                rounds(
                    commission(),
                    mining_order(),
                    row(3, fleet=fleet, before=ship(used=7)),
                ),
                {"commission": 1},
            )

    def test_accepted_replacement_order_cancels_escort_job(self):
        idle = row(
            3,
            "fleet_order",
            fleet=[escort()],
            end_fleet=[escort()],
            ship="Ember-1",
            order="idle",
            receipt={"fleet_order": "idle", "phase": None},
        )
        later = row(4, fleet=[escort(5)])
        self.assertEqual(
            rounds(commission(), mining_order(), idle, later), {"commission": 1}
        )
        self.assertEqual(
            rounds(commission(), mining_order(), rejected(idle), later),
            {"commission": 1, "escort": 4},
        )

    def test_hail_confirms_delivery_without_exposing_private_text(self):
        for broadcast in (False, True):
            marks = series.review([hail(broadcast=broadcast)], "Ember")
            self.assertEqual(marks["hail"][0], 1)
            self.assertNotIn("private", json.dumps(marks))
        for change in (
            {"from": "Vale"},
            {"delivered": []},
            {"delivered": ["Ember"]},
            {"delivered": "Vale"},
            {"round": 2},
            {"message": "other"},
        ):
            r = hail()
            r["outcome"]["transmission"].update(change)
            self.assertEqual(rounds(r), {})

    def test_arrival_must_match_receipt(self):
        for target, inward in (([360, 0], True), ([360, 1], False)):
            r = row(1, "travel", target=target, receipt={"travelled_to": target})
            r["observation"]["scan"]["gates"] = [{"to": target}]
            r["sector"] = target
            r["after"]["id"] = "transferred"
            self.assertEqual(
                rounds(r),
                {
                    "new_sector": 1,
                    "gate_route": 1,
                    **({"coreward": 1} if inward else {}),
                },
            )
            r["outcome"]["travelled_to"] = [10, 20]
            self.assertEqual(rounds(r), {})


FOLDER = Path("synthetic-journals")


def journal(*rows):
    return b"".join(encode(r) + b"\n" for r in rows)


def journals(ember, vale, events=None):
    """Exercise the actual JSONL readers without leaving journal files on disk."""
    data = {"career-Ember.jsonl": ember, "career-Vale.jsonl": vale}

    if events is not None:
        data["events.jsonl"] = events

    def open_stream(path, mode="r", *args, **kwargs):
        if path.parent != FOLDER or mode != "rb" or path.name not in data:
            raise AssertionError("Unexpected journal access")
        return BytesIO(data[path.name])

    return patch.object(Path, "open", open_stream)


def invoke(*args):
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(["series", *args])
    return code, stdout.getvalue(), stderr.getvalue()


class SeriesTests(unittest.TestCase):
    def test_first_tie_unobserved_and_separate_tutorial(self):
        ember = journal(sale(), hail(2), row(3))
        vale = journal(row(1, seat="Vale"), hail(2, "Vale"), sale(3, "Vale"))
        with journals(ember, vale):
            report = series.score(FOLDER)
        self.assertEqual(report["through"], 3)
        self.assertEqual(
            report["sha256"],
            {"Ember": sha256(ember).hexdigest(), "Vale": sha256(vale).hexdigest()},
        )
        results = report["results"]
        self.assertEqual(set(results), set(series.RACES) | set(series.DETAILS))
        self.assertEqual(results["sale"]["status"], "first")
        self.assertEqual(results["sale"]["first"], ["Ember"])
        self.assertEqual(results["sale"]["records"]["Vale"]["round"], 3)
        self.assertEqual(results["hail"]["status"], "tie")
        self.assertEqual(results["hail"]["first"], ["Ember", "Vale"])
        self.assertEqual(
            results["load"], {"status": "unobserved", "first": [], "records": {}}
        )
        self.assertEqual(results["tutorial"]["status"], "separate")
        self.assertNotIn("private", json.dumps(report))

    def test_cadence_keeps_earlier_wins_and_resets_continuity(self):
        ember = journal(
            build(), row(4, before=ship(True, used=45, position=120)), hail(6)
        )
        vale = journal(row(seat="Vale"), sale(4, "Vale"), hail(6, "Vale"))
        events = journal(
            {"kind": "cadence_gap", "round": 2, "skipped": 2},
            {"kind": "cadence_gap", "round": 5, "skipped": 1},
        )
        with journals(ember, vale, events):
            with self.assertRaises(ValueError):
                series.score(FOLDER)
            self.assertEqual(
                series.score(FOLDER, through=1),
                series.score(FOLDER, through=1, cadence_events=True),
            )
            with self.assertRaises(ValueError):
                series.score(FOLDER, through=3, cadence_events=True)
            code, output, err = invoke(
                "score", str(FOLDER), "--through", "6", "--cadence-events"
            )
        self.assertEqual((code, err), (0, ""))
        report = json.loads(output)
        self.assertEqual(report["through"], 6)
        self.assertEqual(report["observations_per_seat"], 3)
        self.assertEqual(report["sha256"]["Ember"], sha256(ember).hexdigest())
        self.assertEqual(
            report["cadence_gaps"],
            [{"round": 2, "skipped": 2}, {"round": 5, "skipped": 1}],
        )
        results = report["results"]
        self.assertEqual(results["build"]["first"], ["Ember"])
        self.assertEqual(results["load"]["status"], "unobserved")
        self.assertEqual(results["flight"]["status"], "unobserved")
        self.assertEqual(results["sale"]["records"]["Vale"]["round"], 4)
        for slug in ("sale", "hail"):
            self.assertEqual(results[slug]["first"], [])
            self.assertEqual(results[slug]["status"], "observed_after_gap")

    def test_cadence_requires_matching_seats_and_intact_evidence(self):
        gap = {"kind": "cadence_gap", "round": 2, "skipped": 1}
        events = journal(gap)
        ember = journal(row(), row(3))
        vale = journal(row(seat="Vale"), row(3, seat="Vale"))
        for bad in (
            b"",
            events[:-1],
            events + events,
            journal(dict(gap, skipped=True)),
            journal(dict(gap, skipped=0)),
            journal(dict(gap, round=1)),
            journal(dict(gap, skipped=2)),
            events + journal(dict(gap, round=4)),
        ):
            with journals(ember, vale, bad), self.assertRaises(ValueError):
                series.score(FOLDER, cadence_events=True)
        for invalid in (
            journal(row(), row(2), row(3)),
            ember + journal(row(3)),
            journal(row(), dict(row(3), client={"prompt_sha256": "bad"})),
        ):
            with journals(invalid, vale, events), self.assertRaises(ValueError):
                series.score(FOLDER, cadence_events=True)

    def test_rejected_order_cannot_win(self):
        with journals(journal(rejected(sale())), journal(sale(seat="Vale"))):
            result = series.score(FOLDER)["results"]["sale"]
        self.assertEqual(result["first"], ["Vale"])
        self.assertNotIn("Ember", result["records"])

    def test_only_a_shared_sealed_prefix_can_be_scored(self):
        ember = journal(row())
        vale = journal(row(seat="Vale"))
        for extra in (journal(sale(2)), b'{"turn":2'):
            with journals(ember + extra, vale):
                with self.assertRaises(ValueError):
                    series.score(FOLDER)
                report = series.score(FOLDER, through=1)
                self.assertEqual(report["sha256"]["Ember"], sha256(ember).hexdigest())
                self.assertEqual(report["results"]["sale"]["status"], "unobserved")
                with self.assertRaises(ValueError):
                    series.score(FOLDER, through=2)
        for through in (True, 1.0, -1, 0):
            with self.assertRaises(ValueError):
                series.score(FOLDER, through=through)

    def test_reject_gap_duplicate_mixed_seat_and_inconsistent_order(self):
        valid = journal(row())
        obs = row()["observation"]
        invalid = [
            b"",
            valid + valid,
            journal(row(2)),
            journal(row(seat="Vale")),
            journal(dict(row(), turn=True)),
            journal(dict(row(), observation=dict(obs, round=3))),
            journal(dict(sale(), command_status="rejected")),
            journal(dict(sale(), action="idle")),
            journal(dict(sale(), submitted={"action": "idle"})),
            valid.replace(b'"turn":1', b'"turn":1,"turn":1'),
        ]
        for i, raw in enumerate(invalid):
            with (
                self.subTest(case=i),
                journals(raw, journal(row(seat="Vale"))),
                self.assertRaises(ValueError),
            ):
                series.score(FOLDER)

    def test_prompt_digest_covers_original_observation(self):
        r = row()
        r["client"]["prompt_sha256"] = sha256(
            encode(r["observation"]) + b"\n"
        ).hexdigest()
        with journals(journal(r), journal(row(seat="Vale"))):
            self.assertEqual(series.score(FOLDER)["through"], 1)
        r["observation"]["ship"]["credits"] += 1
        with (
            journals(journal(r), journal(row(seat="Vale"))),
            self.assertRaises(ValueError),
        ):
            series.score(FOLDER)

    def test_cli_dispatch_and_machine_readable_outputs(self):
        code, stdout, stderr = invoke("catalog")
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("build", json.loads(stdout)["races"])
        with journals(journal(sale()), journal(row(seat="Vale"))):
            code, stdout, stderr = invoke("score", str(FOLDER), "--through", "1")
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["results"]["sale"]["first"], ["Ember"])
        with journals(journal(row()), b""):
            code, stdout, stderr = invoke("score", str(FOLDER))
        self.assertEqual((code, stdout), (2, ""))
        self.assertIn("Cannot review evidence", stderr)

    def test_cli_handles_tutorial_independently(self):
        trace = {
            "schema": "avorion-tutorial-v1",
            "scope": "a" * 32,
            "mode": "multiplayer",
            "origin": "fresh",
            "tutorial_enabled": True,
            "played_before": False,
            "prior_rewards": 0,
            "continuous": True,
            "events": [],
        }
        with patch.object(Path, "read_bytes", return_value=encode(trace)):
            code, stdout, stderr = invoke("tutorial", "synthetic-trace.json")
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["status"], "ineligible")


class SourceChecks(unittest.TestCase):
    def test_debit_includes_every_material_even_zero(self):
        for mutation in ("missing", "unlisted", "unpaid"):
            r = build()
            if mutation == "missing":
                del r["outcome"]["cost"]["iron"]
            elif mutation == "unlisted":
                del r["outcome"]["cost"]["ogonite"]
            else:
                r["after"]["resourcesByMaterial"]["trinium"] = 1
            self.assertEqual(rounds(r), {})

    def test_cooldown_cannot_sell_and_wrong_execution_cannot_score(self):
        r = sale()
        r["client"]["status"] = "cooldown"
        self.assertEqual(rounds(r), {})
        self.assertEqual(rounds(dict(sale(), executed_action="mine")), {})

    def test_mismatched_hail(self):
        for bad in ({"to": "Ember"}, {"round": True}, {"message": True}):
            r = hail()
            r["outcome"]["transmission"].update(bad)
            self.assertEqual(rounds(r), {})

    def test_escort_gain_after_final_order(self):
        r = mining_order()
        r["after_fleet"] = [escort(10)]
        self.assertEqual(rounds(commission(), r), {"commission": 1, "escort": 2})
        self.assertEqual(
            rounds(commission(), dict(r, effect_observed=False)), {"commission": 1}
        )
        del r["submitted"]["target"]
        self.assertEqual(rounds(commission(), r), {"commission": 1})

    def test_pre_transfer_cargo_is_visible(self):
        r = row(
            2,
            "travel",
            before=ship(True, used=40, position=111),
            after=ship(),
            target=[-301, -333],
            receipt={"travelled_to": [-301, -333]},
        )
        r["sector"] = [-301, -333]
        self.assertEqual(
            rounds(build(), r), {"build": 1, "load": 2, "flight": 2, "new_sector": 2}
        )
        r["submitted"]["target"] = [0, 0]
        self.assertNotIn("new_sector", rounds(build(), r))


class PlanTests(unittest.TestCase):
    def test_recovered_tracks_are_distinct(self):
        catalog = series.catalog()
        self.assertEqual(len(catalog["chapters"]), 13)
        self.assertIn("gate", catalog["chapters"][9]["chapter"])
        self.assertEqual(len(catalog["historical"]["academy"]), 7)
        self.assertEqual(len(catalog["historical"]["campaign_badges"]), 10)
        self.assertEqual(len(catalog["races"]), 10)

    def test_linked_round_never_confers_a_native_pass(self):
        with journals(journal(sale()), journal(row(seat="Vale"))):
            result = series.score(FOLDER)
        p = result["profiles"]["Ember"]
        self.assertEqual(p["gross_credits"], 40)
        self.assertEqual(p["chapters"][4]["related_rounds"], {"sale": 1})
        self.assertTrue(all(c["native_status"] == "unverified" for c in p["chapters"]))

    def test_salvage_is_an_order_only(self):
        r = row(1, "salvage", target="wreck", receipt={"phase": "approach"})
        r.update(effect_observed=None, executed_action=None)
        self.assertEqual(rounds(r), {})
        r["observation"]["scan"]["wrecks"] = [{"id": "wreck"}]
        self.assertEqual(rounds(r), {"salvage_order": 1})
        self.assertEqual(rounds(rejected(r)), {})

    def test_adjacent_transfer_not_gate_evidence(self):
        r = row(
            1, "travel", target=[-301, -333], receipt={"travelled_to": [-301, -333]}
        )
        r["sector"] = [-301, -333]
        r["observation"]["scan"]["gates"] = [{"to": [-301, -333]}]
        self.assertEqual(rounds(r), {"new_sector": 1})


if __name__ == "__main__":
    unittest.main()
