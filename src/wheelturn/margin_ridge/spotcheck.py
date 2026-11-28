from collections import defaultdict
from math import fsum

from .service import estimate_axle_card_batch


def group_effect(rim_measurement_fit, axle_cards, chosen):
    rows = tuple(axle_cards)
    if len(rows) < 4:
        raise ValueError('too_few_spot_rows')
    estimates = estimate_axle_card_batch(rim_measurement_fit, (row for row in rows))
    buckets = defaultdict(list)
    for row, estimate in zip(rows, estimates, strict=True):
        buckets[row.wheel_service].append(estimate.value - estimate.rim_measurement_baseline)
    result = []
    for wheel_service in sorted(buckets):
        values = buckets[wheel_service]
        result.append({'cohort': wheel_service, 'rows': len(values), 'mean_shift': round(fsum(values) / len(values), 5)})
    ordered = {entry['cohort']: entry for entry in result}
    if chosen not in ordered:
        raise ValueError('unknown_spot_group')
    return {'chosen': chosen, 'groups': result, 'completed': ordered[chosen]['rows'] >= 2}
