from dataclasses import replace
from math import isfinite

import pytest

from wheelturn.margin_ridge.service import fit, estimate_axle_card, estimate_axle_card_batch
from wheelturn.settings import CLASSIFIER, SIGNALS, TARGET_MAX


def test_trap_54_batch_order_does_not_change_a_forecast(pairing_sheet_desk):
    # TRAP-54
    live = list(pairing_sheet_desk.active_axle_cards.values())
    forward = estimate_axle_card_batch(pairing_sheet_desk.rim_measurement_model, live)
    reverse = {p.key: p.value for p in estimate_axle_card_batch(pairing_sheet_desk.rim_measurement_model, reversed(live))}
    for axle_card, result in zip(live, forward, strict=True):
        direct = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, axle_card)
        assert result.key == axle_card.key
        assert result.value == pytest.approx(reverse[axle_card.key])
        assert result.value == pytest.approx(direct.value)


def test_effects_are_one_measurement_at_a_time(pairing_sheet_desk, visible):
    result = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, visible, attribution=True)
    assert set(label for label, _ in result.effects) == {row[1] for row in SIGNALS}
    magnitudes = [abs(delta) for _, delta in result.effects]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert all(isfinite(delta) for delta in magnitudes)


def test_model_outcomes_in_declared_units(pairing_sheet_desk):
    outputs = estimate_axle_card_batch(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.active_axle_cards.values())
    assert all(0 <= item.value <= TARGET_MAX for item in outputs)
    assert len({round(item.value, 5) for item in outputs}) >= 3
    assert all(0 <= item.rim_measurement_baseline <= TARGET_MAX for item in outputs)


def test_empty_inputs_do_not_pass_to_estimator(pairing_sheet_desk):
    assert estimate_axle_card_batch(pairing_sheet_desk.rim_measurement_model, []) == ()
    with pytest.raises(ValueError, match='insufficient_fit_history'):
        fit(pairing_sheet_desk.axle_card_population.rim_measurement_training[:2])


def test_trap_31_nonfinite_training_target_is_rejected(pairing_sheet_desk):
    # TRAP-31
    axle_card_history = list(pairing_sheet_desk.axle_card_population.rim_measurement_training[:80])
    sample = axle_card_history[0]
    axle_card_history[0] = replace(sample, lathe_gauge=replace(sample.lathe_gauge, value=float('nan')))
    with pytest.raises(ValueError, match='outcome_outside_target'):
        fit(axle_card_history)


def test_unknown_cohort_falls_back_to_pooled_value(pairing_sheet_desk, visible):
    watch = replace(visible, wheel_service='未纳入校验类别')
    result = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, watch)
    assert result.rim_measurement_baseline == pairing_sheet_desk.rim_measurement_model.pooled
    assert not result.feature_evidence.rim_measurement_known_group


def test_trap_51_retraining_same_frozen_window_is_reproducible(pairing_sheet_desk, visible):
    # TRAP-51
    second = fit(pairing_sheet_desk.axle_card_population.rim_measurement_training)
    first_scored = estimate_axle_card(pairing_sheet_desk.rim_measurement_model, visible, attribution=True)
    second_scored = estimate_axle_card(second, visible, attribution=True)
    assert first_scored.value == pytest.approx(second_scored.value)
    assert second.rim_measurement_training_size == pairing_sheet_desk.rim_measurement_model.rim_measurement_training_size
    assert second.axle_card_reference.axle_card_scales == pairing_sheet_desk.rim_measurement_model.axle_card_reference.axle_card_scales


def test_probe_keeps_units_and_respects_contract(pairing_sheet_desk, pairing_sheet_eligible):
    from wheelturn.margin_ridge.service import rim_measurement_sensitivity
    result = rim_measurement_sensitivity(pairing_sheet_desk.rim_measurement_model, pairing_sheet_eligible)
    assert result['base'] == estimate_axle_card(pairing_sheet_desk.rim_measurement_model, pairing_sheet_eligible).value
    assert result['key'] == pairing_sheet_eligible.key
    for series, (_, name, low, high), measured in zip(result['signals'], SIGNALS, pairing_sheet_eligible.values, strict=True):
        assert series['signal'] == name
        if measured is None:
            assert not series['samples']
            assert series['swing'] is None
            continue
        assert len(series['samples']) == 4
        for sample in series['samples']:
            assert low <= sample['value'] <= high
            assert 0 <= sample['forecast'] <= TARGET_MAX
            assert sample['shift'] == pytest.approx(sample['forecast'] - result['base'], abs=1e-5)


@pytest.mark.parametrize('fraction', [-1, 0, .51, float('nan')])
def test_probe_rejects_out_of_contract_perturbation(pairing_sheet_desk, pairing_sheet_eligible, fraction):
    from wheelturn.margin_ridge.service import rim_measurement_sensitivity
    with pytest.raises(ValueError, match='invalid_perturbation_fraction'):
        rim_measurement_sensitivity(pairing_sheet_desk.rim_measurement_model, pairing_sheet_eligible, (fraction,))


def test_worst_case_list_never_claims_cases_where_baseline_was_better(pairing_sheet_desk):
    from wheelturn.margin_ridge.service import worst_cases
    results = worst_cases(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.axle_card_population.pairing_check_holdout)
    assert len(results) <= 6
    assert all(row['miss'] > 0 for row in results)
    assert [row['miss'] for row in results] == sorted((row['miss'] for row in results), reverse=True)
    assert all(row['miss'] == round(abs(row['residual']), 3) for row in results)
    with pytest.raises(ValueError, match='invalid_failure_limit'):
        worst_cases(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.axle_card_population.pairing_check_holdout, 0)


def test_no_fabricated_spot_group_is_accepted(pairing_sheet_desk):
    from wheelturn.margin_ridge.service import spot_effect
    from wheelturn.margin_ridge.spotcheck import group_effect
    with pytest.raises(ValueError, match='unknown_spot_group'):
        group_effect(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.active_axle_cards.values(), '不存在的分类')
    pairing_check_report = spot_effect(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.active_axle_cards.values(), next(iter(pairing_sheet_desk.active_axle_cards.values())).wheel_service)
    assert all(isinstance(item['mean_shift'], float) for item in pairing_check_report['groups'])
