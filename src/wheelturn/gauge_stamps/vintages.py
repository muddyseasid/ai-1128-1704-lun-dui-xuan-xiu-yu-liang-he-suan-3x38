from collections import defaultdict


def index_axle_cards(axle_cards):
    ledger = defaultdict(list)
    for item in axle_cards:
        ledger[item.key].append(item)
    for entries in ledger.values():
        entries.sort(key=lambda item: item.gauge_revision, reverse=True)
    return ledger


def axle_card_available_at(versions, moment):
    for pairing_sheet_candidate in versions:
        if pairing_sheet_candidate.signed_at <= moment and pairing_sheet_candidate.measurement_at <= moment:
            return pairing_sheet_candidate
    return None


def axle_card_first_arrival(versions):
    return min(versions, key=lambda item: (item.signed_at, item.gauge_revision))


def lathe_gauge_index(lathe_gauges):
    ledger = defaultdict(list)
    for result in lathe_gauges:
        ledger[result.key, result.gauge_revision].append(result)
    return {key: sorted(values, key=lambda item: (item.signed_at, item.lathe_gauge_confirmed_at, item.value))
            for key, values in ledger.items()}


def match_lathe_gauge(record, results, horizon):
    pairing_sheet_candidates = results.get(record.axle_card_identity)
    if pairing_sheet_candidates is None:
        return None, 'no_receipt'
    arrived = [item for item in pairing_sheet_candidates if item.signed_at <= horizon]
    if not arrived:
        return None, 'late_receipt'
    valid = [item for item in arrived if item.lathe_gauge_confirmed_at > record.measurement_at]
    if not valid:
        return None, 'premature_receipt'
    if len({item.value for item in valid}) != 1:
        return None, 'conflicting_receipts'
    return valid[-1], None
