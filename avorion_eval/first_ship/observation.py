"""Shared instrument payload for prospective text and vision first-ship arms."""
import copy

SHIP_FIELDS = ('id', 'pos', 'velocity', 'hull', 'maxHull', 'cargoMax', 'cargoFree',
               'resourcesByMaterial', 'crewReadiness')
STATION_FIELDS = ('station_id', 'observed', 'geometry_allows_hiring',
                  'nearest_distance', 'has_docking_positions', 'in_docking_area',
                  'dock_approach', 'crew_board', 'error')


def select(value, keys):
    return {k: copy.deepcopy(value[k]) for k in keys if k in value} if isinstance(value, dict) else {'observed': False}


def instruments(state):
    if not isinstance(state, dict) or not isinstance(state.get('ship'), dict):
        raise ValueError('native ship observation required')
    ship = state['ship']
    if not isinstance(ship.get('id'), str) or not ship['id']:
        raise ValueError('task craft identity required')
    selected = {key: copy.deepcopy(ship[key]) for key in SHIP_FIELDS if key in ship}
    if 'crewReadiness' in ship:
        selected['crewReadiness'] = select(ship['crewReadiness'],
            ('observed', 'crewSize', 'quartersCapacity', 'currentWorkforce', 'requiredWorkforce', 'error'))
    account = ship.get('nativeRecruitmentAccount')
    selected['nativeRecruitmentAccount'] = ({key: copy.deepcopy(account[key])
        for key in ('observed', 'craft_faction_index', 'native_faction_credits', 'error')
        if key in account} if isinstance(account, dict) else {'observed': False})
    geometry = ship.get('stationRecruitmentGeometry')
    if isinstance(geometry, dict) and isinstance(geometry.get('stations'), list):
        stations = []
        for station in geometry['stations']:
            if not isinstance(station, dict):
                raise ValueError('malformed station observation')
            row = {key: copy.deepcopy(station[key]) for key in STATION_FIELDS
                   if key in station and key not in ('dock_approach', 'crew_board')}
            row['dock_approach'] = select(station.get('dock_approach'),
                ('observed', 'available', 'docks_enabled', 'dock_count', 'port_index',
                 'approach_position', 'port_position', 'light_line_free', 'error'))
            board = station.get('crew_board')
            row['crew_board'] = select(board, ('observed', 'invocation_code', 'error'))
            if isinstance(board, dict) and isinstance(board.get('offers'), list):
                row['crew_board']['offers'] = []
                for offer in board['offers']:
                    if not isinstance(offer, dict):
                        raise ValueError('malformed crew offer')
                    projected = select(offer, ('offer_index', 'profession', 'available'))
                    projected['quote'] = select(offer.get('quote'),
                        ('observed', 'quantity', 'price', 'tax', 'relations_allow', 'error'))
                    row['crew_board']['offers'].append(projected)
            stations.append(row)
        selected['stationRecruitmentGeometry'] = {'observed': geometry.get('observed') is True,
                                                  'stations': stations}
    else:
        selected['stationRecruitmentGeometry'] = {'observed': False}
    return {'schema': 'first_ship_instruments_v1', 'sector': copy.deepcopy(state.get('sector')),
            'ship': selected}
