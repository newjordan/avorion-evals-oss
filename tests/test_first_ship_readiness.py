import unittest

from avorion_eval.first_ship.crew_readiness import assess


class CrewReadinessTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "observed": True, "currentWorkforce": {"1": 2}, "requiredWorkforce": {"1": 2},
            "crewSize": 2, "quartersCapacity": 4,
        }

    def test_ready(self):
        self.assertTrue(assess(self.state)["ready"])

    def test_missing_role_despite_total_crew(self):
        self.state["requiredWorkforce"]["3"] = 1
        self.assertEqual(assess(self.state)["workforce_deficits"], {"3": 1})

    def test_overcrowding_is_not_readiness(self):
        self.state["crewSize"] = 7
        self.assertFalse(assess(self.state)["ready"])
        self.assertEqual(assess(self.state)["crew_over_capacity"], 3)

    def test_missing_and_nonfinite_telemetry_invalid(self):
        for value in (None, True, -1, float("nan")):
            self.state["quartersCapacity"] = value
            self.assertFalse(assess(self.state)["valid"])
        self.assertFalse(assess({})["valid"])

    def test_empty_lua_workforce_means_zero_workers(self):
        self.state["currentWorkforce"] = []
        self.assertFalse(assess(self.state)["ready"])
        self.assertTrue(assess(self.state)["valid"])
