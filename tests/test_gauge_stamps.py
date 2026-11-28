from dataclasses import replace
from datetime import timedelta

import pytest

from wheelturn.axle_cards.contracts import LatheGauge
from wheelturn.axle_cards.service import load_axle_card_packet
from wheelturn.gauge_stamps.contracts import WheelCardEditionWindow
from wheelturn.gauge_stamps.service import reconstruct_axle_card_history
from wheelturn.workflow import ROOT


def test_trap_41_future_revision_is_not_visible(pairing_sheet_desk, visible):
    # TRAP-41
    later = replace(visible, gauge_revision=visible.gauge_revision + 1, signed_at=pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at + timedelta(seconds=1))
    result = reconstruct_axle_card_history([visible, later], [], pairing_sheet_desk.wheel_card_edition_window)
    assert result.active_axle_cards == (visible,)
    now = replace(later, signed_at=pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at)
    result = reconstruct_axle_card_history([visible, now], [], pairing_sheet_desk.wheel_card_edition_window)
    assert result.active_axle_cards == (now,)


def test_trap_42_training_label_at_cutoff_is_mature(pairing_sheet_desk):
    # TRAP-42
    sample = pairing_sheet_desk.axle_card_population.rim_measurement_training[2]
    edge = replace(sample.lathe_gauge, signed_at=pairing_sheet_desk.wheel_card_edition_window.rim_measurement_fit_end)
    future = replace(edge, signed_at=edge.signed_at + timedelta(microseconds=1))
    visible = reconstruct_axle_card_history([sample.axle_card], [edge], pairing_sheet_desk.wheel_card_edition_window)
    excluded = reconstruct_axle_card_history([sample.axle_card], [future], pairing_sheet_desk.wheel_card_edition_window)
    assert visible.rim_measurement_training[0].lathe_gauge == edge
    assert not excluded.rim_measurement_training
    assert excluded.excluded == {'late_receipt': 1}


def test_training_and_holdout_partition_disjoint(pairing_sheet_desk):
    wheel_service = pairing_sheet_desk.axle_card_population
    assert not {p.axle_card.key for p in wheel_service.rim_measurement_training} & {p.axle_card.key for p in wheel_service.pairing_check_holdout}
    assert max(p.axle_card.measurement_at for p in wheel_service.rim_measurement_training) < pairing_sheet_desk.wheel_card_edition_window.rim_measurement_fit_end
    assert min(p.axle_card.measurement_at for p in wheel_service.pairing_check_holdout) >= pairing_sheet_desk.wheel_card_edition_window.pairing_check_holdout_start
    for pair in wheel_service.rim_measurement_training:
        assert pair.lathe_gauge.signed_at <= pairing_sheet_desk.wheel_card_edition_window.rim_measurement_fit_end
        assert pair.lathe_gauge.lathe_gauge_confirmed_at > pair.axle_card.measurement_at


def test_trap_23_embargo_membership_is_half_open(pairing_sheet_desk, visible):
    # TRAP-23
    embargo = pairing_sheet_desk.wheel_card_edition_window.rim_measurement_fit_end
    historical = replace(visible, service_window='history', measurement_at=embargo, signed_at=embargo)
    result = reconstruct_axle_card_history([historical], [], pairing_sheet_desk.wheel_card_edition_window)
    assert result.excluded == {'embargo': 1}
    next_phase = replace(historical, measurement_at=pairing_sheet_desk.wheel_card_edition_window.pairing_check_holdout_start,
                         signed_at=pairing_sheet_desk.wheel_card_edition_window.pairing_check_holdout_start)
    assert reconstruct_axle_card_history([next_phase], [], pairing_sheet_desk.wheel_card_edition_window).excluded == {'no_receipt': 1}


def test_conflicting_outcomes_not_picked_by_input_order(pairing_sheet_desk):
    pair = pairing_sheet_desk.axle_card_population.rim_measurement_training[4]
    a, b = pair.lathe_gauge, replace(pair.lathe_gauge, value=pair.lathe_gauge.value + 1)
    x = reconstruct_axle_card_history([pair.axle_card], [a, b], pairing_sheet_desk.wheel_card_edition_window)
    y = reconstruct_axle_card_history([pair.axle_card], [b, a], pairing_sheet_desk.wheel_card_edition_window)
    assert not x.rim_measurement_training and not y.rim_measurement_training
    assert x.excluded == y.excluded == {'conflicting_receipts': 1}


def test_no_cross_phase_revision_can_promote_a_work_order(pairing_sheet_desk, visible):
    wrong_phase = replace(visible, gauge_revision=2, service_window='history')
    result = reconstruct_axle_card_history([visible, wrong_phase], [], pairing_sheet_desk.wheel_card_edition_window)
    assert not result.active_axle_cards
    assert result.excluded == {'mixed_phase_revision': 1}


def test_point_in_time_evidence_does_not_read_the_reinspection(pairing_sheet_desk):
    axle_card_intake, lathe_gauges, _ = load_axle_card_packet(ROOT / 'sample_data')
    pair = next(row for row in pairing_sheet_desk.axle_card_population.rim_measurement_training if any(r.key == row.axle_card.key and r.gauge_revision == 2 for r in axle_card_intake.records))
    active_axle_cards = pairing_sheet_desk.detail(pair.axle_card.key)['evidence']
    assert active_axle_cards['revision'] == 1
    assert active_axle_cards['known_target'] == pair.lathe_gauge.value
    assert active_axle_cards['role'] == 'training'


def test_naive_or_inverted_window_refused(pairing_sheet_desk):
    wheel_card_edition_window = pairing_sheet_desk.wheel_card_edition_window
    with pytest.raises(ValueError, match='window_order'):
        WheelCardEditionWindow(wheel_card_edition_window.pairing_check_holdout_end, wheel_card_edition_window.pairing_check_holdout_start, wheel_card_edition_window.wheel_card_edition_frozen_at, 5)
    with pytest.raises(ValueError, match='window_timezone_required'):
        replace(wheel_card_edition_window, wheel_card_edition_frozen_at=wheel_card_edition_window.wheel_card_edition_frozen_at.replace(tzinfo=None))


def test_area_history_excludes_future_and_unlabelled_orders(pairing_sheet_desk):
    from wheelturn.gauge_stamps.service import axle_card_dispatch_history
    lathe_shed = next(iter(sorted({row.lathe_shed for row in pairing_sheet_desk.active_axle_cards.values()})))
    before = axle_card_dispatch_history(pairing_sheet_desk.axle_card_population, pairing_sheet_desk.axle_card_intake.records, lathe_shed)
    assert before['area'] == lathe_shed
    assert before['rows']
    for row in before['rows']:
        assert row['observed_at'] < pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at.isoformat()
        assert row['status'] in {'matured', 'waiting_evidence'}
    with pytest.raises(ValueError, match='invalid_history_limit'):
        axle_card_dispatch_history(pairing_sheet_desk.axle_card_population, pairing_sheet_desk.axle_card_intake.records, lathe_shed, 0)


def test_revision_diff_does_not_invent_an_unseen_revision(pairing_sheet_desk):
    from wheelturn.gauge_stamps.service import compare_wheel_card_editions
    second = next(row for row in pairing_sheet_desk.axle_card_intake.records if row.gauge_revision>1)
    first = next(row for row in pairing_sheet_desk.axle_card_intake.records if row.key==second.key and row.gauge_revision==1)
    result = compare_wheel_card_editions(first, second)
    assert result['key'] == first.key
    assert result['to'] > result['from']
    assert any(item['field']=='impact' for item in result['changes'])
    assert result['received_gap_hours'] == pytest.approx((second.signed_at-first.signed_at).total_seconds()/3600)
    with pytest.raises(ValueError, match='revision_not_forward'):
        compare_wheel_card_editions(second, first)
    with pytest.raises(ValueError, match='different_work_orders'):
        other = next(row for row in pairing_sheet_desk.axle_card_intake.records if row.key!=first.key and row.gauge_revision==1)
        compare_wheel_card_editions(first, replace(other, gauge_revision=2))
