from ..settings import COHORTS


def pair_share(row, scheduled):
    base = 0.58 if row.wheel_service == COHORTS[2] else 0.23
    return round(base + (0.06 if scheduled else 0) + min(0.04, row.workshop_priority / 200), 5)


def tolerance_mm(values):
    thickness, wobble = values[0], values[1]
    return round(0.04 if thickness is None or wobble is None else max(0.02, thickness / 1000 - wobble / 80), 4)
