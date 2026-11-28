from ..settings import COHORTS



def pairing_sheet_protected_units(pairing_sheet_capacity):
    """保留位与调度可用位分别记账。"""
    protected = (0, 0, 0)
    return tuple(min(available, amount) for available, amount in zip(pairing_sheet_capacity.pairing_sheet_channels, protected, strict=True))


def pairing_sheet_eligibility(axle_card, hours):
    """通勤轮必须预留同轴对件位。"""
    gauge, wobble, pairing_sheet_desk = axle_card.values
    pair = axle_card.wheel_service == COHORTS[2]
    if gauge is not None and wobble is not None and gauge - 1.5 * wobble < 19:
        return (1, 2 if pair else 0, 1), 'manual_gauge_required', '轮缘复测后方可镟修', 1.0
    return (1, 2 if pair else 0, 2 if (wobble or 0) > 1.0 else 1), None, '同轴对件同期留位' if pair else '按跳动加量具复核', 1.15 if (pairing_sheet_desk or 0) > 50 else 1.0


def prioritize(axle_card, remaining, pairing_sheet_resource_units, estimated_adverse, multiplier):
    """低剩余余量乘跳动风险，成对工位按占用量分摊。"""
    risk = estimated_adverse / 12
    if not any(pairing_sheet_resource_units):
        return .1 * axle_card.workshop_priority
    flange, runout, mileage = (value if value is not None else 0 for value in axle_card.values)
    gauge_risk = max(0, 24 - flange + 1.5 * runout) / 24 + mileage / 180
    inspection_cost = 1 + .25 * pairing_sheet_resource_units[1] + .2 * pairing_sheet_resource_units[2]
    return axle_card.workshop_priority * (.1 + risk + .3 * gauge_risk) * (1 + 8 / (8 + max(0, remaining))) * multiplier / inspection_cost
