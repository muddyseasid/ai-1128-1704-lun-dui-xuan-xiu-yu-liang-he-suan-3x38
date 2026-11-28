from bisect import bisect_right
from math import log

from .scaling import axle_card_percentile
from ..settings import SIGNALS


def axle_card_cutpoints(values):
    valid = [item for item in values if item is not None]
    if not valid:
        return ()
    return tuple(sorted({axle_card_percentile(valid, mark) for mark in (.1, .25, .5, .75, .9)}))


def axle_card_histogram(points, data):
    cells = [0] * (2 + len(points))
    for value in data:
        index = len(cells) - 1 if value is None else bisect_right(points, value)
        cells[index] += 1
    return cells


def axle_card_population_distance(axle_card_reference, active_axle_cards):
    if len(axle_card_reference) != len(active_axle_cards) or not axle_card_reference:
        raise ValueError('incompatible_distribution_buckets')
    if min(axle_card_reference) < 0 or min(active_axle_cards) < 0:
        raise ValueError('negative_bucket_count')
    if not sum(active_axle_cards) or not sum(axle_card_reference):
        return None
    before = sum(axle_card_reference) + .5 * len(axle_card_reference)
    after = sum(active_axle_cards) + .5 * len(active_axle_cards)
    total = 0.0
    for expected, result in zip(axle_card_reference, active_axle_cards, strict=True):
        old_share, new_share = (expected + .5) / before, (result + .5) / after
        total += (new_share - old_share) * log(new_share / old_share)
    return total


def population(rim_measurement_training, active_axle_cards):
    earlier, now = tuple(rim_measurement_training), tuple(active_axle_cards)
    result = []
    for column, descriptor in enumerate(SIGNALS):
        before = [item.values[column] for item in earlier]
        after = [item.values[column] for item in now]
        points = axle_card_cutpoints(before)
        expected = axle_card_histogram(points, before)
        axle_card_observed = axle_card_histogram(points, after)
        psi = axle_card_population_distance(expected, axle_card_observed)
        stable = len(earlier) >= 24 and len(now) >= 12
        result.append({'signal': descriptor[0], 'label': descriptor[1], 'breakpoints': points,
                       'reference': expected, 'current': axle_card_observed, 'psi': round(psi, 5) if psi is not None else None,
                       'state': 'low_support' if not stable else ('review' if psi is not None and psi >= .25 else 'ok'),
                       'missing_then': expected[-1], 'missing_now': axle_card_observed[-1]})
    return result
