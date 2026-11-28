import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

LATHE_CERTIFICATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS releases (
    version INTEGER PRIMARY KEY,
    document TEXT UNIQUE NOT NULL,
    issued_at TEXT NOT NULL,
    operator TEXT NOT NULL,
    budget INTEGER NOT NULL CHECK(budget >= 0),
    item_count INTEGER NOT NULL CHECK(item_count > 0),
    body TEXT NOT NULL,
    previous_document TEXT REFERENCES releases(document)
);
"""


class LatheCertificate:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute(LATHE_CERTIFICATE_SCHEMA)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        with closing(db):
            db.execute('PRAGMA foreign_keys=ON')
            db.row_factory = sqlite3.Row
            yield db

    @contextmanager
    def transaction(self):
        with self.connection() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db


def version(db):
    row = db.execute('SELECT version FROM releases ORDER BY version DESC LIMIT 1').fetchone()
    return int(row[0]) if row else 0
