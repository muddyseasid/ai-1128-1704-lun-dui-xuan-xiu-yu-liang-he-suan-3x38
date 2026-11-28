import csv
from datetime import datetime, timezone
from math import isfinite
from unicodedata import normalize

from .contracts import AxleCard, LatheGauge
from ..settings import SIGNALS, COHORTS, CLASSIFIER

FIELDS = tuple(field[0] for field in SIGNALS)
BASE_FIELDS = (
    'key', 'revision', 'area', 'cohort', 'observed_at', 'received_at', 'due_at',
    'demand', 'impact', 'locked', 'clearance', 'phase',
)
READING_FIELDS = (*BASE_FIELDS, *FIELDS)
RECEIPT_FIELDS = ('key', 'revision', 'confirmed_at', 'received_at', 'value')


NATIVE_READING_COLUMNS = ('wheelset_card', 'gauge_revision', 'lathe_shed', 'wheel_service', 'measurement_at', 'signed_at', 'reserved_slot_until', 'machining_units', 'workshop_priority', 'axle_lock', 'gauge_approved', 'service_window') + FIELDS
NATIVE_RECEIPT_COLUMNS = ('wheelset_card', 'gauge_revision', 'finished_at', 'gauge_received', 'remaining_mm')


def instant(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip())
    if value.utcoffset() is None:
        raise ValueError('timezone_required')
    return value.astimezone(timezone.utc)


def unsigned(text: str, low: int, high: int, label: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(label) from exc
    if not low <= value <= high:
        raise ValueError(label)
    return value


def flag(token: str) -> bool:
    value = token.strip().lower()
    if value not in {'yes', 'no'}:
        raise ValueError('invalid_flag')
    return value == 'yes'


def number(raw: str) -> float:
    value = float(normalize('NFKC', raw.strip()))
    if not isfinite(value):
        raise ValueError('nonfinite_measurement')
    return value


def _reading_cells(row):
    mapped = {}
    for input_name, native_name in zip(READING_FIELDS, NATIVE_READING_COLUMNS, strict=True):
        mapped[native_name] = row[input_name]
    return mapped


def _result_cells(row):
    return {
        'wheelset_card': row['key'],
        'gauge_revision': row['revision'],
        'finished_at': row['confirmed_at'],
        'gauge_received': row['received_at'],
        'remaining_mm': row['value'],
    }


def _signal(token, label, low, high):
    text = token.strip()
    if text in ('', 'NA', 'NULL'):
        return None
    measured = number(text)
    if low <= measured <= high:
        return measured
    raise ValueError(f'outside_range:{label}')


def parse_axle_card(row: dict[str, str]) -> AxleCard:
    cells = row if 'wheelset_card' in row else _reading_cells(row)
    key, lathe_shed = cells['wheelset_card'].strip(), cells['lathe_shed'].strip()
    if not key or not lathe_shed or len(key) > 48 or any(c in key for c in '\r\n\t'):
        raise ValueError('invalid_ticket_key')
    service_window = cells['service_window']
    if service_window not in {'history', 'current'}:
        raise ValueError('invalid_phase')
    axle_card_observed, axle_card_received, due = (instant(cells[name]) for name in ('measurement_at', 'signed_at', 'reserved_slot_until'))
    if axle_card_received < axle_card_observed or due <= axle_card_observed:
        raise ValueError('invalid_date_order')
    profile_mm = _signal(row['profile_mm'], 'profile_mm', 18.0, 35.0)
    out_of_round = _signal(row['out_of_round'], 'out_of_round', 0.0, 2.0)
    service_km = _signal(row['service_km'], 'service_km', 4.0, 90.0)
    wheel_service = cells['wheel_service'].strip()
    if not wheel_service:
        raise ValueError('missing_cohort')
    if service_window == 'history' and wheel_service not in COHORTS:
        raise ValueError('unknown_training_cohort')
    return AxleCard(
        key=key, gauge_revision=unsigned(cells['gauge_revision'], 1, 999, 'invalid_revision'),
        lathe_shed=lathe_shed, wheel_service=wheel_service, measurement_at=axle_card_observed, signed_at=axle_card_received, reserved_slot_until=due,
        values=(profile_mm, out_of_round, service_km), machining_units=unsigned(cells['machining_units'], 1, 24, 'invalid_demand'),
        workshop_priority=unsigned(cells['workshop_priority'], 1, 9, 'invalid_impact'), axle_lock=flag(cells['axle_lock']),
        gauge_approved=flag(cells['gauge_approved']), service_window=service_window,
    )


def parse_lathe_gauge(row: dict[str, str]) -> LatheGauge:
    cells = row if 'wheelset_card' in row else _result_cells(row)
    key = cells['wheelset_card'].strip()
    confirmed, axle_card_received = (instant(cells[field]) for field in ('finished_at', 'gauge_received'))
    value = number(cells['remaining_mm'])
    if not key or axle_card_received < confirmed or value < 0 or (CLASSIFIER and value not in (0, 1)):
        raise ValueError('invalid_receipt')
    return LatheGauge(key, unsigned(cells['gauge_revision'], 1, 999, 'invalid_revision'), confirmed, axle_card_received, value)


def axle_card_csv_stream(lines, axle_card_columns):
    reader = csv.DictReader(lines, strict=True)
    if not reader.fieldnames:
        raise ValueError('empty_file')
    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')
    fields = reader.fieldnames
    if len(fields) != len(set(fields)):
        raise ValueError('invalid_header')
    native = NATIVE_READING_COLUMNS if axle_card_columns == READING_FIELDS else NATIVE_RECEIPT_COLUMNS
    if set(fields) not in (set(native), set(axle_card_columns)):
        raise ValueError('invalid_header')
    return reader


def axle_card_layout_matches(row):
    return None not in row and all(value is not None for value in row.values())


def inbound_key(row):
    return row.get('wheelset_card') or row.get('key') or ''
