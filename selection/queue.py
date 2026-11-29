from dataclasses import dataclass


@dataclass(frozen=True)
class QueuedSelection:
    call_id: str
    selection_id: str
    position: int


def initialize_play_queue(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS play_queue (
            call_id TEXT NOT NULL,
            selection_id TEXT NOT NULL,
            position INTEGER NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (call_id, selection_id),
            UNIQUE (call_id, position)
        )
    ''')
    db.execute('''
        CREATE INDEX IF NOT EXISTS play_queue_head
        ON play_queue (call_id, acknowledged, position)
    ''')


def enqueue_selection(db, decision):
    db.execute('''
        INSERT INTO play_queue (call_id, selection_id, position) VALUES (?, ?, ?)
        ON CONFLICT(call_id, selection_id) DO NOTHING
    ''', (decision.call_id, decision.selection_id, decision.position))


def get_next_queued_selection(db, call_id):
    row = db.execute('''
        SELECT call_id, selection_id, position FROM play_queue
        WHERE call_id = ? AND acknowledged = 0 ORDER BY position LIMIT 1
    ''', (call_id,)).fetchone()
    return QueuedSelection(**dict(row)) if row is not None else None


def acknowledge_playback(db, queued):
    db.execute('''
        UPDATE play_queue SET acknowledged = 1 WHERE call_id = ? AND selection_id = ?
    ''', (queued.call_id, queued.selection_id))


def count_unacknowledged(db, call_id):
    return db.execute('''
        SELECT COUNT(*) FROM play_queue WHERE call_id = ? AND acknowledged = 0
    ''', (call_id,)).fetchone()[0]
