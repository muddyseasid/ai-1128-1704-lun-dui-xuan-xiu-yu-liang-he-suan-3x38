from dataclasses import dataclass

from ..turning_signals.contracts import AxleCardFeatureVector, AxleCardFeatureReference


@dataclass(frozen=True, slots=True)
class RimMeasurement:
    key: str
    value: float
    rim_measurement_baseline: float
    feature_evidence: AxleCardFeatureVector
    effects: tuple[tuple[str, float], ...]

    def display(self):
        return {
            'estimate': round(self.value, 4), 'baseline': round(self.rim_measurement_baseline, 4),
            'effects': [{'signal': name, 'delta': round(value, 4)} for name, value in self.effects],
            **self.feature_evidence.evidence(),
        }


@dataclass(frozen=True, slots=True)
class RimMeasurementFit:
    rim_measurement_estimator: object
    axle_card_reference: AxleCardFeatureReference
    pooled: float
    rim_measurement_group_reference: dict[str, float]
    rim_measurement_training_size: int

    def baseline_for(self, wheel_service):
        return self.rim_measurement_group_reference.get(wheel_service, self.pooled)


def names(axle_cards):
    return tuple(signal[0] for signal in SIGNALS)
