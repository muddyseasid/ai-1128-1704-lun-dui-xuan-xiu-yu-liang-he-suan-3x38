from collections import Counter
from math import fsum

from ..settings import HIGH_FIRST, TARGET_MAX, EXPOSURE_LIMIT
from .contracts import Readout


def rim_measurement_observed_risk(value):
    return value if HIGH_FIRST else TARGET_MAX - value


def balance_pairing_sheet(pairing_sheet, pairing_sheet_capacity):
    legal = ('scheduled', 'held', 'queued')
    quantities = dict.fromkeys(legal, 0)
    assigned = []
    for line in pairing_sheet.rows:
        if line.status not in quantities:
            raise ValueError('invalid_decision_status')
        quantities[line.status] += 1
        if line.status == 'scheduled':
            assigned.append(line.propose_pairing_sheet_line)
    spent = sum(item.machining_units for item in assigned)
    unused = pairing_sheet.remaining
    if unused < 0 or unused + spent != pairing_sheet_capacity.total:
        raise ValueError('dispatch_capacity_mismatch')
    used = [0] * len(pairing_sheet_capacity.pairing_sheet_channels)
    places = Counter()
    for item in assigned:
        places[item.lathe_shed] += 1
        used = [left + right for left, right in zip(used, item.pairing_sheet_resource_units, strict=True)]
    remainder = pairing_sheet.pairing_sheet_unused_channels
    protected = pairing_sheet.pairing_sheet_protected_units
    for offset, (ending, debit, hold, opening) in enumerate(zip(remainder, used, protected, pairing_sheet_capacity.pairing_sheet_channels, strict=True)):
        if ending < 0 or ending + debit + hold != opening:
            raise ValueError(f'channel_balance_mismatch:{offset}')
    if max(places.values(), default=0) > pairing_sheet_capacity.area_limit:
        raise ValueError('area_cap_mismatch')
    return {'counts': quantities, 'capacity': pairing_sheet_capacity.total, 'spent': spent, 'unused': unused,
            'channels_used': tuple(used), 'channels_remaining': remainder, 'reserved': protected, 'opening': pairing_sheet_capacity.pairing_sheet_channels}


def settle_pairing_sheet(schedule, lathe_gauge_outcomes):
    groups = {}
    matched = []
    for verdict in schedule.rows:
        note = verdict.propose_pairing_sheet_line
        if note.key not in lathe_gauge_outcomes:
            raise ValueError('outcome_not_matched')
        group = groups.setdefault(note.wheel_service, {'observed': 0, 'high_risk': 0, 'caught': 0})
        group['observed'] += 1
        outcome = rim_measurement_observed_risk(lathe_gauge_outcomes[note.key])
        if outcome >= EXPOSURE_LIMIT:
            group['high_risk'] += 1
            group['caught'] += verdict.status == 'scheduled'
            matched.append((verdict.status, outcome * note.workshop_priority))
    unserved = sum(state in ('queued', 'held') for state, _ in matched)
    protected = sum(state == 'held' for state, _ in matched)
    pairing_sheet_desk = fsum(value for state, value in matched if state == 'scheduled')
    return Readout(len(schedule.pairing_sheet_selected()), len(matched), unserved, protected, round(pairing_sheet_desk, 4), groups)


def pairing_sheet_totals(pairing_sheet):
    districts = {}
    for row in pairing_sheet.rows:
        ticket = row.propose_pairing_sheet_line
        item = districts.setdefault(ticket.lathe_shed, {'scheduled': 0, 'held': 0, 'queued': 0, 'unserved_priority': 0.0,
                                                 'spent': 0, 'channel_use': [0] * len(ticket.pairing_sheet_resource_units)})
        item[row.status] += 1
        if row.status == 'scheduled':
            item['spent'] += ticket.machining_units
            for index, cost in enumerate(ticket.pairing_sheet_resource_units):
                item['channel_use'][index] += cost
        elif row.status == 'queued':
            item['unserved_priority'] += ticket.pairing_sheet_priority
    for item in districts.values():
        item['unserved_priority'] = round(item['unserved_priority'], 4)
    return dict(sorted(districts.items()))
