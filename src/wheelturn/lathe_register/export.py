import csv
import io
import json
from hashlib import sha256


def canonical(document):
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def digest(document):
    return sha256(bytes(canonical(document), 'utf-8')).hexdigest()


def spreadsheet(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def export_pairing_sheet_csv(pairing_sheet):
    sheet = io.StringIO(newline='')
    dispatch_csv = csv.writer(sheet)
    dispatch_csv.writerow(['单据', '片区', '分类', '状态', '原因', '车削余量/mm', '成对工位',
                           '渠道用量', '留置条件', '量具复测', '同轴镟修设计余量'])
    for work_order in pairing_sheet['rows']:
        evidence = work_order.get('operational_evidence', {})
        breakdown = evidence.get('quantities', {})
        measurements = ' / '.join(f'{name}={amount:g}' for name, amount in breakdown.items())
        row = (work_order['key'], work_order['area'], work_order['cohort'], work_order['status'], work_order['reason'],
               work_order['forecast'], work_order['demand'], '/'.join(map(str, work_order['costs'])), work_order['rule'],
               work_order['costs'][2], measurements)
        dispatch_csv.writerow(tuple(map(spreadsheet, row)))
    return '\ufeff' + sheet.getvalue()


def compare_plans(first, second):
    before = {entry['key']: entry for entry in first['rows']}
    after = {entry['key']: entry for entry in second['rows']}
    changes = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        changed = sorted(field for field in set(old or ()) | set(new or ()) if (old or {}).get(field) != (new or {}).get(field))
        changes.append({'key': key, 'fields': changed, 'previous': old['status'] if old else None,
                        'current': new['status'] if new else None})
    return changes


def lathe_certificate_signed_summary(lathe_certificate_entry, pairing_sheet):
    rows = pairing_sheet['rows']
    return {
        'version': lathe_certificate_entry['version'], 'document': lathe_certificate_entry['document'], 'operator': lathe_certificate_entry['operator'],
        'issued_at': lathe_certificate_entry['issued_at'], 'budget': lathe_certificate_entry['budget'],
        'status_counts': {status: sum(row['status'] == status for row in rows) for status in ('scheduled', 'queued', 'held')},
        'areas': len({row['area'] for row in rows}), 'replayed': lathe_certificate_entry['replay'],
    }
