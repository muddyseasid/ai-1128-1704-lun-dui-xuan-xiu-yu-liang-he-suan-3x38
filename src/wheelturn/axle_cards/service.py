from collections import defaultdict
import csv
from io import StringIO
from itertools import groupby
from operator import attrgetter
from pathlib import Path

from .contracts import AxleCardIntake, AxleCardRejection
from .csvio import READING_FIELDS, RECEIPT_FIELDS, axle_card_csv_stream, inbound_key, parse_lathe_gauge, parse_axle_card, axle_card_layout_matches


def _decode(text, axle_card_columns, decode, receipt_book=False):
    table = axle_card_csv_stream(StringIO(text), axle_card_columns)
    good, invalid = [], []
    try:
        for cells in table:
            record_id = inbound_key(cells)
            if not axle_card_layout_matches(cells):
                invalid.append(AxleCardRejection(table.line_num, record_id, 'invalid_columns'))
                continue
            try:
                good.append((table.line_num, decode(cells)))
            except ValueError as failure:
                invalid.append(AxleCardRejection(table.line_num, record_id, str(failure)))
    except csv.Error as failure:
        kind = 'malformed_receipts' if receipt_book else 'malformed_csv'
        raise ValueError(f'{kind} at line {table.line_num}') from failure
    return good, invalid


def _resolve_release(revisions):
    approved, inconsistent = [], []
    retry_count = 0
    for _, lines in groupby(revisions, key=lambda pair: pair[1].gauge_revision):
        first_line, claimed = next(lines)
        dissent_found = False
        for line, contender in lines:
            if dissent_found or contender != claimed:
                if not dissent_found:
                    inconsistent.append(AxleCardRejection(first_line, claimed.key, 'conflicting_revision'))
                dissent_found = True
                inconsistent.append(AxleCardRejection(line, contender.key, 'conflicting_revision'))
            else:
                retry_count += 1
        if not dissent_found:
            approved.append(claimed)
    return approved if not inconsistent else [], inconsistent, retry_count


def import_axle_cards(text):
    entries, invalid = _decode(text, READING_FIELDS, parse_axle_card)
    ledgers = defaultdict(list)
    for ticket_line, axle_card in entries:
        ledgers[axle_card.key].append((ticket_line, axle_card))
    verified = []
    repeated = 0
    for key in sorted(ledgers):
        ordered = sorted(ledgers[key], key=lambda pair: pair[1].gauge_revision)
        accepted, axle_card_rejections, axle_card_retries = _resolve_release(ordered)
        verified.extend(accepted)
        invalid.extend(axle_card_rejections)
        repeated += axle_card_retries
    return AxleCardIntake(tuple(verified), tuple(sorted(invalid, key=attrgetter('line'))), repeated)


def import_lathe_gauges(text):
    valid, axle_card_rejections = _decode(text, RECEIPT_FIELDS, parse_lathe_gauge, receipt_book=True)
    return tuple(result for _, result in valid), tuple(axle_card_rejections)


def load_axle_card_packet(directory: Path):
    release_book = directory.joinpath('axle_cards.csv').read_text(encoding='utf-8')
    result_book = directory.joinpath('gauge_stamps_receipts.csv').read_text(encoding='utf-8')
    confirmed, failures = import_lathe_gauges(result_book)
    return import_axle_cards(release_book), confirmed, failures
