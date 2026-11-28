from dataclasses import replace
from datetime import timedelta

import pytest

from wheelturn.axle_pairing.contracts import PairingSheetCapacity, PairingSheetCandidate
from wheelturn.axle_pairing.domain import pairing_sheet_eligibility, pairing_sheet_protected_units
from wheelturn.axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
from wheelturn.settings import CHANNEL_LIMITS


def job(key, lathe_shed='东区', pairing_sheet_priority=4, cost=(1, 1, 1), machining_units=1, gate=None):
    return PairingSheetCandidate(key, lathe_shed, 'fixture-group', cost, machining_units, pairing_sheet_priority, gate, '验证申请', 8, 2)


def test_protected_receipts_hold_even_under_large_budget(pairing_sheet_desk):
    pairing_sheet = pairing_sheet_desk.pairing_sheet(150)
    decisions = {item['key']: item for item in pairing_sheet['rows']}
    protected = [row for row in pairing_sheet_desk.active_axle_cards.values() if row.axle_lock]
    assert protected
    for row in protected:
        assert decisions[row.key]['status'] == 'held'
        assert decisions[row.key]['reason'] == 'custody_locked'


def test_zero_budget_only_queues_eligible_rows(pairing_sheet_desk):
    document = pairing_sheet_desk.pairing_sheet(0)
    assert document['audit']['spent'] == 0
    assert document['audit']['counts']['scheduled'] == 0
    assert document['audit']['counts']['held'] > 0
    assert document['audit']['counts']['queued'] > 0
    assert all(row['reason'] == 'budget_exhausted' for row in document['rows'] if row['status'] == 'queued')


def test_shared_area_quota_prevents_same_area_from_occupying_every_slot():
    rows = [job('C', lathe_shed='西区'), job('A'), job('B')]
    sheet = prepare_pairing_sheet(rows, PairingSheetCapacity(5, (6, 6, 6), 1))
    decisions = {row.propose_pairing_sheet_line.key: row for row in sheet.rows}
    assert decisions['A'].status == decisions['C'].status == 'scheduled'
    assert decisions['B'].reason == 'area_limit'
    assert sheet.remaining == 3


def test_trap_19_priority_is_order_independent():
    # TRAP-19
    before = [job('B'), job('D', pairing_sheet_priority=10), job('A')]
    cap = PairingSheetCapacity(2, (6, 6, 6), 3)
    a, b = prepare_pairing_sheet(before, cap), prepare_pairing_sheet(list(reversed(before)), cap)
    assert a == b
    assert [r.propose_pairing_sheet_line.key for r in a.pairing_sheet_selected()] == ['D', 'A']


def test_failed_channel_does_not_partially_debit_other_channels():
    cap = PairingSheetCapacity(9, (4, 0, 5), 3)
    impossible = job('X', pairing_sheet_priority=9, cost=(3, 1, 0))
    pairing_sheet_possible = job('Y', pairing_sheet_priority=1, cost=(2, 0, 1))
    sheet = prepare_pairing_sheet([impossible, pairing_sheet_possible], cap)
    assert sheet.rows[0].reason == 'channel_exhausted:1'
    assert sheet.rows[1].status == 'scheduled'
    assert sheet.remaining == 8
    assert all(balance >= 0 for balance in sheet.pairing_sheet_unused_channels)


def test_duplicate_work_order_is_rejected_without_returning_partial_plan():
    with pytest.raises(ValueError, match='duplicate_dispatch_key'):
        prepare_pairing_sheet([job('same'), job('same', lathe_shed='西区')], PairingSheetCapacity(10, (10, 10, 10), 2))


def test_due_at_exact_freeze_is_hold(pairing_sheet_desk, pairing_sheet_eligible):
    review = pairing_sheet_desk.forecasts[pairing_sheet_eligible.key]
    due = replace(pairing_sheet_eligible, reserved_slot_until=pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at)
    result = propose_pairing_sheet_line(due, review, pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at)
    assert result.pairing_sheet_hours_left == 0
    assert result.pairing_sheet_hold_reason == 'missed_window'


def test_contract_cannot_reserve_more_than_exists():
    for limit in [(0, 0, 0), CHANNEL_LIMITS]:
        reserve = pairing_sheet_protected_units(PairingSheetCapacity(30, limit, 4))
        assert len(reserve) == len(limit)
        assert all(0 <= amount <= count for amount, count in zip(reserve, limit))


def test_domain_constraint_is_seen_from_plan_evidence(pairing_sheet_desk):
    for entry in pairing_sheet_desk.pairing_sheet()['rows']:
        row = pairing_sheet_desk.active_axle_cards[entry['key']]
        hours = (row.reserved_slot_until - pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at).total_seconds() / 3600
        pairing_sheet_resource_units, hold, rule, weight = pairing_sheet_eligibility(row, hours)
        assert pairing_sheet_resource_units == entry['costs']
        assert rule == entry['rule']
        assert weight > 0


def test_budget_alternative_reports_exactly_the_added_and_removed_work_orders(pairing_sheet_desk):
    before, after = pairing_sheet_desk.pairing_sheet(0), pairing_sheet_desk.pairing_sheet(25)
    net = pairing_sheet_desk.alternatives(0, 25)
    existing = {x['key'] for x in before['rows'] if x['status'] == 'scheduled'}
    upcoming = {x['key'] for x in after['rows'] if x['status'] == 'scheduled'}
    assert set(net['in']) == upcoming - existing
    assert set(net['out']) == existing - upcoming
    assert net['before_scheduled'] == len(existing)
    assert net['after_scheduled'] == len(upcoming)
    axle_lock = {x['key'] for x in before['rows'] if x['reason'] == 'custody_locked'}
    assert not axle_lock.intersection(row['key'] for row in net['changes'])
    assert not pairing_sheet_desk.alternatives(25,25)['changes']


def test_unmet_orders_reference_a_real_accepted_order_not_an_imaginary_slot():
    from wheelturn.axle_pairing.service import pairing_sheet_unmet
    rows = [job('accepted', lathe_shed='东区', pairing_sheet_priority=9, cost=(1, 2, 3)), job('waiting', lathe_shed='东区', pairing_sheet_priority=2, cost=(1, 1, 0))]
    pairing_sheet = prepare_pairing_sheet(rows, PairingSheetCapacity(1, (6, 6, 6), 2))
    blocked = pairing_sheet_unmet(rows, pairing_sheet)
    assert len(blocked) == 1
    assert blocked[0]['blocked'] == 'waiting'
    assert blocked[0]['used'] == 'accepted'
    assert blocked[0]['priority_gap'] > 0
    assert work_order_balance(pairing_sheet) == PairingSheetCapacity(1, (6, 6, 6), 2).total


def work_order_balance(pairing_sheet):
    return sum(row.propose_pairing_sheet_line.machining_units for row in pairing_sheet.pairing_sheet_selected()) + pairing_sheet.remaining
