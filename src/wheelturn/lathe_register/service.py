import json
from datetime import datetime, timezone

from .contracts import PublishError, LatheCertificateEntry, StalePlan
from .export import canonical, digest
from .storage import LatheCertificate, version

HEAD = 'version, document, issued_at, operator, budget, item_count'


def active_axle_cards(lathe_certificate: LatheCertificate):
    with lathe_certificate.connection() as database:
        return version(database)


def lathe_certificate_history(lathe_certificate: LatheCertificate, limit=30, before=None):
    if not 1 <= limit <= 100 or (before is not None and before < 1):
        raise PublishError('invalid_history_window')
    with lathe_certificate.connection() as database:
        if before is None:
            rows = database.execute(f'SELECT {HEAD} FROM releases ORDER BY version DESC LIMIT ?', (limit,)).fetchall()
        else:
            rows = database.execute(f'SELECT {HEAD} FROM releases WHERE version < ? ORDER BY version DESC LIMIT ?',
                                    (before, limit)).fetchall()
    return [LatheCertificateEntry(**dict(record)).present() for record in rows]


def read_lathe_certificate(lathe_certificate: LatheCertificate, requested):
    with lathe_certificate.connection() as database:
        row = database.execute(f'SELECT {HEAD}, body FROM releases WHERE version = ?', (requested,)).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    document = json.loads(metadata.pop('body'))
    if digest(document) != metadata['document']:
        raise PublishError('receipt_checksum_disagreement')
    return {'release': LatheCertificateEntry(**metadata).present(), 'plan': document}


def sign_pairing_sheet(lathe_certificate: LatheCertificate, pairing_sheet, claimed_digest, expected_version, operator):
    operator = operator.strip()
    if not operator or len(operator) > 40 or not operator.isprintable():
        raise PublishError('invalid_operator')
    fingerprint = digest(pairing_sheet)
    if claimed_digest != fingerprint:
        raise StalePlan('plan_changed')
    scheduled = sum(row['status'] == 'scheduled' for row in pairing_sheet['rows'])
    if scheduled == 0:
        raise PublishError('nothing_to_publish')
    body = canonical(pairing_sheet)
    with lathe_certificate.transaction() as database:
        existing = database.execute(f'SELECT {HEAD} FROM releases WHERE document = ?', (fingerprint,)).fetchone()
        if existing:
            return LatheCertificateEntry(**dict(existing), replay=True).present()
        latest = version(database)
        if latest != expected_version:
            raise StalePlan('register_changed')
        lathe_certificate_entry = LatheCertificateEntry(latest + 1, fingerprint, datetime.now(timezone.utc).isoformat(), operator, pairing_sheet['budget'], scheduled)
        prior = database.execute('SELECT document FROM releases WHERE version = ?', (latest,)).fetchone()
        previous_hash = prior['document'] if prior else None
        database.execute(f'INSERT INTO releases ({HEAD}, body, previous_document) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (lathe_certificate_entry.version, fingerprint, lathe_certificate_entry.issued_at, operator, pairing_sheet['budget'],
                          scheduled, body, previous_hash))
    return lathe_certificate_entry.present()


def compare_lathe_certificate_entries(lathe_certificate, left_version, right_version):
    from .export import compare_plans
    left, right = read_lathe_certificate(lathe_certificate, left_version), read_lathe_certificate(lathe_certificate, right_version)
    if left is None or right is None:
        return None
    return {'from': left['release'], 'to': right['release'], 'changed': compare_plans(left['plan'], right['plan'])}


def summarize_lathe_certificate(lathe_certificate, version_number):
    from .export import lathe_certificate_signed_summary
    data = read_lathe_certificate(lathe_certificate, version_number)
    return None if data is None else lathe_certificate_signed_summary(data['release'], data['plan'])
