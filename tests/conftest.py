import pytest
from dataclasses import replace

from wheelturn.workflow import PairingSheetDesk


@pytest.fixture(scope='session')
def pairing_sheet_desk():
    return PairingSheetDesk()


@pytest.fixture
def visible(pairing_sheet_desk):
    return next(iter(pairing_sheet_desk.active_axle_cards.values()))


@pytest.fixture
def pairing_sheet_eligible(pairing_sheet_desk):
    return next(pairing_sheet_desk.active_axle_cards[item['key']] for item in pairing_sheet_desk.pairing_sheet()['rows'] if item['status'] == 'scheduled')
