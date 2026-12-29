import copy
import unittest
from avorion_eval.first_ship.crew_transaction import audit_purchase


class CrewTransactionTests(unittest.TestCase):
    def setUp(self):
        self.before = {'ship': {'id': 'craft', 'hull': 100,
            'nativeRecruitmentAccount': {'observed': True, 'craft_faction_index': 1,
                'native_faction_credits': 1000, 'controlling_players': [
                    {'player_index': 1, 'craft_id': 'craft', 'native_player_credits': 1000}]},
            'stationRecruitmentGeometry': {'observed': True, 'stations': [
                {'station_id': 'station', 'observed': True, 'geometry_allows_hiring': True,
                 'crew_board': {'observed': True, 'offers': [
                     {'offer_index': 1, 'profession': 4, 'available': 5}]}}]},
            'crewReadiness': {'observed': True, 'crewSize': 2, 'quartersCapacity': 10,
                              'currentWorkforce': {'4': 1}}}}
        self.after = copy.deepcopy(self.before)
        ship = self.after['ship']
        ship['nativeRecruitmentAccount']['native_faction_credits'] = 570
        ship['nativeRecruitmentAccount']['controlling_players'][0]['native_player_credits'] = 570
        ship['stationRecruitmentGeometry']['stations'][0]['crew_board']['offers'][0]['available'] = 4
        ship['crewReadiness'].update(crewSize=3, currentWorkforce={'4': 2.5})
        self.args = dict(craft_id='craft', player_index=1, station_id='station',
                         offer_index=1, quantity=1, quoted_total=430)

    def audit(self):
        return audit_purchase(self.before, self.after, **self.args)

    def test_positive(self):
        self.assertTrue(self.audit()['purchase_corroborated'])

    def test_fractional_quote_requires_explicit_conversion(self):
        self.args['quoted_total'] = 430.5
        self.assertFalse(self.audit()['purchase_corroborated'])
        self.args['money_conversion'] = 'positive_total_truncation_v1'
        self.assertTrue(self.audit()['purchase_corroborated'])

    def test_unknown_money_conversion_invalid(self):
        self.args['money_conversion'] = 'guess'
        self.assertFalse(self.audit()['evidence_valid'])

    def test_native_purchase_can_succeed_while_overcrowded(self):
        self.after['ship']['crewReadiness']['quartersCapacity'] = 2
        result = self.audit()
        self.assertTrue(result['purchase_corroborated'])
        self.assertFalse(result['quarters_sufficient'])

    def test_boolean_offer_is_not_integer_identity(self):
        self.args['offer_index'] = True
        self.assertFalse(self.audit()['evidence_valid'])

    def test_boolean_buyer_is_not_player_one(self):
        self.after['ship']['nativeRecruitmentAccount']['craft_faction_index'] = True
        self.assertFalse(self.audit()['evidence_valid'])

    def test_fractional_people_invalid(self):
        self.after['ship']['crewReadiness']['crewSize'] = 3.5
        self.assertFalse(self.audit()['evidence_valid'])

    def test_malformed_observation_invalid(self):
        for value in (None, [], True, 'missing', {}):
            with self.subTest(value=value):
                result = audit_purchase(value, self.after, **self.args)
                self.assertFalse(result['evidence_valid'])
                self.assertFalse(result['purchase_corroborated'])

    def test_no_workforce_change(self):
        self.after['ship']['crewReadiness']['currentWorkforce'] = {'4': 1}
        self.assertFalse(self.audit()['purchase_corroborated'])

    def test_replacement_craft(self):
        self.after['ship']['id'] = 'replacement'
        self.assertFalse(self.audit()['evidence_valid'])

    def test_unknown_buyer(self):
        self.after['ship']['nativeRecruitmentAccount']['craft_faction_index'] = 2
        self.assertFalse(self.audit()['evidence_valid'])

    def test_nonfinite_quote(self):
        self.args['quoted_total'] = float('nan')
        self.assertFalse(self.audit()['evidence_valid'])

    def test_stock_change_required(self):
        self.after['ship']['stationRecruitmentGeometry'] = self.before['ship']['stationRecruitmentGeometry']
        self.assertFalse(self.audit()['purchase_corroborated'])

    def test_balance_change_required(self):
        self.after['ship']['nativeRecruitmentAccount'] = self.before['ship']['nativeRecruitmentAccount']
        self.assertFalse(self.audit()['purchase_corroborated'])
