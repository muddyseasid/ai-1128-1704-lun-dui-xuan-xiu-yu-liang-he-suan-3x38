from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AxleCard:
    key: str
    gauge_revision: int
    lathe_shed: str
    wheel_service: str
    measurement_at: datetime
    signed_at: datetime
    reserved_slot_until: datetime
    values: tuple[float | None, ...]
    machining_units: int
    workshop_priority: int
    axle_lock: bool
    gauge_approved: bool
    service_window: str

    @property
    def axle_card_identity(self) -> tuple[str, int]:
        return self.key, self.gauge_revision


@dataclass(frozen=True, slots=True)
class LatheGauge:
    key: str
    gauge_revision: int
    lathe_gauge_confirmed_at: datetime
    signed_at: datetime
    value: float


@dataclass(frozen=True, slots=True)
class AxleCardRejection:
    line: int
    key: str
    reason: str


@dataclass(frozen=True, slots=True)
class AxleCardIntake:
    records: tuple[AxleCard, ...]
    axle_card_rejections: tuple[AxleCardRejection, ...]
    axle_card_retries: int = 0
