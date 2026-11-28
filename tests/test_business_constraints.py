from dataclasses import replace
from datetime import timedelta

import pytest

from wheelturn.axle_pairing.domain import pairing_sheet_eligibility
from wheelturn.axle_pairing.service import propose_pairing_sheet_line
from wheelturn.settings import COHORTS


@pytest.mark.parametrize('case', ((2, (18.9, 1.2, 58), 9, 'manual_gauge_required', (1, 2, 1)), (2, (27, 1.2, 58), 9, None, (1, 2, 2))))
def test_specific_domain_transition(case, pairing_sheet_desk, pairing_sheet_eligible):
    group, values, remaining, expected_hold, expected_channels = case
    due = pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at + timedelta(hours=remaining)
    row = replace(pairing_sheet_eligible, wheel_service=COHORTS[group], values=values, machining_units=3,
                  axle_lock=False, gauge_approved=True, reserved_slot_until=due)
    pairing_sheet_channels, hold, rule, multiplier = pairing_sheet_eligibility(row, remaining)
    assert pairing_sheet_channels == expected_channels
    assert hold == expected_hold
    assert rule.strip()
    assert multiplier > 0
    dispatched = propose_pairing_sheet_line(row, pairing_sheet_desk.forecasts[pairing_sheet_eligible.key], pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at)
    assert dispatched.pairing_sheet_resource_units == expected_channels
    assert dispatched.pairing_sheet_hold_reason == expected_hold
    assert dispatched.rule == rule
    assert dispatched.pairing_sheet_hours_left == remaining


def test_domain_hold_cannot_consume_capacity(pairing_sheet_desk, pairing_sheet_eligible):
    from wheelturn.axle_pairing.service import prepare_pairing_sheet
    config = pairing_sheet_desk.pairing_sheet_capacity(80)
    group, values, hours, hold, _ = (2, (18.9, 1.2, 58), 9, 'manual_gauge_required', (1, 2, 1))
    axle_card = replace(pairing_sheet_eligible, wheel_service=COHORTS[group], values=values, machining_units=3,
                      axle_lock=False, gauge_approved=True,
                      reserved_slot_until=pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at + timedelta(hours=hours))
    pairing_check = pairing_sheet_desk.forecasts[pairing_sheet_eligible.key]
    job = propose_pairing_sheet_line(axle_card, pairing_check, pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at)
    decision = prepare_pairing_sheet([job], config)
    assert decision.rows[0].reason == hold
    assert decision.rows[0].status == 'held'
    assert decision.remaining == config.total
    assert tuple(a+b for a,b in zip(decision.pairing_sheet_unused_channels,decision.pairing_sheet_protected_units)) == config.pairing_sheet_channels
