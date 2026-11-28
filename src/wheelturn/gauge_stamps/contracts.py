from dataclasses import dataclass
from datetime import datetime, timedelta

from ..axle_cards.contracts import AxleCard, LatheGauge


@dataclass(frozen=True, slots=True)
class WheelCardEditionWindow:
    pairing_check_holdout_start: datetime
    pairing_check_holdout_end: datetime
    wheel_card_edition_frozen_at: datetime
    embargo_hours: int

    def __post_init__(self):
        dates = (self.pairing_check_holdout_start, self.pairing_check_holdout_end, self.wheel_card_edition_frozen_at)
        if any(point.utcoffset() is None for point in dates):
            raise ValueError('window_timezone_required')
        if not self.pairing_check_holdout_start < self.pairing_check_holdout_end <= self.wheel_card_edition_frozen_at or self.embargo_hours < 0:
            raise ValueError('window_order')

    @property
    def rim_measurement_fit_end(self):
        return self.pairing_check_holdout_start - timedelta(hours=self.embargo_hours)


@dataclass(frozen=True, slots=True)
class AxleCardEvidence:
    axle_card: AxleCard
    lathe_gauge: LatheGauge

    @property
    def target(self):
        return self.lathe_gauge.value


@dataclass(frozen=True, slots=True)
class AxleCardWindowedPopulation:
    rim_measurement_training: tuple[AxleCardEvidence, ...]
    pairing_check_holdout: tuple[AxleCardEvidence, ...]
    active_axle_cards: tuple[AxleCard, ...]
    excluded: dict[str, int]
    wheel_card_edition_window: WheelCardEditionWindow

    def counts(self):
        return {
            'training': len(self.rim_measurement_training), 'holdout': len(self.pairing_check_holdout),
            'current': len(self.active_axle_cards), 'excluded': dict(sorted(self.excluded.items())),
        }
