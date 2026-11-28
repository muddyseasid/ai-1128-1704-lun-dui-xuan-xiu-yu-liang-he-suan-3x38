from ..settings import SIGNALS


def physical_projection(axle_card, rim_measurement, pairing_sheet_channels, centers=(26.5, 1.0, 47.0)):
    axle_cards = tuple(value if value is not None else fallback for value, fallback in zip(axle_card.values, centers, strict=True))
    flange, runout, service_km = axle_cards
    rechecked_flange = max(0, flange - 1.5 * runout)
    reserve_for_wear = min(1.5, service_km / 70)
    proposed_cut = max(0, min(rim_measurement - reserve_for_wear, rechecked_flange - 19))
    return {'minimum_flange_mm': 19, 'rechecked_flange_mm': rechecked_flange,
            'permitted_cut_mm': proposed_cut, 'axle_pair_slots': pairing_sheet_channels[1]}


def pairing_sheet_dispatch_evidence(axle_card, rim_measurement, assigned, centers, enabled=True):
    """Return the native proof attached to a decision and its immutable release."""
    substituted = tuple(spec[1] for value, spec in zip(axle_card.values, SIGNALS, strict=True) if value is None)
    if not enabled:
        physical = {}
    else:
        physical = physical_projection(axle_card, rim_measurement, assigned, centers)
    return {'name': '同轴镟修设计余量', 'unit': '毫米', 'missing_inputs': substituted,
             'quantities': {metric: round(quantity, 4) for metric, quantity in physical.items()}}
