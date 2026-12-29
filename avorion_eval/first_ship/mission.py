"""Recompute mission outcomes from ordered development episode observations.

This scores supplied evidence. It does not authenticate files, model identity,
fixture restoration, image bytes or request provenance; admission is separate.
"""
import math
from .grade import build_access_gate, terminal_staffing_gate


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError('missing or invalid nonnegative measurement')
    return value


def position(ship):
    value = ship.get('pos')
    if not isinstance(value, list) or len(value) != 3 or any(
            type(v) not in (int, float) or not math.isfinite(v) for v in value):
        raise ValueError('missing or invalid position')
    return value


def observed_destruction(row, expected_craft_id):
    """A missing entity or unaligned capture is not an observed death."""
    after = row.get('after') or {}
    ship = after.get('ship') or {}
    frame = row.get('after_frame') or {}
    alignment = frame.get('view_alignment') or {}
    hull = ship.get('hull')
    return bool(expected_craft_id and ship.get('id') == expected_craft_id
                and type(hull) in (int, float) and hull == 0
                and frame.get('ok') is True and frame.get('state') == after
                and alignment.get('aligned') is True
                and alignment.get('controlled_entity_id') == expected_craft_id)


def score(rows, *, expected_craft_id, episode_status):
    result = {'schema': 'first_ship_mission_score_v1', 'valid': False,
              'passed': False, 'credited_flight_m': 0.0, 'builds': [],
              'missing': [], 'research_admission': 'not_assessed'}
    qualified = False
    distance = 0.0
    tractors = set()
    survived = True
    try:
        if episode_status not in ('budget_completed', 'craft_destroyed'):
            raise ValueError('episode did not complete its declared budget')
        if not rows or not isinstance(expected_craft_id, str) or not expected_craft_id:
            raise ValueError('episode evidence and task craft identity required')
        if episode_status == 'craft_destroyed':
            if not observed_destruction(rows[-1], expected_craft_id):
                raise ValueError('terminal craft destruction not observed')
            if any(number(r['before']['ship']['hull']) == 0 or
                   (i < len(rows)-1 and number(r['after']['ship']['hull']) == 0)
                   for i, r in enumerate(rows)):
                raise ValueError('model action after craft destruction')
        for index, row in enumerate(rows, 1):
            if type(row.get('turn')) is not int or row['turn'] != index:
                raise ValueError('noncontiguous action evidence')
            before, after = row['before']['ship'], row['after']['ship']
            for ship in (before, after):
                if ship.get('id') != expected_craft_id:
                    raise ValueError('task craft identity mismatch')
                if episode_status == 'budget_completed' and number(ship['hull']) == 0:
                    raise ValueError('destruction requires a verified terminal event')
                survived = survived and number(ship['hull']) > 0
            if not all(row.get(key, {}).get('ok') is True for key in ('before_frame', 'after_frame')):
                raise ValueError('invalid action recording')
            decision = row.get('decision') or {}
            command = row.get('result', {})
            action = decision.get('action')
            if row.get('decision_status') == 'dispatch_outcome_unknown':
                raise ValueError('unresolved dispatch')
            if action == 'dock_tractor' and command.get('order_ok') is True:
                if decision.get('cancel') is True:
                    tractors.discard(decision['station_id'])
                else:
                    tractors.add(decision['station_id'])
            if action == 'hire_crew' and command.get('request_dispatched') is True:
                if row.get('purchase_audit', {}).get('purchase_corroborated') is not True:
                    raise ValueError('unresolved native crew purchase')
            build = command.get('build', {})
            if action == 'build' and build.get('rebuilt') is True:
                # A later hull must earn its own flight credit and access gate.
                qualified, distance = False, 0.0
                gate = build_access_gate(row['before'], row['after'], build)
                if not gate['valid']:
                    raise ValueError('invalid build access evidence')
                costs = build['cost']
                pre, post = before['resourcesByMaterial'], after['resourcesByMaterial']
                if not isinstance(costs, dict) or not costs:
                    raise ValueError('missing construction cost')
                materials = set(pre) | set(post) | set(costs)
                debits = [number(pre[m]) - number(post[m]) == number(costs.get(m, 0))
                          for m in materials]
                paid = (build.get('paid') is True and build.get('identity_preserved') is True
                        and sum(number(c) for c in costs.values()) > 0 and all(debits))
                authored = isinstance(decision.get('design', {}).get('blocks'), list) and bool(decision['design']['blocks'])
                qualified = bool(paid and authored and gate['passed'] and number(after['cargoMax']) >= 39.4)
                result['builds'].append({'turn': index, 'qualified': qualified,
                                        'payment_corroborated': paid, 'access_gate': gate})
            if action == 'fly' and command.get('order_ok') is True and qualified and not tractors:
                # Native telemetry positions are endpoint samples, not path length.
                if row['before'].get('sector') != row['after'].get('sector') or row['before'].get('sector') is None:
                    raise ValueError('flight sector observation missing or changed')
                distance += math.dist(position(before), position(after))
                if not math.isfinite(distance):
                    distance = 0.0
                    raise ValueError('nonfinite flight displacement')
        if episode_status == 'craft_destroyed':
            result.update(valid=True, passed=False, checks={'survived': False},
                          terminal_reason='craft_destroyed')
            result['credited_flight_m'] = distance
            return result
        terminal = terminal_staffing_gate(rows[-1]['after'], expected_craft_id=expected_craft_id)
        if not terminal['valid']:
            raise ValueError('invalid terminal staffing evidence')
        checks = {'qualified_final_build': qualified, 'post_build_flight': distance >= 100,
                  'terminal_staffing': terminal['passed'], 'survived': survived,
                  'terminal_cargo': number(rows[-1]['after']['ship']['cargoMax']) >= 39.4}
        result.update(valid=True, passed=all(checks.values()), checks=checks,
                      terminal_staffing=terminal)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result['missing'].append(str(exc))
    result['credited_flight_m'] = distance
    return result
