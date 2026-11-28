from dataclasses import replace

import pytest

from wheelturn.margin_ridge.service import estimate_axle_card
from wheelturn.machining_replay.service import replay_pairing_sheet, review_rim_measurement
from wheelturn.machining_replay.validation import rim_measurement_calibration_bins, rim_measurement_error_band, loss
from wheelturn.settings import CLASSIFIER, QUANTILE, TARGET_MAX


def test_trap_44_empty_reliability_bins_have_no_fake_zero(pairing_sheet_desk):
    # TRAP-44
    calibration = rim_measurement_calibration_bins([])
    assert len(calibration) == 5
    assert all(item['size'] == 0 for item in calibration)
    assert all(item['predicted'] is None and item['observed'] is None for item in calibration)
    assert sum(item['size'] for item in pairing_sheet_desk.pairing_check_report.reliability) == len(pairing_sheet_desk.axle_card_population.pairing_check_holdout)


def test_sample_too_small_for_release_quality(pairing_sheet_desk, visible):
    tiny = replay_pairing_sheet(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.axle_card_population.pairing_check_holdout[:2])
    assert not tiny.usable
    assert tiny.reason == 'holdout_too_small'
    assert tiny.overall.count == 2
    pairing_check = review_rim_measurement(visible, estimate_axle_card(pairing_sheet_desk.rim_measurement_model, visible), tiny)
    assert pairing_check.fallback
    assert 0 <= pairing_check.lower <= pairing_check.chosen <= pairing_check.upper <= TARGET_MAX


def test_trap_43_unknown_cohort_cannot_be_automatically_dispatched(pairing_sheet_desk, visible):
    # TRAP-43
    unknown = replace(visible, wheel_service='迁入待验')
    rim_measurement = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, unknown)
    result = review_rim_measurement(unknown, rim_measurement, pairing_sheet_desk.pairing_check_report)
    assert result.requires_review
    assert result.fallback == 'unknown_or_sparse_cohort'
    assert result.chosen == rim_measurement.rim_measurement_baseline


def test_two_missing_signals_route_to_manual_review(pairing_sheet_desk, pairing_sheet_eligible):
    axle_card = replace(pairing_sheet_eligible, values=(None, None, pairing_sheet_eligible.values[-1]))
    rim_measurement = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, axle_card)
    evidence = review_rim_measurement(axle_card, rim_measurement, pairing_sheet_desk.pairing_check_report)
    assert evidence.fallback == 'insufficient_readings'
    assert evidence.requires_review is True


def test_report_compares_against_the_same_holdout(pairing_sheet_desk):
    backtest = pairing_sheet_desk.pairing_check_report
    assert sum(group.count for group in backtest.groups.values()) == backtest.overall.count
    assert backtest.overall.rim_measurement_error >= 0
    assert backtest.overall.rim_measurement_baseline_error > 0
    assert backtest.usable
    assert backtest.overall.rim_measurement_error < backtest.overall.rim_measurement_baseline_error


def test_non_symmetric_quantile_loss_or_symmetric_baseline():
    under, over = loss(1.0, .5), loss(.5, 1.0)
    if QUANTILE is None:
        assert under == over == (.25 if CLASSIFIER else .5)
    else:
        assert under == pytest.approx(.425)
        assert over == pytest.approx(.075)


def test_uncertainty_band_uses_order_statistic():
    assert rim_measurement_error_band([]) is None
    assert rim_measurement_error_band([7, 1, 4, 2], .5) == 4
    assert rim_measurement_error_band([.2], .9) == .2


def test_extreme_probabilities_land_in_last_bin(pairing_sheet_desk, visible):
    predicted = replace(estimate_axle_card(pairing_sheet_desk.rim_measurement_model, visible), value=TARGET_MAX)
    bins = rim_measurement_calibration_bins([(TARGET_MAX, predicted)])
    assert bins[-1]['size'] == 1
    assert bins[-1]['observed'] == TARGET_MAX
    assert bins[-1]['predicted'] == TARGET_MAX


def test_replace_gate_names_each_blocker_instead_of_boole(pairing_sheet_desk):
    from wheelturn.machining_replay.service import lathe_certificate_eligibility
    assert not lathe_certificate_eligibility(pairing_sheet_desk.pairing_check_report)['blocked']
    weak = replace(pairing_sheet_desk.pairing_check_report, overall=replace(pairing_sheet_desk.pairing_check_report.overall, rim_measurement_error=pairing_sheet_desk.pairing_check_report.overall.rim_measurement_baseline_error + 1))
    gate = lathe_certificate_eligibility(weak)
    assert gate['blocked'] and 'model_worse_than_historical_baseline' in gate['reasons']
    assert gate['count'] == weak.overall.count
    assert gate['model_loss'] == weak.overall.rim_measurement_error
    assert gate['baseline_loss'] == weak.overall.rim_measurement_baseline_error
