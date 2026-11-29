import json
from dataclasses import dataclass

from guide_store import NotFound


@dataclass(frozen=True)
class SealedReview:
    review_id: str
    call_id: str
    entries: list[dict]
    status: str = 'sealed'


def initialize_reviews(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS sealed_reviews (
            review_id TEXT PRIMARY KEY,
            call_id TEXT NOT NULL UNIQUE,
            entries_json TEXT NOT NULL
        )
    ''')


def _sealed(row):
    return SealedReview(row['review_id'], row['call_id'], json.loads(row['entries_json']))


def get_sealed_review(db, review_id):
    row = db.execute('SELECT * FROM sealed_reviews WHERE review_id = ?', (review_id,)).fetchone()
    if row is None:
        raise NotFound(f'unknown review {review_id}')
    return _sealed(row)


def find_review_for_call(db, call_id):
    row = db.execute('SELECT * FROM sealed_reviews WHERE call_id = ?', (call_id,)).fetchone()
    return _sealed(row) if row is not None else None
