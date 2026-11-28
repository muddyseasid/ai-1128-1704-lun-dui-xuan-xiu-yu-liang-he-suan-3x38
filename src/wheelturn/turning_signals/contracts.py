"""Stable data objects shared by ingestion, prediction and rehearsal."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Scale:
    center: float
    span: float
    lower: float
    upper: float
    nonmissing: int

    def position(self, raw: float) -> float:
        return (raw - self.center) / self.span

    def covers(self, raw: float) -> bool:
        return self.lower <= raw <= self.upper


@dataclass(frozen=True, slots=True)
class AxleCardFeatureVector:
    vector: tuple[float, ...]
    missing: tuple[str, ...]
    rim_measurement_out_of_reference: tuple[str, ...]
    rim_measurement_known_group: bool
    rim_measurement_group_support: int

    def evidence(self):
        return {'missing': list(self.missing), 'extrapolated': list(self.rim_measurement_out_of_reference),
                'cohort_known': self.rim_measurement_known_group, 'group_support': self.rim_measurement_group_support}


@dataclass(frozen=True, slots=True)
class AxleCardFeatureReference:
    axle_card_scales: tuple[Scale, ...]
    support: dict[str, int]
    names: tuple[str, ...]
