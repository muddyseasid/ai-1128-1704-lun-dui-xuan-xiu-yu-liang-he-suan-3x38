from collections import defaultdict

from ..margin_ridge.service import estimate_axle_card_batch
from ..settings import COHORTS, TARGET_MAX, MIN_GROUP, CLASSIFIER
from .contracts import PairingCheckReport, PairingCheck
from .validation import rim_measurement_calibration_bins, rim_measurement_metric_name, summarize


def replay_pairing_sheet(rim_measurement_fit, pairing_check_holdout):
    estimates = estimate_axle_card_batch(rim_measurement_fit, (example.axle_card for example in pairing_check_holdout))
    all_pairs = []
    groups = defaultdict(list)
    for example, rim_measurement in zip(pairing_check_holdout, estimates, strict=True):
        actual_estimate = (example.target, rim_measurement)
        all_pairs.append(actual_estimate)
        groups[example.axle_card.wheel_service].append(actual_estimate)
    combined = summarize(all_pairs)
    acceptable = combined.count >= 16 and combined.rim_measurement_error <= combined.rim_measurement_baseline_error * 1.05
    reason = ('backcheck_ok' if acceptable else 'holdout_too_small' if combined.count < 16
              else 'baseline_better')
    if acceptable and CLASSIFIER and len({actual for actual, _ in all_pairs}) < 2:
        acceptable, reason = False, 'holdout_single_class'
    return PairingCheckReport(combined, {group: summarize(groups[group]) for group in COHORTS},
                     rim_measurement_calibration_bins(all_pairs), acceptable, reason, rim_measurement_metric_name())


def review_rim_measurement(axle_card, rim_measurement, pairing_check_report):
    evidence = rim_measurement.feature_evidence
    group = pairing_check_report.groups.get(axle_card.wheel_service)
    reason = None
    requires_review = False
    if not evidence.rim_measurement_known_group or evidence.rim_measurement_group_support < MIN_GROUP:
        reason, requires_review = 'unknown_or_sparse_cohort', True
    elif len(evidence.missing) >= 2:
        reason, requires_review = 'insufficient_readings', True
    elif len(evidence.rim_measurement_out_of_reference) >= 2:
        reason, requires_review = 'outlying_signals', True
    elif not pairing_check_report.usable:
        reason = pairing_check_report.reason
    elif group.count >= MIN_GROUP and group.rim_measurement_error > group.rim_measurement_baseline_error * 1.25:
        reason = 'local_baseline_better'
    chosen = rim_measurement.rim_measurement_baseline if reason else rim_measurement.value
    band = group.rim_measurement_error_width if group and group.count >= MIN_GROUP else pairing_check_report.overall.rim_measurement_error_width
    width = band if band is not None else TARGET_MAX
    lower, upper = max(0.0, chosen - width), min(TARGET_MAX, chosen + width)
    # Low remaining removal margin is adverse. Width is carried forward
    # from the holdout, with no use of a live measurement as its own label.
    rim_measurement_exposure = TARGET_MAX - lower
    return PairingCheck(chosen, lower, upper, reason, requires_review, rim_measurement_exposure)


def pairing_check_register(axle_cards, rim_measurements, pairing_check_report):
    result = defaultdict(lambda: {'tickets': 0, 'manual': 0, 'fallback': 0, 'flags': {}})
    for row in axle_cards:
        decision = review_rim_measurement(row, rim_measurements[row.key], pairing_check_report)
        group = result[row.wheel_service]
        group['tickets'] += 1
        if decision.requires_review:
            group['manual'] += 1
        if decision.fallback is not None:
            group['fallback'] += 1
            group['flags'][decision.fallback] = group['flags'].get(decision.fallback, 0) + 1
    return dict(result)


def lathe_certificate_eligibility(pairing_check_report):
    reasons = []
    if not pairing_check_report.usable:
        reasons.append(pairing_check_report.reason)
    if pairing_check_report.overall.count < 16:
        reasons.append('holdout_under_sixteen')
    if pairing_check_report.overall.rim_measurement_error > pairing_check_report.overall.rim_measurement_baseline_error:
        reasons.append('model_worse_than_historical_baseline')
    if any(group.count < MIN_GROUP for group in pairing_check_report.groups.values()):
        reasons.append('cohort_support_incomplete')
    return {'blocked': bool(reasons), 'reasons': reasons, 'metric': pairing_check_report.metric,
            'count': pairing_check_report.overall.count, 'model_loss': pairing_check_report.overall.rim_measurement_error,
            'baseline_loss': pairing_check_report.overall.rim_measurement_baseline_error}
