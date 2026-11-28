from collections import defaultdict
from math import fsum


def pairing_sheet_channel_summary(pairing_sheet):
    opening = pairing_sheet.pairing_sheet_unused_channels
    if len(opening) != 3:
        raise ValueError('unexpected_channel_count')
    accepted = pairing_sheet.pairing_sheet_selected()
    used = [sum(row.propose_pairing_sheet_line.pairing_sheet_resource_units[index] for row in accepted) for index in range(3)]
    result = []
    for index, name in enumerate(('primary', 'secondary', 'transport')):
        left = opening[index]
        result.append({'channel': name, 'used': used[index], 'reserved': pairing_sheet.pairing_sheet_protected_units[index],
                       'remaining': left, 'opening': used[index] + left + pairing_sheet.pairing_sheet_protected_units[index]})
    return result


def order_key(pairing_sheet_priority, hours, key):
    if hours < 0:
        raise ValueError('negative_dispatch_window')
    return (-pairing_sheet_priority, hours, key)


def rim_measurement_exposure_by_group(rows, lathe_gauge_outcomes):
    groups = defaultdict(list)
    for row in rows:
        if row.propose_pairing_sheet_line.key not in lathe_gauge_outcomes:
            raise ValueError('outcome_not_matched')
        groups[row.propose_pairing_sheet_line.wheel_service].append((row.status, lathe_gauge_outcomes[row.propose_pairing_sheet_line.key], row.propose_pairing_sheet_line.workshop_priority))
    result = {}
    for name, values in groups.items():
        total = len(values)
        accepted = sum(status == 'scheduled' for status, _, _ in values)
        weighted = fsum(risk * workshop_priority for status, risk, workshop_priority in values if status == 'scheduled')
        result[name] = {'orders': total, 'accepted': accepted,
                        'share': round(accepted / total, 5),
                        'weighted_risk': round(weighted, 3)}
    return result


def decision_lag(first_available, released_at):
    if released_at < first_available:
        raise ValueError('release_before_availability')
    return round((released_at - first_available).total_seconds() / 3600, 4)
