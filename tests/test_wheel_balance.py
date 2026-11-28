from collections import Counter
from dataclasses import replace

import pytest

from wheelturn.axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
from wheelturn.wheel_balance.accounting import rim_measurement_observed_risk, balance_pairing_sheet, settle_pairing_sheet
from wheelturn.wheel_balance.service import compare, pairing_sheet_replay_batches
from wheelturn.settings import DEFAULT_BUDGET, EXPOSURE_LIMIT, HIGH_FIRST, TARGET_MAX


def actual_plan(pairing_sheet_desk, budget):
    pairing_sheet_capacity = pairing_sheet_desk.pairing_sheet_capacity(budget)
    choices = [propose_pairing_sheet_line(axle_card, pairing_sheet_desk.forecasts[key], pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at) for key, axle_card in pairing_sheet_desk.active_axle_cards.items()]
    return prepare_pairing_sheet(choices, pairing_sheet_capacity), pairing_sheet_capacity


@pytest.mark.parametrize('available', [0, 1, 4, DEFAULT_BUDGET, 55, 150])
def test_conservation_and_channel_balances(pairing_sheet_desk, available):
    sheet, budget = actual_plan(pairing_sheet_desk, available)
    audit = balance_pairing_sheet(sheet, budget)
    counts = Counter(item.status for item in sheet.rows)
    assert audit['counts'] == {key: counts[key] for key in ('scheduled', 'held', 'queued')}
    assert audit['spent'] + audit['unused'] == available
    assert all(x + y + z == n for x, y, z, n in zip(audit['channels_used'], audit['channels_remaining'], audit['reserved'], audit['opening']))


def test_manual_overbooking_cannot_reconcile(pairing_sheet_desk):
    schedule, pairing_sheet_capacity = actual_plan(pairing_sheet_desk, DEFAULT_BUDGET)
    bad = replace(schedule, remaining=schedule.remaining + 1)
    with pytest.raises(ValueError, match='dispatch_capacity_mismatch'):
        balance_pairing_sheet(bad, pairing_sheet_capacity)


def test_channel_debit_mismatch_is_identified(pairing_sheet_desk):
    schedule, cap = actual_plan(pairing_sheet_desk, DEFAULT_BUDGET)
    modified = replace(schedule, pairing_sheet_unused_channels=(schedule.pairing_sheet_unused_channels[0] + 1, *schedule.pairing_sheet_unused_channels[1:]))
    with pytest.raises(ValueError, match='channel_balance_mismatch:0'):
        balance_pairing_sheet(modified, cap)


def test_loss_orientation_matches_business_meaning():
    assert rim_measurement_observed_risk(0) == (0 if HIGH_FIRST else TARGET_MAX)
    assert rim_measurement_observed_risk(TARGET_MAX) == (TARGET_MAX if HIGH_FIRST else 0)


def test_zero_budget_has_no_realized_priority_value(pairing_sheet_desk):
    pairing_sheet_comparison = compare(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.pairing_check_report, pairing_sheet_desk.axle_card_population.pairing_check_holdout, pairing_sheet_desk.pairing_sheet_capacity(0))
    assert pairing_sheet_comparison.rim_measurement_model.value == pairing_sheet_comparison.rim_measurement_baseline.value == 0
    assert pairing_sheet_comparison.rim_measurement_model.missed == pairing_sheet_comparison.rim_measurement_model.exposed
    assert pairing_sheet_comparison.gained == pairing_sheet_comparison.lost == ()


def test_replay_never_compares_different_work_orders(pairing_sheet_desk):
    days = list(pairing_sheet_replay_batches(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.pairing_check_report, pairing_sheet_desk.axle_card_population.pairing_check_holdout, pairing_sheet_desk.pairing_sheet_capacity(4)))
    assert len(days) > 1
    for pairing_sheet_candidate, prior, outcome in days:
        assert {row.propose_pairing_sheet_line.key for row in pairing_sheet_candidate.rows} == {row.propose_pairing_sheet_line.key for row in prior.rows} == set(outcome)
        assert settle_pairing_sheet(pairing_sheet_candidate, outcome).exposed == settle_pairing_sheet(prior, outcome).exposed


def test_unpaired_actual_does_not_silently_become_zero(pairing_sheet_desk):
    sheet, _ = actual_plan(pairing_sheet_desk, DEFAULT_BUDGET)
    with pytest.raises(ValueError, match='outcome_not_matched'):
        settle_pairing_sheet(sheet, {})


def test_held_high_value_is_visible_and_never_counted_as_caught(pairing_sheet_desk):
    sheet, _ = actual_plan(pairing_sheet_desk, 0)
    lathe_gauge_outcomes = {row.propose_pairing_sheet_line.key: (TARGET_MAX if HIGH_FIRST else 0) for row in sheet.rows}
    audit = settle_pairing_sheet(sheet, lathe_gauge_outcomes)
    assert audit.held_exposure > 0
    assert audit.exposed == len(sheet.rows) == audit.missed
    assert audit.value == audit.pairing_sheet_selected == 0


def test_district_spend_reconciles_with_the_total_and_separates_waiting_exposure(pairing_sheet_desk):
    pairing_sheet = pairing_sheet_desk.pairing_sheet(4)
    totals = pairing_sheet['districts']
    assert sum(value['spent'] for value in totals.values()) == pairing_sheet['audit']['spent']
    assert sum(value['held'] for value in totals.values()) == pairing_sheet['audit']['counts']['held']
    assert sum(value['queued'] for value in totals.values()) == pairing_sheet['audit']['counts']['queued']
    assert any(value['unserved_priority'] > 0 for value in totals.values())
    for channel, pairing_sheet_consumed in enumerate(pairing_sheet['audit']['channels_used']):
        assert sum(value['channel_use'][channel] for value in totals.values()) == pairing_sheet_consumed


def test_budget_curve_is_monotonic_in_capacity_and_uses_same_order_population(pairing_sheet_desk):
    from wheelturn.wheel_balance.service import pairing_sheet_budget_curve
    curve = pairing_sheet_budget_curve(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.pairing_check_report, pairing_sheet_desk.axle_card_population.pairing_check_holdout, 25, 5)
    assert [row['budget'] for row in curve] == [0, 5, 10, 15, 20, 25]
    assert all(row['selected'] >= row['exposed'] - row['missed'] >= 0 for row in curve)
    with pytest.raises(ValueError, match='invalid_curve_range'):
        pairing_sheet_budget_curve(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.pairing_check_report, pairing_sheet_desk.axle_card_population.pairing_check_holdout, 0, 5)


def test_channel_accounting_has_three_independent_ledgers(pairing_sheet_desk):
    from wheelturn.wheel_balance.audit import pairing_sheet_channel_summary
    pairing_sheet = pairing_sheet_desk.pairing_sheet()
    pairing_check_report = pairing_sheet_desk.pairing_sheet_channel_audit()
    total = pairing_sheet_desk.pairing_sheet_capacity(pairing_sheet['budget'])
    assert {item['channel'] for item in pairing_check_report['channels']} == {'primary','secondary','transport'}
    assert all(item['used'] + item['remaining'] + item['reserved'] == item['opening'] for item in pairing_check_report['channels'])
    assert [item['opening'] for item in pairing_check_report['channels']] == list(total.pairing_sheet_channels)


def test_exposure_per_group_does_not_mix_observed_groups(pairing_sheet_desk):
    from wheelturn.wheel_balance.audit import rim_measurement_exposure_by_group
    from wheelturn.axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
    choices = [propose_pairing_sheet_line(row, pairing_sheet_desk.forecasts[key], pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at) for key,row in list(pairing_sheet_desk.active_axle_cards.items())[:18]]
    sheet = prepare_pairing_sheet(choices, pairing_sheet_desk.pairing_sheet_capacity(12))
    lathe_gauge_outcomes = {row.propose_pairing_sheet_line.key: 1.0 for row in sheet.rows}
    pairing_check_report = rim_measurement_exposure_by_group(sheet.rows, lathe_gauge_outcomes)
    assert sum(item['orders'] for item in pairing_check_report.values()) == 18
    assert all(item['accepted'] <= item['orders'] for item in pairing_check_report.values())
    assert all(-1e-6 <= item['share'] <= 1 for item in pairing_check_report.values())
    assert sum(item['accepted'] for item in pairing_check_report.values()) == len(sheet.pairing_sheet_selected())


def test_negative_wait_window_or_release_before_availability_is_refused():
    from wheelturn.wheel_balance.audit import decision_lag, order_key
    from datetime import datetime, timezone
    with pytest.raises(ValueError, match='negative_dispatch_window'):
        order_key(1, -1, 'bad')
    with pytest.raises(ValueError, match='release_before_availability'):
        decision_lag(datetime(2026,10,1,tzinfo=timezone.utc), datetime(2026,9,30,tzinfo=timezone.utc))
    assert order_key(2, 4, 'b') < order_key(1, 1, 'a')
