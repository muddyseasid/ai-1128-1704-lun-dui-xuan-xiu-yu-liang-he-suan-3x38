from collections import Counter

from .contracts import AxleCardFeatureVector, AxleCardFeatureReference
from .scaling import fit_axle_card_scales, axle_card_clip_scaled
from .indicators import DERIVED_SIGNALS, derived_profile
from ..settings import SIGNALS, COHORTS


def fit_axle_card_reference(axle_cards) -> AxleCardFeatureReference:
    rows = tuple(axle_cards)
    if len(rows) < 12:
        raise ValueError('too_few_training_tickets')
    names = tuple(signal[0] for signal in SIGNALS)
    out = (*names, *(f'missing:{name}' for name in names),
           *(item[0] for item in DERIVED_SIGNALS),
           *(f'cohort:{name}' for name in COHORTS))
    return AxleCardFeatureReference(fit_axle_card_scales(rows), dict(Counter(r.wheel_service for r in rows)), out)


def describe_rim_measurement_inputs(axle_card_reference: AxleCardFeatureReference):
    return {
        'cohort_support': axle_card_reference.support,
        'feature_order': axle_card_reference.names,
        'training_bounds': {
            name: {'center': stats.center, 'scale': stats.span, 'p05': stats.lower,
                   'p95': stats.upper, 'nonmissing': stats.nonmissing}
            for (name, *_), stats in zip(SIGNALS, axle_card_reference.axle_card_scales, strict=True)
        },
    }


def encode_axle_card(axle_card_reference: AxleCardFeatureReference, axle_card, replacement=None):
    values = list(axle_card.values)
    if replacement is not None:
        index, value = replacement
        values[index] = value
    normalized = []
    missing = []
    beyond = []
    axle_card_missing_flags = []
    for item, scale, (name, *_) in zip(values, axle_card_reference.axle_card_scales, SIGNALS, strict=True):
        if item is None:
            missing.append(name)
            normalized.append(0.0)
            axle_card_missing_flags.append(1.0)
        else:
            normalized.append(axle_card_clip_scaled(scale.position(item)))
            axle_card_missing_flags.append(0.0)
            if not scale.covers(item):
                beyond.append(name)
    interactions = [trace['feature'] for trace in derived_profile(axle_card_reference.axle_card_scales, values)]
    known = axle_card.wheel_service in axle_card_reference.support
    cohort_encoding = [float(known and axle_card.wheel_service == name) for name in COHORTS]
    return AxleCardFeatureVector(tuple([*normalized, *axle_card_missing_flags, *interactions, *cohort_encoding]), tuple(missing), tuple(beyond), known,
                    axle_card_reference.support.get(axle_card.wheel_service, 0))


def drift_report(rim_measurement_training, active_axle_cards):
    from .drift import population
    return population((pair.axle_card for pair in rim_measurement_training), active_axle_cards)


def dispersion_report(axle_card_population):
    from .dispersion import target_spread
    labels = {pair.axle_card.wheel_service for pair in axle_card_population.rim_measurement_training}
    spread = target_spread(axle_card_population.rim_measurement_training)
    return {'support': len(axle_card_population.rim_measurement_training), 'total_groups': len(labels),
            'groups': {name: {'value': value, 'supported': name in labels} for name, value in sorted(spread.items())}}


def explain_indicators(axle_card_reference, axle_card):
    return derived_profile(axle_card_reference.axle_card_scales, axle_card.values)
