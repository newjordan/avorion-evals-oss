"""Bounded action feedback shared by both first-ship interfaces.

Only operational command outcomes are exposed. Evaluator gates, raw world
scans, recording paths and backend metadata are never copied into the prompt.
"""
from .observation import select


def feedback(row):
    decision = row.get('decision')
    result = row.get('result', {})
    value = {'turn': row['turn'],
             'action': decision.get('action') if isinstance(decision, dict) else None,
             'decision_status': row.get('decision_status', 'dispatched')}
    if isinstance(decision, dict):
        value['arguments'] = select(decision,
            ('target', 'station_id', 'port_index', 'cancel', 'offer_index', 'quantity'))
    if row.get('decision_status') == 'illegal_action':
        value['error'] = str(row.get('error', 'action rejected'))[:1000]
    value['result'] = select(result, ('ok', 'order_ok', 'order_error', 'in_light_area',
                                      'request_dispatched', 'error'))
    if isinstance(result.get('build'), dict):
        value['result']['build'] = select(result['build'],
            ('paid', 'rebuilt', 'identity_preserved', 'crew_policy', 'blocks', 'cost'))
    if isinstance(result.get('hiring_preflight'), dict):
        value['result']['hiring_preflight'] = select(result['hiring_preflight'],
            ('quantity', 'native_cost', 'can_pay', 'can_add_crew',
             'relations_allow', 'geometry_allows_hiring'))
    # Corroboration describes an observed transaction, not a readiness score.
    audit = row.get('purchase_audit')
    if isinstance(audit, dict):
        value['purchase_corroborated'] = audit.get('purchase_corroborated') is True
    return value
