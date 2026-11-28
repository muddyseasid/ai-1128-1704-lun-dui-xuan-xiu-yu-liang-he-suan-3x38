from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readout:
    pairing_sheet_selected: int
    exposed: int
    missed: int
    held_exposure: int
    value: float
    per_group: dict

    def json(self):
        return {'selected': self.pairing_sheet_selected, 'exposed': self.exposed, 'missed': self.missed,
                'held_exposure': self.held_exposure, 'value': self.value, 'cohorts': self.per_group}


@dataclass(frozen=True, slots=True)
class Comparison:
    rim_measurement_model: Readout
    rim_measurement_baseline: Readout
    lost: tuple[str, ...]
    gained: tuple[str, ...]

    def json(self):
        return {'model': self.rim_measurement_model.json(), 'baseline': self.rim_measurement_baseline.json(), 'lost': self.lost,
                'gained': self.gained, 'delta': round(self.rim_measurement_model.value - self.rim_measurement_baseline.value, 4)}
