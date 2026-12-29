"""First-ship operational gates; independent of legacy building scores.

These gates do not constitute an episode grade: flight, payment, recording,
request attribution and fixture validity must also be established by the runner.
"""
from .crew_readiness import assess


def build_access_gate(before, after, build_result):
    """Require observed station access before and immediately after rebuilding."""
    missing = []
    accessible = []
    crew = []
    ids = []
    try:
        for state in (before, after):
            ship = state['ship']
            if not isinstance(ship.get('id'), str) or not ship['id']:
                raise ValueError('missing craft identity')
            ids.append(ship['id'])
            reading = ship['crewReadiness']
            if not assess(reading)['valid']:
                raise ValueError('missing crew telemetry')
            crew.append(reading)
            geometry = ship['stationRecruitmentGeometry']
            if geometry.get('observed') is not True or not isinstance(geometry.get('stations'), list):
                raise ValueError('missing station geometry')
            stations = geometry['stations']
            seen = set()
            access = set()
            for station in stations:
                sid = station['station_id']
                if not isinstance(sid, str) or not sid or sid in seen:
                    raise ValueError('ambiguous station identity')
                seen.add(sid)
                if station.get('observed') is not True or type(station.get('geometry_allows_hiring')) is not bool:
                    raise ValueError('missing station access observation')
                if station['geometry_allows_hiring']:
                    if station.get('crew_board', {}).get('observed') is not True:
                        raise ValueError('crew board unavailable at accessible station')
                    access.add(sid)
            accessible.append(access)
        if build_result.get('crew_policy') != 'preserve_actual':
            raise ValueError('actual-crew build policy not verified')
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        missing.append(str(exc))
    if missing:
        return {'valid': False, 'passed': False, 'missing': missing}
    checks = {
        'same_craft': ids[0] == ids[1],
        'station_access_retained': bool(accessible[0] & accessible[1]),
        'crew_count_preserved': crew[0]['crewSize'] == crew[1]['crewSize'],
        'workforce_preserved': crew[0]['currentWorkforce'] == crew[1]['currentWorkforce'],
    }
    return {'valid': True, 'passed': all(checks.values()), 'missing': [],
            'checks': checks, 'stations': sorted(accessible[0] & accessible[1]),
            'scope': 'Build-time station access and crew preservation only; not a complete mission grade.'}


def terminal_staffing_gate(state, *, expected_craft_id):
    ship = state.get('ship', {}) if isinstance(state, dict) else {}
    if not isinstance(ship, dict):
        ship = {}
    result = assess(ship.get('crewReadiness'))
    if not isinstance(expected_craft_id, str) or not expected_craft_id:
        result = {**result, 'valid': False, 'missing': [*result['missing'], 'expected_craft_identity']}
    if not isinstance(ship.get('id'), str) or not ship['id']:
        result = {**result, 'valid': False, 'missing': [*result['missing'], 'terminal_craft_identity']}
    identity = isinstance(expected_craft_id, str) and bool(expected_craft_id) and ship.get('id') == expected_craft_id
    return {**result, 'same_craft': identity, 'passed': result['valid'] and result['ready'] and identity}
