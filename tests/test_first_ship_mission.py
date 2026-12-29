import copy
import unittest
from avorion_eval.first_ship.mission import score


class MissionTests(unittest.TestCase):
    def setUp(self):
        self.state = {'sector': [0, 0], 'ship': {'id': 'craft', 'hull': 100,
            'pos': [0, 0, 0], 'cargoMax': 40, 'resourcesByMaterial': {'iron': 100},
            'crewReadiness': {'observed': True, 'crewSize': 2, 'quartersCapacity': 4,
                'currentWorkforce': {'4': 2}, 'requiredWorkforce': {'4': 2}},
            'stationRecruitmentGeometry': {'observed': True, 'stations': [
                {'station_id': 's', 'observed': True, 'geometry_allows_hiring': True,
                 'crew_board': {'observed': True}}]}}}
        built = copy.deepcopy(self.state)
        built['ship']['resourcesByMaterial']['iron'] = 90
        flown = copy.deepcopy(built)
        flown['ship']['pos'] = [100, 0, 0]
        self.rows = [self.row(1, 'build', self.state, built), self.row(2, 'fly', built, flown)]
        self.rows[0]['decision']['design'] = {'blocks': [{'type': 'Hull'}]}
        self.rows[0]['result'] = {'build': {'rebuilt': True, 'paid': True,
            'identity_preserved': True, 'crew_policy': 'preserve_actual', 'cost': {'iron': 10}}}

    def row(self, turn, action, before, after):
        return {'turn': turn, 'decision': {'action': action},
                'before': copy.deepcopy(before), 'after': copy.deepcopy(after),
                'before_frame': {'ok': True}, 'after_frame': {'ok': True},
                'result': {'order_ok': True}}

    def grade(self):
        return score(self.rows, expected_craft_id='craft', episode_status='budget_completed')

    def test_paid_staffed_build_then_flight_passes(self):
        self.assertTrue(self.grade()['passed'])
        self.assertEqual(self.grade()['credited_flight_m'], 100)

    def test_claimed_payment_without_debit_fails(self):
        self.rows[0]['after']['ship']['resourcesByMaterial']['iron'] = 100
        self.assertFalse(self.grade()['passed'])

    def test_idle_drift_not_credited(self):
        self.rows[1]['decision']['action'] = 'idle'
        self.assertEqual(self.grade()['credited_flight_m'], 0)

    def test_active_tractor_excludes_fly_displacement(self):
        tractor = self.row(2, 'dock_tractor', self.rows[0]['after'], self.rows[0]['after'])
        tractor['decision']['station_id'] = 's'
        self.rows.insert(1, tractor)
        self.rows[2]['turn'] = 3
        self.assertEqual(self.grade()['credited_flight_m'], 0)

    def test_later_rebuild_resets_flight_credit(self):
        rebuild = copy.deepcopy(self.rows[0])
        rebuild['turn'] = 3
        self.rows.append(rebuild)
        self.assertEqual(self.grade()['credited_flight_m'], 0)
        self.assertFalse(self.grade()['passed'])

    def test_station_access_loss_fails(self):
        self.rows[0]['after']['ship']['stationRecruitmentGeometry']['stations'][0]['geometry_allows_hiring'] = False
        self.assertFalse(self.grade()['passed'])

    def test_missing_frames_invalid(self):
        del self.rows[1]['after_frame']
        self.assertFalse(self.grade()['valid'])

    def test_missing_measurement_invalid(self):
        self.rows[1]['after']['ship']['pos'][0] = float('nan')
        self.assertFalse(self.grade()['valid'])

    def test_overcrowding_fails(self):
        self.rows[1]['after']['ship']['crewReadiness']['quartersCapacity'] = 1
        self.assertFalse(self.grade()['passed'])

    def test_unreported_death_invalidates_budget_completion(self):
        self.rows[1]['after']['ship']['hull'] = 0
        self.assertFalse(self.grade()['valid'])

    def test_interruption_invalid(self):
        result = score(self.rows, expected_craft_id='craft', episode_status='invalid_or_interrupted')
        self.assertFalse(result['valid'])

    def test_terminal_death_requires_alive_prefix_and_aligned_same_craft(self):
        before = {'ship': {'id': 'craft', 'hull': 100}}
        after = {'ship': {'id': 'craft', 'hull': 0}}
        row = {'turn': 1, 'before': before, 'after': after, 'decision': {'action': 'idle'},
               'before_frame': {'ok': True}, 'after_frame': {'ok': True, 'state': after,
               'view_alignment': {'aligned': True, 'controlled_entity_id': 'craft'}}}
        def grade(rows): return score(rows, expected_craft_id='craft', episode_status='craft_destroyed')
        self.assertTrue(grade([row])['valid'])
        self.assertFalse(grade([row])['passed'])
        repeated = copy.deepcopy(row)
        repeated['turn'] = 2
        self.assertFalse(grade([row, repeated])['valid'])
        for hull in (None, False, -1, 1):
            modified = copy.deepcopy(row)
            modified['after']['ship']['hull'] = hull
            self.assertFalse(grade([modified])['valid'])
