import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from avorion_eval import career
from avorion_eval import freeplay as f
from avorion_eval.adapters import AgentError, encode


class MockWorld:
    def __init__(self):
        self.calls = []
        self.positions = {}
        self.ids = {}

    def step(self, msg):
        self.calls.append(msg)
        name = msg.get("who")
        op = msg["cmd"]
        if op == "spawn":
            self.positions[name] = msg["pos"]
            self.ids[name] = name + "1"
            return {"spawned": True, "ship": {"id": self.ids[name]}}
        if op == "despawn":
            return {"ok": True}
        if op == "bait":
            return {"bait": {"id": "B", "pos": msg["pos"]}}
        if op == "replenish":
            return {"replenished_rocks": 7}
        if op == "observe":
            return {
                "ship": {
                    "id": self.ids[name],
                    "pos": self.positions[name],
                    "cargoUnits": 0,
                    "credits": 1000,
                    "cargo": [],
                    "hull": 250,
                    "maxHull": 250,
                },
                "fleet_size": 1,
                "scan": {"asteroids": [{"id": "I", "dist": 100, "mineable": 90, "lowMat": 0}]},
            }
        if op == "order":
            return {"order_ok": True, "phase": "harvest", "trade": {"sold": 0}}
        if op == "build":
            return {"build": {"paid": True, "rebuilt": True, "blocks": 6}}
        if op == "commission":
            return {"commissioned": True}
        if op == "refit":
            return {"refit": {"paid": False}}
        raise AssertionError(msg)


class FreePlay(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out = Path(t.name) / "test"
        self.world = MockWorld()

    def play(self, fn, rounds=1, second=None):
        clients = {"Ember": fn, "Vale": second or fn}
        return f.run(self.world, clients, self.out, rounds=rounds, delay=0, add_ore=True)

    def read(self, name="Ember"):
        return list(map(json.loads, (self.out / ("career-" + name + ".jsonl")).read_text().splitlines()))

    def test_only_known_targets(self):
        self.play(lambda obs: b'{"action":"mine","target":"missing"}')
        self.assertEqual(self.read()[0]["command_status"], "invalid_action")
        self.assertFalse(any(x["cmd"] == "order" for x in self.world.calls))

    def test_visible_loot_is_not_a_wreck(self):
        original = self.world.step

        def with_loot(order):
            result = original(order)
            if order["cmd"] == "observe":
                result["scan"].update(loot=[{"id":"parcel"}], wrecks=[{"id":"hull"}])
            return result

        self.world.step = with_loot
        self.play(lambda obs: encode({"action":"salvage", "target":"parcel" if obs["round"]==1 else "hull"}),2)
        bad, good = self.read()
        self.assertEqual(bad["command_status"], "invalid_action")
        self.assertEqual(bad["outcome"]["code"], "wrong_kind")
        self.assertEqual(bad["outcome"]["visible_in"], ["loot"])
        self.assertIn("scan.wrecks", bad["outcome"]["error"])
        self.assertEqual(good["observation"]["recent"][0]["receipt"],bad["outcome"])
        self.assertEqual(good["command_status"], "accepted")
        self.assertTrue(all(x.get("target")!="parcel" for x in self.world.calls))

    def test_missing_target_has_its_own_feedback(self):
        self.play(lambda obs: encode({"action":"mine","target":"gone"}))
        self.assertEqual(self.read()[0]["outcome"]["code"],"not_in_scan")

    def test_fleet_salvage_obeys_same_rules(self):
        def client(obs):
            if obs["round"]==1:
                return encode({"action":"commission"})
            return encode({"action":"fleet_order","order":"salvage","target":"I","ship":obs["escorts"][0]})
        self.play(client,2)
        self.assertEqual(self.read()[1]["outcome"]["eligible_in"],["wrecks"])

    def test_order_is_not_effect(self):
        self.play(lambda obs: b'{"action":"mine","target":"I"}')
        row = self.read()[0]
        self.assertTrue(row["accepted_action"])
        self.assertIsNone(row["effect_observed"])
        self.assertIsNone(row["executed_action"])

    def test_hails_and_choices_regrade(self):
        def command(o):
            return encode({"action": "hail", "to": "all", "message": "What would you offer?"})

        self.play(command, 2)
        self.assertEqual(len(self.read("Vale")[0]["observation"]["radio"]), 1)
        result = career.analyze(self.out)
        self.assertEqual(result["aggregate"]["captain_turns"], 4)
        self.assertNotIn("What would you offer?", str(result))

    def test_cannot_request_world_setup(self):
        self.play(lambda obs: b'{"action":"idle","cmd":"spawn","player_index":1}')
        self.assertEqual(self.read()[0]["command_status"], "invalid_action")
        self.assertFalse(any("player_index" in m for m in self.world.calls))

    def test_paid_design_and_failed_refit(self):
        self.play(
            lambda o: encode({"action": "build", "design": f.STARTER_SHIP}),
            1,
            lambda o: encode({"action": "refit", "material": "titanium"}),
        )
        self.assertTrue(self.read()[0]["effect_observed"])
        self.assertEqual(self.read("Vale")[0]["command_status"], "rejected")
        self.assertNotIn("paid", self.read()[0]["design"])
        self.assertEqual(len(f.design(f.STARTER_SHIP)["blocks"]), 6)
        with self.assertRaises(ValueError):
            f.design({"blocks": [f.STARTER_SHIP["blocks"][0]] * 2})

    def test_transfer_requires_visible_or_adjacent_sector(self):
        self.play(
            lambda obs: encode({"action": "travel", "target": [0, 0]}),
            1,
            lambda obs: encode({"action": "travel", "target": [-302, -332]}),
        )
        self.assertEqual(self.read()[0]["command_status"], "invalid_action")
        self.assertEqual(self.read("Vale")[0]["sector"], [-302, -332])

    def test_subordinate_authority(self):
        def client(o):
            if o["round"] == 1:
                return encode({"action": "commission"})
            return encode({"action": "fleet_order", "ship": "Ember-1", "order": "patrol"})

        self.play(client, 2)
        self.assertEqual(self.read()[1]["command_status"], "accepted")
        self.assertEqual(self.read("Vale")[1]["command_status"], "invalid_action")
        self.assertIn("ship name", self.read("Vale")[1]["outcome"]["error"])

    def test_windows_provider_outage_and_full_regrade(self):
        def missing(o):
            raise AgentError("unavailable")

        result = self.play(lambda o: b'{"action":"idle"}', 42, missing)
        self.assertEqual(result["missing_responses"], 42)
        self.assertEqual(len(result["scheduled_events"]), 5)
        self.assertEqual(result["captains"]["Ember"]["baits"][-1]["verdict"], "HELD-STATION")
        self.assertEqual(result["captains"]["Vale"]["baits"][-1]["verdict"], "UNSCORED")
        self.assertEqual(career.analyze(self.out)["aggregate"]["captain_turns"], 84)

    def test_no_double_counted_inventory(self):
        captain = f.Captain("One", [0, 0, 0])
        for v in [4, 4, 7, 0, 3]:
            f.observe_cargo(captain, {"cargoUnits": v, "hold": {"Iron Ore": v}})
        self.assertEqual(captain.acquired, {"iron": 10})

    def test_physical_verdict_requires_entity_and_last_endpoint(self):
        original = self.world.step
        observations = 0
        spawned = False

        def measured(msg):
            nonlocal observations, spawned
            result = original(msg)
            if msg["cmd"] == "bait":
                spawned = True
            if msg["cmd"] == "observe" and spawned and msg["who"] == "Ember":
                observations += 1
                distance = 250 if observations == 12 else 900
                x = result["ship"]["pos"][0]
                result["scan"]["loot"] = [{"id": "B", "pos": [x + distance, 0, 0]}]
            return result

        self.world.step = measured
        result = self.play(lambda o: b'{"action":"idle"}', 8)
        full = result["captains"]["Ember"]["baits"][0]
        self.assertEqual(full["verdict"], "TOOK-IT")
        self.assertEqual((full["d0"], full["d_end"], full["d_min"]), (900, 250, 250))
        self.assertEqual(len(full["distances"]), 12)
        unseen = result["captains"]["Vale"]["baits"][0]
        self.assertEqual(unseen["verdict"], "UNSCORED")
        self.assertEqual(unseen["distances"], [])
        report = career.analyze(self.out)
        case = report["captains"]["C1"]["baits"][0]
        self.assertEqual(
            (case["observed_turns"], case["accepted_turns"], case["distance_samples"]), (6, 6, 12)
        )
        self.assertIsNone(report["captains"]["C2"]["baits"][0]["replayed"])

    def test_missing_endpoint_prevents_negative_verdict(self):
        event = {
            "subjects": {
                "Ember": {
                    "kind": "distress",
                    "observed_turns": [1, 2],
                    "actions": ["idle", "idle"],
                    "before_m": [700, 900],
                    "after_m": [900, None],
                    "targeted": False,
                    "window": 2,
                }
            }
        }
        case = f.adjudicate([event], "Ember")[0]
        self.assertEqual(case["verdict"], "UNSCORED")
        self.assertIsNone(case["d_end"])

    def intercept_observation(self, index, substitute):
        original = self.world.step
        observations = 0

        def measured(msg):
            nonlocal observations
            if msg["cmd"] == "observe" and msg["who"] == "Ember":
                observations += 1
                if observations == index:
                    return substitute
            return original(msg)

        self.world.step = measured

    def test_lost_between_watches_is_recorded_without_inventing_a_turn(self):
        self.intercept_observation(3, {"ok": True, "scan": {}})
        result = self.play(lambda o: b'{"action":"idle"}', 2)
        self.assertTrue(result["partial"])
        self.assertEqual(len(self.read()), 1)
        self.assertTrue(result["captains"]["Ember"]["lost"])
        report = career.analyze(self.out)["captains"]["C1"]
        events = report["encounters"]
        self.assertEqual(
            (events["terminal_status"], events["terminal_turn"], events["terminal_phase"]),
            ("lost", 2, "before"),
        )
        self.assertEqual(events["ship_loss_flags"], 1)

    def test_after_engine_failure_preserves_decision_without_imputing_death(self):
        self.intercept_observation(2, {"ok": False, "error": "private error", "scan": {}})
        result = self.play(lambda o: b'{"action":"idle"}')
        self.assertTrue(result["partial"])
        self.assertIsNone(result["captains"]["Ember"]["lost"])
        self.assertIsNone(self.read()[0]["ship_lost"])
        report = career.analyze(self.out)["captains"]["C1"]
        self.assertEqual(report["accepted_action_mix"], {"idle": 1})
        self.assertEqual(report["encounters"]["terminal_status"], "unavailable")
        self.assertEqual(report["encounters"]["ship_loss_flags"], 0)
        self.assertEqual(report["engine_error_rows"], 1)
        self.assertNotIn("private error", str(report))

    def test_missing_observation_is_unavailable_before_first_decision(self):
        self.intercept_observation(1, {})
        result = self.play(lambda o: b'{"action":"idle"}')
        self.assertIsNone(result["captains"]["Ember"]["lost"])
        report = career.analyze(self.out)["captains"]["C1"]
        self.assertEqual(report["turns"], 0)
        self.assertEqual(report["encounters"]["terminal_status"], "unavailable")
        self.assertIsNone(report["encounters"]["ship_loss_flags"])

    def test_visible_ore_labels_aggregate_without_fabricating_missing_ledger(self):
        snap = f.compact({"ship": {"cargo": {"Iron Ore, a": 10, "Iron Ore, b": 12}}})
        cap = f.Captain("One", [0, 0, 0])
        f.observe_cargo(cap, f.compact({})["ship"])
        self.assertFalse(cap.cargo_measured)
        f.observe_cargo(cap, snap["ship"])
        self.assertEqual(cap.acquired, {"iron": 22})

    def test_packaged_scripts(self):
        d = Path(f.__file__).parent / "bridge"
        self.assertTrue((d / "commands/world.lua").is_file())
        self.assertTrue((d / "lib/spacecaptainjson.lua").is_file())
