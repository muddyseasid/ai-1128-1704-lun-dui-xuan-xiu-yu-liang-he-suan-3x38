from dataclasses import replace

import pytest

from wheelturn.turning_signals.scaling import axle_card_percentile, axle_card_scale_for
from wheelturn.turning_signals.service import describe_rim_measurement_inputs, encode_axle_card, fit_axle_card_reference
from wheelturn.settings import COHORTS, SIGNALS


def test_trap_32_constant_signal_keeps_nonzero_scale():
    # TRAP-32
    name, _, minimum, maximum = SIGNALS[1]
    estimate_axle_card = axle_card_scale_for([minimum] * 10, SIGNALS[1])
    assert estimate_axle_card.span > 0
    assert estimate_axle_card.position(minimum) == 0
    assert estimate_axle_card.position(maximum) > 0
    assert estimate_axle_card.lower == minimum == estimate_axle_card.upper


def test_trap_37_missing_flag_has_its_own_feature(pairing_sheet_desk, visible):
    # TRAP-37
    ref = pairing_sheet_desk.rim_measurement_model.axle_card_reference
    blank = replace(visible, values=(None, *visible.values[1:]))
    refilled = replace(visible, values=(ref.axle_card_scales[0].center, *visible.values[1:]))
    a, b = encode_axle_card(ref, blank), encode_axle_card(ref, refilled)
    assert a.vector[0] == b.vector[0] == 0
    assert a.vector[3] == 1 and b.vector[3] == 0
    assert SIGNALS[0][0] in a.missing
    assert SIGNALS[0][0] not in b.missing


def test_unknown_group_has_all_zero_one_hot(pairing_sheet_desk, visible):
    ref = pairing_sheet_desk.rim_measurement_model.axle_card_reference
    row = replace(visible, wheel_service='新工业区')
    axle_card_vector = encode_axle_card(ref, row)
    assert not axle_card_vector.rim_measurement_known_group
    assert axle_card_vector.rim_measurement_group_support == 0
    assert sum(axle_card_vector.vector[-len(COHORTS):]) == 0
    assert len(axle_card_vector.vector) == len(ref.names)


def test_fit_requires_training_data_only_and_minimum_size(pairing_sheet_desk):
    with pytest.raises(ValueError, match='too_few_training_tickets'):
        fit_axle_card_reference([pairing_sheet_desk.axle_card_population.rim_measurement_training[0].axle_card])
    for field in describe_rim_measurement_inputs(pairing_sheet_desk.rim_measurement_model.axle_card_reference)['training_bounds'].values():
        assert field['nonmissing'] <= len(pairing_sheet_desk.axle_card_population.rim_measurement_training)
        assert field['p05'] <= field['center'] <= field['p95']


def test_scale_detects_all_missing_training_column():
    field = SIGNALS[2]
    with pytest.raises(ValueError, match=f'training_signal_empty:{field[0]}'):
        axle_card_scale_for([None, None, None], field)


@pytest.mark.parametrize(('cut', 'expected'), [(0, 2), (.25, 5), (.5, 8), (.75, 10), (1, 12)])
def test_percentile_linear_interpolation(cut, expected):
    assert axle_card_percentile([8, 12, 2], cut) == expected


def test_counterfactual_preserves_other_feature_coordinates(pairing_sheet_desk, visible):
    axle_card_reference = pairing_sheet_desk.rim_measurement_model.axle_card_reference
    original = encode_axle_card(axle_card_reference, visible)
    changed = encode_axle_card(axle_card_reference, visible, (0, axle_card_reference.axle_card_scales[0].center))
    assert changed.vector[0] == 0.0
    assert changed.vector[1:3] == original.vector[1:3]
    assert changed.vector[-3:] == original.vector[-3:]


def test_outside_reference_is_recorded_before_clipping(pairing_sheet_desk, visible):
    axle_card_reference = pairing_sheet_desk.rim_measurement_model.axle_card_reference
    row = replace(visible, values=(1e9, visible.values[1], visible.values[2]))
    result = encode_axle_card(axle_card_reference, row)
    assert result.vector[0] == 5
    assert SIGNALS[0][0] in result.rim_measurement_out_of_reference


def test_population_counts_reconcile_to_training_and_live(pairing_sheet_desk):
    pairing_check_report = pairing_sheet_desk.pairing_check_signal_summary()
    populations = pairing_check_report['population']
    assert {row['signal'] for row in populations} == {field[0] for field in SIGNALS}
    for row in populations:
        assert sum(row['reference']) == len(pairing_sheet_desk.axle_card_population.rim_measurement_training)
        assert sum(row['current']) == len(pairing_sheet_desk.active_axle_cards)
        assert row['missing_now'] == row['current'][-1]
        assert row['psi'] >= 0
        assert row['missing_then'] == row['reference'][-1]
    groups = pairing_check_report['cohorts']
    assert sum(row['tickets'] for row in groups.values()) == len(pairing_sheet_desk.active_axle_cards)
    assert any(row['manual'] for row in groups.values())


def test_population_index_uses_one_frozen_bin_definition():
    from wheelturn.turning_signals.drift import axle_card_cutpoints, axle_card_histogram, axle_card_population_distance
    rim_measurement_training = [0, 0, 1, 2, None, 1, 3]
    bins = axle_card_cutpoints(rim_measurement_training)
    clean = axle_card_histogram(bins, rim_measurement_training)
    drifted = axle_card_histogram(bins, [None] * len(rim_measurement_training))
    assert len(clean) == len(drifted)
    assert clean[-1] == 1
    assert drifted[-1] == len(rim_measurement_training)
    assert axle_card_population_distance(clean, clean) == 0
    assert axle_card_population_distance(clean, drifted) > .25
    assert axle_card_population_distance(clean, [0] * len(clean)) is None
    with pytest.raises(ValueError, match='incompatible'):
        axle_card_population_distance(clean, [1])


def test_group_dispersion_uses_shrinkage_and_names_supported_groups(pairing_sheet_desk):
    pairing_check_report = pairing_sheet_desk.pairing_check_signal_summary()
    spread = pairing_check_report['cohorts']
    dispersion = __import__(f'wheelturn.turning_signals.service', fromlist=['dispersion_report']).dispersion_report(pairing_sheet_desk.axle_card_population)
    assert dispersion['support'] == len(pairing_sheet_desk.axle_card_population.rim_measurement_training)
    assert set(dispersion['groups']) == set(pairing_sheet_desk.rim_measurement_model.axle_card_reference.support)
    assert all(0 <= value['value'] < 4 for value in dispersion['groups'].values())
    assert all(value['supported'] for value in dispersion['groups'].values())
    assert dispersion['total_groups'] == len({pair.axle_card.wheel_service for pair in pairing_sheet_desk.axle_card_population.rim_measurement_training})


def test_dispersion_refuses_single_row_or_negative_support(pairing_sheet_desk):
    from wheelturn.turning_signals.dispersion import target_spread
    with pytest.raises(ValueError, match='invalid_spread_support'):
        target_spread(pairing_sheet_desk.axle_card_population.rim_measurement_training, 0)
    with pytest.raises(ValueError, match='insufficient_target_rows'):
        target_spread(pairing_sheet_desk.axle_card_population.rim_measurement_training[:1])


def test_group_effect_reports_counts_and_requires_live_rows(pairing_sheet_desk):
    from wheelturn.margin_ridge.service import spot_effect
    chosen = next(iter(pairing_sheet_desk.active_axle_cards.values())).wheel_service
    pairing_check_report = spot_effect(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.active_axle_cards.values(), chosen)
    assert pairing_check_report['chosen'] == chosen
    assert sum(item['rows'] for item in pairing_check_report['groups']) == len(pairing_sheet_desk.active_axle_cards)
    assert all(item['rows'] > 0 for item in pairing_check_report['groups'])
    with pytest.raises(ValueError, match='too_few_spot_rows'):
        spot_effect(pairing_sheet_desk.rim_measurement_model, list(pairing_sheet_desk.active_axle_cards.values())[:2], chosen)
