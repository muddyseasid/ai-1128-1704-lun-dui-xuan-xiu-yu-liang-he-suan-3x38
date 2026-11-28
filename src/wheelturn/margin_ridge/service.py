from collections import defaultdict
from math import isfinite
from statistics import fmean, median

import numpy as np

from ..turning_signals.service import encode_axle_card, fit_axle_card_reference
from ..settings import CLASSIFIER, SIGNALS, TARGET_MAX
from .contracts import RimMeasurementFit, RimMeasurement
from .estimator import fit_rim_measurement_estimator


def historical_reference(lathe_gauge_outcomes):
    return median(lathe_gauge_outcomes)


def fit(axle_card_history):
    pairs = tuple(axle_card_history)
    if len(pairs) < 24:
        raise ValueError('insufficient_fit_history')
    axle_card_reference = fit_axle_card_reference(pair.axle_card for pair in pairs)
    lathe_gauge_outcomes = [pair.target for pair in pairs]
    if CLASSIFIER and len(set(lathe_gauge_outcomes)) < 2:
        raise ValueError('single_class_history')
    if not all(isfinite(value) and 0 <= value <= TARGET_MAX for value in lathe_gauge_outcomes):
        raise ValueError('outcome_outside_target')
    pooled = historical_reference(lathe_gauge_outcomes)
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[pair.axle_card.wheel_service].append(pair.target)
    baselines = {group: (historical_reference(values) * len(values) + 6 * pooled) / (len(values) + 6)
                 for group, values in grouped.items()}
    matrix = np.asarray([encode_axle_card(axle_card_reference, pair.axle_card).vector for pair in pairs], dtype=float)
    rim_measurement_model = fit_rim_measurement_estimator(matrix, np.asarray(lathe_gauge_outcomes))
    return RimMeasurementFit(rim_measurement_model, axle_card_reference, pooled, baselines, len(pairs))


def bulk(rim_measurement_fit, entries):
    array = np.asarray(entries, dtype=float)
    rim_measurement = rim_measurement_fit.rim_measurement_estimator.predict_proba(array)[:, 1] if CLASSIFIER else rim_measurement_fit.rim_measurement_estimator.predict(array)
    return np.clip(rim_measurement, 0, TARGET_MAX).tolist()


def estimate_axle_card(rim_measurement_fit, axle_card, attribution=False):
    actual = encode_axle_card(rim_measurement_fit.axle_card_reference, axle_card)
    variants = [actual.vector]
    if attribution:
        for index, scale in enumerate(rim_measurement_fit.axle_card_reference.axle_card_scales):
            variants.append(encode_axle_card(rim_measurement_fit.axle_card_reference, axle_card, (index, scale.center)).vector)
    predicted, *counterfactual = bulk(rim_measurement_fit, variants)
    if not isfinite(predicted):
        raise ValueError('nonfinite_prediction')
    differences = [(signal[1], predicted - result) for signal, result in zip(SIGNALS, counterfactual)]
    ordered = tuple(sorted(differences, key=lambda item: (-abs(item[1]), item[0])))
    return RimMeasurement(axle_card.key, predicted, rim_measurement_fit.baseline_for(axle_card.wheel_service), actual, ordered)


def estimate_axle_card_batch(rim_measurement_fit, axle_cards):
    rows = tuple(axle_cards)
    if not rows:
        return ()
    encodings = [encode_axle_card(rim_measurement_fit.axle_card_reference, axle_card) for axle_card in rows]
    values = bulk(rim_measurement_fit, [item.vector for item in encodings])
    return tuple(RimMeasurement(row.key, value, rim_measurement_fit.baseline_for(row.wheel_service), axle_card_vector, ())
                 for row, value, axle_card_vector in zip(rows, values, encodings, strict=True))


def rim_measurement_sensitivity(rim_measurement_fit, axle_card, fractions=(.1, .25)):
    from .sensitivity import signed_perturbations, summarize_perturbation
    base = estimate_axle_card(rim_measurement_fit, axle_card).value
    result = []
    for field, axle_card_observed, raw_probes, probes in signed_perturbations(axle_card, rim_measurement_fit.axle_card_reference, fractions):
        variations = estimate_axle_card_batch(rim_measurement_fit, probes)
        result.append({'signal': field, **summarize_perturbation(base, variations, raw_probes, fractions, axle_card_observed)})
    return {'key': axle_card.key, 'base': base, 'signals': result}


def spot_effect(rim_measurement_fit, axle_cards, chosen):
    from .spotcheck import group_effect
    return group_effect(rim_measurement_fit, axle_cards, chosen)


def worst_cases(rim_measurement_fit, pairing_check_holdout, limit=6):
    if not 1 <= limit <= 20:
        raise ValueError('invalid_failure_limit')
    rows = []
    for pair in pairing_check_holdout:
        result = estimate_axle_card(rim_measurement_fit, pair.axle_card)
        error = abs(result.value - pair.target)
        rim_measurement_baseline = abs(result.rim_measurement_baseline - pair.target)
        if error > rim_measurement_baseline:
            rows.append({'key': pair.axle_card.key, 'cohort': pair.axle_card.wheel_service,
                         'estimate': round(result.value, 3), 'baseline': round(result.rim_measurement_baseline, 3),
                         'residual': round(result.value - pair.target, 3), 'miss': round(error, 3)})
    return sorted(rows, key=lambda row: (-row['miss'], row['key']))[:limit]
