from bisect import bisect_right
from math import ceil
from statistics import fmean

from ..settings import CLASSIFIER, QUANTILE, TARGET_MAX
from .contracts import Metrics


def loss(actual, rim_measurement):
    difference = actual - rim_measurement
    if CLASSIFIER:
        return difference ** 2
    if QUANTILE is not None:
        return max(difference * QUANTILE, difference * (QUANTILE - 1))
    return abs(difference)


def rim_measurement_metric_name():
    return 'Brier' if CLASSIFIER else ('Pinball p85' if QUANTILE else 'MAE')


def rim_measurement_error_band(rim_measurement_residuals, coverage=.9):
    if not rim_measurement_residuals:
        return None
    ordered = sorted(rim_measurement_residuals)
    rank = min(len(ordered), ceil((len(ordered) + 1) * coverage))
    return ordered[max(0, rank - 1)]


def summarize(scored):
    data = list(scored)
    count = len(data)
    if not count:
        return Metrics(0, None, None, None, None)
    target, rim_measurement = zip(*data, strict=True)
    values = [item.value for item in rim_measurement]
    baseline_series = [item.rim_measurement_baseline for item in rim_measurement]
    rim_measurement_error = fmean(map(loss, target, values))
    historical_loss = fmean(map(loss, target, baseline_series))
    rim_measurement_residuals = [modelled - expected for modelled, expected in zip(values, target, strict=True)]
    return Metrics(count, rim_measurement_error, historical_loss, fmean(rim_measurement_residuals), rim_measurement_error_band([abs(e) for e in rim_measurement_residuals]))


def rim_measurement_calibration_bins(pairs):
    breakpoints = [TARGET_MAX * level / 5 for level in range(6)]
    predicted_sum, realised_sum, counts = [0.0] * 5, [0.0] * 5, [0] * 5
    for target, result in pairs:
        index = min(4, bisect_right(breakpoints, result.value) - 1)
        counts[index] += 1
        predicted_sum[index] += result.value
        realised_sum[index] += target
    result = []
    for index, support in enumerate(counts):
        result.append({'low': breakpoints[index], 'high': breakpoints[index + 1], 'size': support,
                       'observed': realised_sum[index] / support if support else None,
                       'predicted': predicted_sum[index] / support if support else None})
    return tuple(result)
