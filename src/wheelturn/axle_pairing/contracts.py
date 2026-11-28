from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PairingSheetCapacity:
    total: int
    pairing_sheet_channels: tuple[int, ...]
    area_limit: int

    def __post_init__(self):
        if self.total < 0 or self.area_limit < 1 or any(value < 0 for value in self.pairing_sheet_channels):
            raise ValueError('invalid_capacity')


@dataclass(frozen=True, slots=True)
class PairingSheetCandidate:
    key: str
    lathe_shed: str
    wheel_service: str
    pairing_sheet_resource_units: tuple[int, ...]
    machining_units: int
    pairing_sheet_priority: float
    pairing_sheet_hold_reason: str | None
    rule: str
    pairing_sheet_hours_left: float
    workshop_priority: int

    def __post_init__(self):
        if len(self.pairing_sheet_resource_units) != 3 or self.machining_units < 1 or any(cost < 0 for cost in self.pairing_sheet_resource_units):
            raise ValueError('invalid_work_cost')


@dataclass(frozen=True, slots=True)
class PairingSheetLine:
    propose_pairing_sheet_line: PairingSheetCandidate
    status: str
    reason: str

    def axle_card_reference(self):
        item = self.propose_pairing_sheet_line
        return {
            'key': item.key, 'area': item.lathe_shed, 'cohort': item.wheel_service,
            'costs': item.pairing_sheet_resource_units, 'demand': item.machining_units, 'status': self.status, 'reason': self.reason,
            'priority': round(item.pairing_sheet_priority, 4), 'rule': item.rule, 'remaining_hours': item.pairing_sheet_hours_left,
        }


@dataclass(frozen=True, slots=True)
class PairingSheet:
    rows: tuple[PairingSheetLine, ...]
    remaining: int
    pairing_sheet_unused_channels: tuple[int, ...]
    pairing_sheet_protected_units: tuple[int, ...]

    def pairing_sheet_selected(self):
        return tuple(row for row in self.rows if row.status == 'scheduled')
