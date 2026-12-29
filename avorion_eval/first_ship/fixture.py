"""Strict first-ship start signature, in addition to the legacy world signature."""
import hashlib
import json
from .observation import instruments
from .crew_readiness import assess
from .runtime_fixture import runtime_state


def start_signature(state, sector):
    projected = instruments(state)
    ship = projected['ship']
    if not assess(ship.get('crewReadiness'))['valid']:
        raise ValueError('crew and quarters telemetry required for first-ship fixture')
    account = ship['nativeRecruitmentAccount']
    if account.get('observed') is not True or type(account.get('native_faction_credits')) not in (int, float):
        raise ValueError('native account observation required')
    geometry = ship['stationRecruitmentGeometry']
    if geometry.get('observed') is not True or not geometry.get('stations'):
        raise ValueError('station observations required')
    for station in geometry['stations']:
        if station.get('observed') is not True or station['crew_board'].get('observed') is not True:
            raise ValueError('station geometry and native crew boards required')
    geometry['stations'].sort(key=lambda s: s['station_id'])
    for station in geometry['stations']:
        station['crew_board']['offers'].sort(key=lambda o: o['offer_index'])
    payload = {'world': runtime_state(state, sector), 'first_ship': projected}
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return {'recipe': 'strict_first_ship_start_v1', 'state': payload,
            'sha256': hashlib.sha256(encoded.encode()).hexdigest()}
