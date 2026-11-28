from collections import Counter
from datetime import timedelta

from .contracts import AxleCardWindowedPopulation, AxleCardEvidence, WheelCardEditionWindow
from .vintages import index_axle_cards, axle_card_first_arrival, match_lathe_gauge, lathe_gauge_index, axle_card_available_at
from ..settings import HISTORIC_SNAPSHOT_HOURS


def _phase_slot(axle_card_original, wheel_card_edition_window):
    if axle_card_original.service_window == 'current':
        return 'current', wheel_card_edition_window.wheel_card_edition_frozen_at
    inspected = axle_card_original.measurement_at
    for start, stop, slot in (
        (None, wheel_card_edition_window.rim_measurement_fit_end, 'training'),
        (wheel_card_edition_window.rim_measurement_fit_end, wheel_card_edition_window.pairing_check_holdout_start, 'embargo'),
        (wheel_card_edition_window.pairing_check_holdout_start, wheel_card_edition_window.pairing_check_holdout_end, 'holdout'),
    ):
        if (start is None or start <= inspected) and inspected < stop:
            return slot, stop
    return 'outside_backcheck', None


def _resolve(ledger, wheel_card_edition_window, evidence):
    signed = axle_card_first_arrival(ledger)
    if len({edition.service_window for edition in ledger}) != 1:
        return 'mixed_phase_revision', None
    axle_card_partition, end_of_window = _phase_slot(signed, wheel_card_edition_window)
    if axle_card_partition in ('embargo', 'outside_backcheck'):
        return axle_card_partition, None
    if axle_card_partition == 'current':
        latest = axle_card_available_at(ledger, end_of_window)
        return ('current', latest) if latest is not None else ('future_ticket', None)
    seal = signed.measurement_at + timedelta(hours=HISTORIC_SNAPSHOT_HOURS)
    original = axle_card_available_at(ledger, min(seal, end_of_window))
    if original is None:
        return 'snapshot_absent', None
    lathe_gauge, reason = match_lathe_gauge(original, evidence, end_of_window)
    return (reason, None) if reason else (axle_card_partition, AxleCardEvidence(original, lathe_gauge))


def reconstruct_axle_card_history(axle_cards, lathe_gauges, wheel_card_edition_window: WheelCardEditionWindow):
    cutoff_books = index_axle_cards(axle_cards)
    completed = lathe_gauge_index(lathe_gauges)
    counters = Counter()
    bindings = {stage: [] for stage in ('training', 'holdout', 'current')}
    for axle_card_identity in sorted(cutoff_books):
        section, lathe_gauge_evidence = _resolve(cutoff_books[axle_card_identity], wheel_card_edition_window, completed)
        if lathe_gauge_evidence is None:
            counters[section] += 1
        else:
            bindings[section].append(lathe_gauge_evidence)
    for side in ('training', 'holdout'):
        bindings[side].sort(key=lambda pair: (pair.axle_card.measurement_at, pair.axle_card.key))
    return AxleCardWindowedPopulation(*(tuple(bindings[role]) for role in ('training', 'holdout', 'current')), dict(counters), wheel_card_edition_window)


def trace_wheel_card_edition(axle_card_population: AxleCardWindowedPopulation, key: str):
    for role, items in [('training', axle_card_population.rim_measurement_training), ('holdout', axle_card_population.pairing_check_holdout)]:
        for pair in items:
            if pair.axle_card.key == key:
                return {
                    'role': role, 'revision': pair.axle_card.gauge_revision,
                    'snapshot_received': pair.axle_card.signed_at.isoformat(),
                    'receipt_received': pair.lathe_gauge.signed_at.isoformat(),
                    'known_target': pair.target,
                }
    for item in axle_card_population.active_axle_cards:
        if item.key == key:
            return {'role': 'current', 'revision': item.gauge_revision, 'snapshot_received': item.signed_at.isoformat()}
    return None


def axle_card_offered_versions(axle_card_population, axle_cards, key):
    pairing_sheet_selected = trace_wheel_card_edition(axle_card_population, key)
    events = []
    for row in sorted((r for r in axle_cards if r.key == key), key=lambda item: (item.signed_at, item.gauge_revision)):
        if row.signed_at > axle_card_population.wheel_card_edition_window.wheel_card_edition_frozen_at:
            continue
        events.append({'revision': row.gauge_revision, 'received_at': row.signed_at.isoformat(),
                       'observed_at': row.measurement_at.isoformat(), 'locked': row.axle_lock,
                       'selected': pairing_sheet_selected is not None and pairing_sheet_selected['revision'] == row.gauge_revision})
    return events


def axle_card_dispatch_history(axle_card_population, axle_cards, lathe_shed, limit=18):
    if limit < 1 or limit > 50:
        raise ValueError('invalid_history_limit')
    candidates = sorted((row for row in axle_cards if row.service_window == 'history' and row.lathe_shed == lathe_shed),
                        key=lambda row: row.measurement_at, reverse=True)
    rows = []
    for row in candidates[:limit]:
        known = next((pair for pair in (*axle_card_population.rim_measurement_training, *axle_card_population.pairing_check_holdout) if pair.axle_card.key == row.key), None)
        rows.append({'key': row.key, 'observed_at': row.measurement_at.isoformat(),
                     'revision': row.gauge_revision, 'status': 'matured' if known else 'waiting_evidence',
                     'cohort': row.wheel_service, 'impact': row.workshop_priority})
    return {'area': lathe_shed, 'rows': rows}


def compare_wheel_card_editions(first, second):
    if first.key != second.key:
        raise ValueError('different_work_orders')
    if second.gauge_revision <= first.gauge_revision:
        raise ValueError('revision_not_forward')
    def tracked(ticket):
        return {'area': ticket.lathe_shed, 'cohort': ticket.wheel_service, 'demand': ticket.machining_units, 'impact': ticket.workshop_priority,
                'locked': ticket.axle_lock, 'clearance': ticket.gauge_approved, 'phase': ticket.service_window}
    prior, later = tracked(first), tracked(second)
    differences = [{'field': field, 'before': initial, 'after': later[field]}
                   for field, initial in prior.items() if initial != later[field]]
    if first.values != second.values:
        differences.append({'field': 'readings', 'before': len(first.values), 'after': len(second.values)})
    created, axle_card_received = second.measurement_at - first.measurement_at, second.signed_at - first.signed_at
    return {'key': first.key, 'from': first.gauge_revision, 'to': second.gauge_revision, 'changes': differences,
            'observed_gap_hours': round(created.total_seconds() / 3600, 6),
            'received_gap_hours': round(axle_card_received.total_seconds() / 3600, 6),
            'corrects_after_entry': axle_card_received > created}
