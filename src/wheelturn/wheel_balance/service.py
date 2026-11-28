from collections import defaultdict

from ..axle_pairing.contracts import PairingSheetCapacity
from ..axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
from ..machining_replay.service import review_rim_measurement as make_decision
from ..margin_ridge.service import estimate_axle_card_batch
from .accounting import rim_measurement_observed_risk, balance_pairing_sheet, settle_pairing_sheet
from .contracts import Comparison, Readout


def pairing_sheet_replay_shift(axle_card_observed):
    """镟修日与车轮班组。"""
    wheel_card_edition_stamp = axle_card_observed.measurement_at
    return (wheel_card_edition_stamp.date(), axle_card_observed.wheel_service)


def pairing_sheet_replay_batches(rim_measurement_fit, pairing_check_report, axle_card_history, pairing_sheet_capacity):
    batch = tuple(axle_card_history)
    scores = estimate_axle_card_batch(rim_measurement_fit, [entry.axle_card for entry in batch])
    route_books = {}
    for example, estimate in zip(batch, scores, strict=True):
        route_key = pairing_sheet_replay_shift(example.axle_card)
        route_books.setdefault(route_key, []).append((example, estimate))
    for route in sorted(route_books):
        claims = route_books[route]
        anchor = max(example.axle_card.signed_at for example, _ in claims)
        labels = {example.axle_card.key: example.target for example, _ in claims}
        decisions = [(example.axle_card, estimate, make_decision(example.axle_card, estimate, pairing_check_report))
                     for example, estimate in claims]
        predicted = prepare_pairing_sheet((propose_pairing_sheet_line(entry, decision, anchor) for entry, _, decision in decisions), pairing_sheet_capacity)
        axle_card_reference = prepare_pairing_sheet((propose_pairing_sheet_line(entry, decision, anchor, rim_measurement_observed_risk(estimate.rim_measurement_baseline))
                              for entry, estimate, decision in decisions), pairing_sheet_capacity)
        for schedule in (predicted, axle_card_reference):
            balance_pairing_sheet(schedule, pairing_sheet_capacity)
        yield predicted, axle_card_reference, labels


def _aggregate(readouts):
    axle_card_population = defaultdict(lambda: defaultdict(int))
    for sheet in readouts:
        for group, counters in sheet.per_group.items():
            for name, delta in counters.items():
                axle_card_population[group][name] += delta
    return Readout(sum(sheet.pairing_sheet_selected for sheet in readouts), sum(sheet.exposed for sheet in readouts),
                   sum(sheet.missed for sheet in readouts), sum(sheet.held_exposure for sheet in readouts),
                   round(sum(sheet.value for sheet in readouts), 4), {key: dict(value) for key, value in axle_card_population.items()})


def compare(rim_measurement_fit, pairing_check_report, axle_card_history, pairing_sheet_capacity):
    rim_measurement_model, rim_measurement_baseline, gained, lost = [], [], set(), set()
    for rim_measurement, prior, outcome in pairing_sheet_replay_batches(rim_measurement_fit, pairing_check_report, axle_card_history, pairing_sheet_capacity):
        rim_measurement_model.append(settle_pairing_sheet(rim_measurement, outcome))
        rim_measurement_baseline.append(settle_pairing_sheet(prior, outcome))
        a = {row.propose_pairing_sheet_line.key for row in rim_measurement.pairing_sheet_selected()}
        b = {row.propose_pairing_sheet_line.key for row in prior.pairing_sheet_selected()}
        gained.update(a - b)
        lost.update(b - a)
    return Comparison(_aggregate(rim_measurement_model), _aggregate(rim_measurement_baseline), tuple(sorted(lost)), tuple(sorted(gained)))


def districts(pairing_sheet):
    from .accounting import pairing_sheet_totals
    return pairing_sheet_totals(pairing_sheet)


def pairing_sheet_budget_curve(rim_measurement_fit, pairing_check_report, axle_card_history, maximum=30, step=5):
    if not 0 < maximum <= 150 or step < 1:
        raise ValueError('invalid_curve_range')
    curve = []
    for amount in range(0, maximum + 1, step):
        result = compare(rim_measurement_fit, pairing_check_report, axle_card_history, PairingSheetCapacity(amount, tuple([amount * 3] * 3), 6)).json()
        curve.append({'budget': amount, 'selected': result['model']['selected'], 'exposed': result['model']['exposed'],
                      'missed': result['model']['missed'], 'value': result['model']['value'],
                      'delta': result['delta']})
    return curve


def operations_readout(pairing_sheet, lathe_gauge_outcomes):
    from .audit import pairing_sheet_channel_summary, rim_measurement_exposure_by_group, order_key
    accepted = pairing_sheet.pairing_sheet_selected()
    ordered = sorted(
        (order_key(row.propose_pairing_sheet_line.pairing_sheet_priority, row.propose_pairing_sheet_line.pairing_sheet_hours_left, row.propose_pairing_sheet_line.key) for row in accepted)
    )
    return {'channels': pairing_sheet_channel_summary(pairing_sheet), 'groups': rim_measurement_exposure_by_group(pairing_sheet.rows, lathe_gauge_outcomes),
            'first_scheduled': ordered[0][2] if ordered else None,
            'last_scheduled': ordered[-1][2] if ordered else None}


def pairing_sheet_physical_readout(axle_card, estimate, assignment, axle_card_reference):
    from .physical_cost import pairing_sheet_dispatch_evidence
    centers = tuple(scale.center for scale in axle_card_reference.axle_card_scales)
    return pairing_sheet_dispatch_evidence(axle_card, estimate, assignment.propose_pairing_sheet_line.pairing_sheet_resource_units, centers, assignment.status != 'held')
