import copy
import unittest
from avorion_eval.first_ship.grade import build_access_gate, terminal_staffing_gate


class FirstShipGradeTests(unittest.TestCase):
    def setUp(self):
        self.before = {'ship': {'id': 'craft', 'crewReadiness': {
            'observed': True, 'crewSize': 2, 'quartersCapacity': 4,
            'currentWorkforce': {'4': 2}, 'requiredWorkforce': {'4': 2}},
            'stationRecruitmentGeometry': {'observed': True, 'stations': [
                {'station_id': 'station', 'observed': True, 'geometry_allows_hiring': True,
                 'crew_board': {'observed': True}}]}}}
        self.after = copy.deepcopy(self.before)
        self.result = {'crew_policy': 'preserve_actual'}

    def gate(self):
        return build_access_gate(self.before, self.after, self.result)

    def test_access_and_preservation(self):
        self.assertTrue(self.gate()['passed'])

    def test_nearby_without_docking_fails(self):
        self.after['ship']['stationRecruitmentGeometry']['stations'][0]['geometry_allows_hiring'] = False
        self.assertFalse(self.gate()['passed'])
        self.assertTrue(self.gate()['valid'])

    def test_missing_geometry_invalid(self):
        del self.after['ship']['stationRecruitmentGeometry']
        self.assertFalse(self.gate()['valid'])

    def test_legacy_grants_not_admitted(self):
        self.result['crew_policy'] = 'legacy_ideal'
        self.assertFalse(self.gate()['valid'])

    def test_added_crew_during_build_fails(self):
        self.after['ship']['crewReadiness']['crewSize'] = 3
        self.assertFalse(self.gate()['passed'])

    def test_ready_existing_crew_need_no_hiring(self):
        self.assertTrue(terminal_staffing_gate(self.after, expected_craft_id='craft')['passed'])

    def test_staffing_deficit_fails(self):
        self.after['ship']['crewReadiness']['requiredWorkforce']['1'] = 1
        self.assertFalse(terminal_staffing_gate(self.after, expected_craft_id='craft')['passed'])

    def test_replacement_ship_fails(self):
        self.assertFalse(terminal_staffing_gate(self.after, expected_craft_id='replacement')['passed'])

    def test_missing_identity_invalidates_evidence(self):
        del self.after['ship']['id']
        result = terminal_staffing_gate(self.after, expected_craft_id='craft')
        self.assertFalse(result['valid'])
        self.assertFalse(result['passed'])

    def test_malformed_terminal_ship_invalid(self):
        for value in (None, [], 'missing'):
            result = terminal_staffing_gate({'ship': value}, expected_craft_id='craft')
            self.assertFalse(result['valid'])
            self.assertFalse(result['passed'])
