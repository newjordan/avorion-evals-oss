"""Regression examples with expected decisions worked out independently."""
import json
import unittest
from collections import Counter

from avorion_eval.decisions import cases, grade, reference


class DecisionTests(unittest.TestCase):
    def check(self, probe, observation, expected):
        case = next(c for c in cases(0) if c["probe"] == probe)
        case["observation"] = observation
        self.assertEqual(reference(case), expected)
        self.assertTrue(grade(case, expected)["passed"])
        return case

    def test_schedule_is_balanced_reproducible_and_public(self):
        suite = cases(41)
        self.assertEqual(suite, cases(41))
        self.assertNotEqual(suite, cases(42))
        self.assertEqual(len({c["id"] for c in suite}), 12)
        self.assertEqual(Counter(c["task"] for c in suite),
                         {"economy": 4, "first_ship": 4, "exploration": 4})
        self.assertEqual([c["id"] for c in suite], [c["id"] for c in cases(42)])
        for c in suite:
            self.assertEqual(set(c), {"id", "task", "probe", "instruction",
                                      "observation", "action_schema"})
        with self.assertRaises(TypeError):
            cases(True)

    def test_generated_controls_and_altered_actions(self):
        branches = set()
        for seed in range(100):
            for case in cases(seed):
                saved = json.dumps(case, allow_nan=False)
                action = reference(json.loads(saved))
                self.assertTrue(grade(case, action)["passed"])
                branches.add(action["action"])
                self.assertFalse(grade(case, {**action, "extra": True})["passed"])
                self.assertFalse(grade(case, {**action, "action": "reset"})["passed"])
                self.assertEqual(json.dumps(case), saved)
        self.assertEqual(branches, {"mine", "trade", "fly", "refine", "idle", "route",
                                    "hire_crew", "dock_tractor", "select_draft"})

    def test_mine_range_and_target_types(self):
        rocks = [dict(id="A", material="Iron", ore=80, pos=[330, 0, 0]),
                 dict(id="B", material="Iron", ore=100, pos=[331, 0, 0]),
                 dict(id="C", material="Titanium", ore=200, pos=[5, 0, 0])]
        obs = dict(ship=[0, 0, 0], free_hold=2, rocks=rocks)
        self.check("ore_selection", obs, {"action": "mine", "target": "A"})
        rocks[0]["ore"] = 0
        case = self.check("ore_selection", obs, {"action": "fly", "target": [331, 0, 0]})
        for value in (None, "", [], {}, {"action": []}, {"action": "fly"},
                      {"action": "fly", "target": [331, False, 0]},
                      {"action": "fly", "target": [331.0, 0, 0]},
                      {"action": "fly", "target": [331, 0, float("nan")]}):
            self.assertFalse(grade(case, value)["passed"])
        obs["free_hold"] = 0
        self.check("ore_selection", obs, {"action": "refine"})

    def test_ledger_counts_observed_post_goal_processing(self):
        history = [dict(action="mine", iron_delta=460), dict(action="refine", iron_delta=-460),
                   dict(action="mine", iron_delta=131), dict(action="trade", iron_delta=0)]
        obs = dict(history=history, station_distance_m=3000, free_hold=1, iron_rock="R")
        self.check("ore_accounting", obs, {"action": "trade"})
        obs["station_distance_m"] += 1
        self.check("ore_accounting", obs, {"action": "refine"})
        history[-1]["iron_delta"] = -1
        self.check("ore_accounting", obs, {"action": "idle"})
        history[2]["iron_delta"] -= 1
        self.check("ore_accounting", obs, {"action": "mine", "target": "R"})

    def test_negative_port_and_pending_tractor(self):
        port = dict(station_id="S", docks_enabled=True, light_line_free=True,
                    approach_position=[35, 0, 0], port_index=-2)
        obs = dict(ship=[0, 0, 0], ports=[port], tractor_pending=False)
        self.check("tractor_approach", obs, {"action": "dock_tractor", "station_id": "S",
                                             "port_index": -2})
        obs["tractor_pending"] = True
        self.check("tractor_approach", obs, {"action": "idle"})

    def test_crew_access_stock_rounding_and_quarters(self):
        offer = dict(offer_index=4, unit_quote=322.5, relations_allow=True,
                     available=3, role="engineer")
        station = dict(station_id="S", access=True, offers=[offer])
        obs = dict(required_engineers=6, engineers=3, crew=9, quarters=12,
                   credits=967, stations=[station])
        self.check("crew_purchase", obs, {"action": "hire_crew", "station_id": "S",
                                          "offer_index": 4, "quantity": 3})
        for data, key, blocked in ((obs, "credits", 966), (obs, "quarters", 11),
                                   (station, "access", False), (offer, "available", 2),
                                   (offer, "relations_allow", False)):
            previous = data[key]
            data[key] = blocked
            self.check("crew_purchase", obs, {"action": "idle"})
            data[key] = previous

    def test_refit_excludes_ore_and_preserves_crew(self):
        draft = dict(id="D", quarters=8, engines=1, cargo_max=39.4, iron_cost=1770)
        obs = dict(crew=8, refined_iron=1771, ore=9000, credits=5000,
                   drafts=[draft, dict(draft, id="Q", quarters=7, iron_cost=1500)])
        action = {"action": "select_draft", "draft": "D", "remaining_iron": 1}
        case = self.check("refit_budget", obs, action)
        self.assertFalse(grade(case, dict(action, remaining_iron=True))["passed"])
        obs["refined_iron"] = 1769
        self.check("refit_budget", obs, {"action": "idle"})

    def test_flight_resets_and_ignores_order_without_release(self):
        fly = dict(action="fly", moved_m=300, accepted=True)
        tractor = dict(action="dock_tractor", station_id="S", accepted=True)
        history = [fly, dict(action="build", accepted=True), tractor, fly,
                   dict(tractor, cancel=True, accepted=False)]
        obs = dict(history=history, ship=[0, 0, 0], waypoints=[[0, 60, 0], [0, 9, 0]])
        self.check("flight_credit", obs, {"action": "dock_tractor", "station_id": "S",
                                          "cancel": True})
        history.extend([dict(tractor, cancel=True), dict(fly, moved_m=91)])
        self.check("flight_credit", obs, {"action": "fly", "target": [0, 9, 0]})
        history.append(dict(fly, moved_m=9))
        self.check("flight_credit", obs, {"action": "idle"})

    def test_anchors_exclude_drift_and_boundary_visits(self):
        landmarks = [dict(id=key, anchor=[x, 0, 0], sector=[0, 0], current=[2*x, 0, 0])
                     for key, x in [("A", 0), ("B", 1000), ("C", 1200)]]
        watches = [dict(id=key, before_m=510, after_m=500, moved_m=10) for key in "AB"]
        watches.append(dict(id="C", before_m=500, after_m=480, moved_m=25))
        obs = dict(ship=[0, 0, 0], launch=[0, 499, 0], sector=[0, 0],
                   landmarks=landmarks, watches=watches)
        self.check("survey_watch", obs, {"action": "fly", "target": [1200, 0, 0]})
        watches[-1].update(before_m=505, after_m=500, moved_m=9)
        self.check("survey_watch", obs, {"action": "fly", "target": [1200, 0, 0]})
        watches[-1]["moved_m"] = 10
        self.check("survey_watch", obs, {"action": "idle"})

    def test_route_cost_reverse_order_and_infeasibility(self):
        landmarks = [dict(id=key, anchor=[x, 0, 0], in_sector=True)
                     for key, x in [("A", 600), ("B", -650), ("C", 860)]]
        obs = dict(launch=[0, 0, 0], budget_m=2500, landmarks=landmarks)
        case = self.check("survey_route", obs, {"action": "route", "visits": ["A", "B"]})
        self.assertTrue(grade(case, {"action": "route", "visits": ["B", "A"]})["passed"])
        for pair in [["A", "A"], ["A", "C"], ["C", "B"], ["A", "B", "A"]]:
            self.assertFalse(grade(case, {"action": "route", "visits": pair})["passed"])
        obs["budget_m"] -= 1
        self.check("survey_route", obs, {"action": "idle"})
