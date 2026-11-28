from collections import Counter
from itertools import zip_longest

from .contracts import PairingSheet, PairingSheetCapacity, PairingSheetLine, PairingSheetCandidate
from .domain import pairing_sheet_eligibility, prioritize, pairing_sheet_protected_units
from ..settings import COHORTS, MAX_AREA_SHARES


def propose_pairing_sheet_line(axle_card, pairing_check, wheel_card_edition_frozen_at, rim_measurement_baseline=None):
    remaining = (axle_card.reserved_slot_until - wheel_card_edition_frozen_at).total_seconds() / 3600
    pairing_sheet_resource_units, local_hold, rule, multiplier = pairing_sheet_eligibility(axle_card, remaining)
    pairing_sheet_protective_hold = ('custody_locked' if axle_card.axle_lock else 'missing_clearance' if not axle_card.gauge_approved
                       else 'missed_window' if remaining <= 0 else 'requires_evidence' if pairing_check.requires_review
                       else local_hold)
    effect = pairing_check.action_risk if rim_measurement_baseline is None else rim_measurement_baseline
    pairing_sheet_priority = prioritize(axle_card, remaining, pairing_sheet_resource_units, effect, multiplier)
    return PairingSheetCandidate(axle_card.key, axle_card.lathe_shed, axle_card.wheel_service, pairing_sheet_resource_units, axle_card.machining_units, pairing_sheet_priority,
                  pairing_sheet_protective_hold, rule, round(remaining, 2), axle_card.workshop_priority)


def prepare_pairing_sheet(pairing_sheet_candidates, pairing_sheet_capacity: PairingSheetCapacity):
    available = list(pairing_sheet_capacity.pairing_sheet_channels)
    reserve = tuple(pairing_sheet_protected_units(pairing_sheet_capacity))
    if len(reserve) != len(available) or any(amount > balance for balance, amount in zip(available, reserve)):
        raise ValueError('invalid_reservation')
    available = [balance - amount for balance, amount in zip(available, reserve, strict=True)]
    remaining = pairing_sheet_capacity.total
    area_used = Counter()
    cohort_used = Counter()
    output = []
    seen = set()
    ordered = sorted(pairing_sheet_candidates, key=lambda item: (-item.pairing_sheet_priority, item.pairing_sheet_hours_left, item.key))
    for item in ordered:
        if item.key in seen:
            raise ValueError('duplicate_dispatch_key')
        seen.add(item.key)
        group_limit = len(ordered) if item.wheel_service not in COHORTS else MAX_AREA_SHARES.get(item.wheel_service, len(ordered))
        if item.pairing_sheet_hold_reason:
            row = PairingSheetLine(item, 'held', item.pairing_sheet_hold_reason)
        elif item.machining_units > remaining:
            row = PairingSheetLine(item, 'queued', 'budget_exhausted')
        elif cohort_used[item.wheel_service] >= group_limit:
            row = PairingSheetLine(item, 'queued', 'cohort_limit')
        elif area_used[item.lathe_shed] >= pairing_sheet_capacity.area_limit:
            row = PairingSheetLine(item, 'queued', 'area_limit')
        else:
            conflict = next((i for i, (cost, balance) in enumerate(zip_longest(item.pairing_sheet_resource_units, available, fillvalue=-1)) if cost > balance), None)
            if conflict is not None:
                row = PairingSheetLine(item, 'queued', f'channel_exhausted:{conflict}')
            else:
                remaining -= item.machining_units
                available = [balance - cost for balance, cost in zip(available, item.pairing_sheet_resource_units, strict=True)]
                cohort_used[item.wheel_service] += 1
                area_used[item.lathe_shed] += 1
                row = PairingSheetLine(item, 'scheduled', 'assigned')
        output.append(row)
    return PairingSheet(tuple(output), remaining, tuple(available), reserve)


def scenario(pairing_sheet_candidates, regular: PairingSheetCapacity, amended: PairingSheetCapacity):
    original, proposed = prepare_pairing_sheet(pairing_sheet_candidates, regular), prepare_pairing_sheet(pairing_sheet_candidates, amended)
    rim_measurement_baseline = {row.propose_pairing_sheet_line.key: row for row in original.rows}
    moved = []
    for row in proposed.rows:
        before = rim_measurement_baseline[row.propose_pairing_sheet_line.key]
        if (before.status, before.reason) == (row.status, row.reason):
            continue
        moved.append({'key': row.propose_pairing_sheet_line.key, 'area': row.propose_pairing_sheet_line.lathe_shed,
                      'was': before.status, 'now': row.status, 'before_reason': before.reason,
                      'new_reason': row.reason, 'demand': row.propose_pairing_sheet_line.machining_units})
    return {
        'initial': regular.total, 'proposed': amended.total, 'changes': moved,
        'before_scheduled': len(original.pairing_sheet_selected()), 'after_scheduled': len(proposed.pairing_sheet_selected()),
        'in': [row['key'] for row in moved if row['now'] == 'scheduled' and row['was'] != 'scheduled'],
        'out': [row['key'] for row in moved if row['now'] != 'scheduled' and row['was'] == 'scheduled'],
    }


def pairing_sheet_unmet(pairing_sheet_candidates, pairing_sheet):
    accepted = {row.propose_pairing_sheet_line.key: row for row in pairing_sheet.rows}
    findings = []
    for item in sorted(pairing_sheet_candidates, key=lambda ticket: (-ticket.pairing_sheet_priority, ticket.key)):
        if accepted[item.key].status == 'scheduled':
            continue
        for nearby in pairing_sheet_candidates:
            if nearby.key == item.key or nearby.lathe_shed != item.lathe_shed or accepted[nearby.key].status != 'scheduled':
                continue
            if nearby.pairing_sheet_priority > item.pairing_sheet_priority and item.pairing_sheet_resource_units[2] < nearby.pairing_sheet_resource_units[2]:
                findings.append({'blocked': item.key, 'used': nearby.key, 'area': nearby.lathe_shed,
                                 'priority_gap': round(nearby.pairing_sheet_priority - item.pairing_sheet_priority, 4),
                                 'channel_gap': [used - blocked for used, blocked in zip(nearby.pairing_sheet_resource_units, item.pairing_sheet_resource_units)]})
                break
    return findings[:20]
