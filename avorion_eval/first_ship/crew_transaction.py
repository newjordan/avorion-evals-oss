"""Corroborate an isolated native purchase from before/after engine observations.

This is not a terminal RPC receipt or proof of causal isolation. The executor
must separately bind the request, native quote, observation times and game lock.
"""
import math


def audit_purchase(before, after, *, craft_id, player_index, station_id,
                   offer_index, quantity, quoted_total, money_conversion='exact'):
    errors = []
    checks = {}

    def require(condition, name):
        if not condition:
            raise ValueError(name)

    def number(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    try:
        require(isinstance(craft_id, str) and bool(craft_id), 'craft_id_missing')
        require(type(player_index) is int and player_index > 0, 'invalid_player')
        require(isinstance(station_id, str) and bool(station_id), 'invalid_station')
        require(type(offer_index) is int and offer_index > 0, 'invalid_offer')
        require(type(quantity) is int and quantity > 0, 'invalid_quantity')
        require(number(quoted_total) and quoted_total > 0, 'invalid_quote')
        require(money_conversion in ('exact', 'positive_total_truncation_v1'), 'unknown_money_conversion')
        expected_debit = int(quoted_total) if money_conversion == 'positive_total_truncation_v1' else quoted_total
        ships, accounts, offers, workforces = [], [], [], []
        for state in (before, after):
            ship = state['ship']
            require(ship['id'] == craft_id, 'craft_identity_mismatch')
            require(number(ship['hull']) and ship['hull'] > 0, 'craft_not_alive')
            account = ship['nativeRecruitmentAccount']
            require(account['observed'] is True, 'account_unobserved')
            # Own-player accounts have an unambiguous buyer. Alliance spending
            # needs a native privilege/buyer receipt, which is not available yet.
            require(type(account['craft_faction_index']) is int and account['craft_faction_index'] == player_index, 'buyer_not_verified')
            controllers = [p for p in account['controlling_players']
                           if type(p['player_index']) is int and p['player_index'] == player_index and p['craft_id'] == craft_id]
            require(len(controllers) == 1, 'controller_not_verified')
            balance = account['native_faction_credits']
            require(number(balance) and number(controllers[0]['native_player_credits']) and controllers[0]['native_player_credits'] == balance,
                    'native_balance_not_verified')
            geometry = ship['stationRecruitmentGeometry']
            require(geometry['observed'] is True, 'station_telemetry_unobserved')
            stations = [s for s in geometry['stations'] if s['station_id'] == station_id]
            require(len(stations) == 1, 'station_not_unique')
            station = stations[0]
            require(station['observed'] is True, 'station_unobserved')
            board = station['crew_board']
            require(board['observed'] is True, 'crew_board_unobserved')
            matches = [o for o in board['offers'] if type(o['offer_index']) is int and o['offer_index'] == offer_index]
            require(len(matches) == 1, 'offer_not_unique')
            offer = matches[0]
            require(type(offer['profession']) is int and offer['profession'] >= 0, 'invalid_profession')
            require(type(offer['available']) is int and offer['available'] >= 0, 'invalid_stock')
            crew = ship['crewReadiness']
            require(crew['observed'] is True, 'crew_unobserved')
            require(type(crew['crewSize']) is int and crew['crewSize'] >= 0 and number(crew['quartersCapacity']), 'invalid_crew')
            workforce = crew['currentWorkforce']
            require(isinstance(workforce, dict) and all(number(v) for v in workforce.values()),
                    'invalid_workforce')
            ships.append(ship)
            accounts.append(balance)
            offers.append(offer)
            workforces.append(workforce)
        role = str(offers[0]['profession'])
        require(offers[0]['profession'] == offers[1]['profession'], 'offer_profession_changed')
        before_station = next(s for s in before['ship']['stationRecruitmentGeometry']['stations']
                              if s['station_id'] == station_id)
        checks = {
            'access_before': before_station.get('geometry_allows_hiring') is True,
            'stock_debit': offers[0]['available'] - offers[1]['available'] == quantity,
            'crew_increase': ships[1]['crewReadiness']['crewSize'] - ships[0]['crewReadiness']['crewSize'] == quantity,
            'native_debit': math.isclose(accounts[0] - accounts[1], expected_debit, rel_tol=0, abs_tol=1e-6),
            'profession_workforce_increased': workforces[1].get(role, 0) > workforces[0].get(role, 0),
        }
    except (KeyError, TypeError, ValueError, StopIteration) as exc:
        errors.append(str(exc) or type(exc).__name__)
    accommodation = None if errors else ships[1]['crewReadiness']['crewSize'] <= ships[1]['crewReadiness']['quartersCapacity']
    return {'evidence_valid': not errors, 'purchase_corroborated': not errors and all(checks.values()),
            'quarters_sufficient': accommodation,
            'money_conversion': money_conversion,
            'checks': checks, 'errors': errors,
            'scope': 'Own-player purchase deltas only; request attribution, isolation and terminal receipts require separate evidence.'}
