def freshness(readings):
    """Wheel-axle planning must separate late arrival revisions from a normal entry."""
    result = {'within_hour': [], 'late': []}
    for row in readings:
        if row.phase != 'current':
            continue
        lag = (row.received_at - row.observed_at).total_seconds() / 3600
        bucket = 'within_hour' if lag <= 1 else 'late'
        result[bucket].append({'key': row.key, 'lag_hours': round(lag, 3)})
    return result


def bay_ledger(rows):
    """Lathe bays count paired work as one job but retain every axle's own demand."""
    ledger = {}
    for item in rows:
        area = ledger.setdefault(item['area'], {'scheduled': 0, 'held': 0, 'queued': 0, 'units': 0})
        area[item['status']] += 1
        if item['status'] == 'scheduled':
            area['units'] += item['demand']
    return ledger
