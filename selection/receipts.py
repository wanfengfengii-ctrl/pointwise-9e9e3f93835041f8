from dataclasses import astuple, dataclass


@dataclass(frozen=True)
class PlaybackReceipt:
    call_id: str
    selection_id: str
    actual_order: int
    round_id: str
    menu_id: str
    code: str
    exhibit_id: str
    revision_id: str
    audio_id: str


def initialize_receipts(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS actual_plays (
            call_id TEXT NOT NULL,
            selection_id TEXT NOT NULL,
            actual_order INTEGER NOT NULL,
            round_id TEXT NOT NULL,
            menu_id TEXT NOT NULL,
            code TEXT NOT NULL,
            exhibit_id TEXT NOT NULL,
            revision_id TEXT NOT NULL,
            audio_id TEXT NOT NULL,
            PRIMARY KEY (call_id, selection_id),
            UNIQUE (call_id, actual_order)
        )
    ''')


def get_playback_receipt(db, call_id, selection_id):
    row = db.execute('SELECT * FROM actual_plays WHERE call_id = ? AND selection_id = ?',
                     (call_id, selection_id)).fetchone()
    return PlaybackReceipt(**dict(row)) if row is not None else None


def record_actual_play(db, decision):
    existing = get_playback_receipt(db, decision.call_id, decision.selection_id)
    if existing is not None:
        return existing
    order = db.execute('''
        SELECT COALESCE(MAX(actual_order), 0) + 1 FROM actual_plays WHERE call_id = ?
    ''', (decision.call_id,)).fetchone()[0]
    receipt = PlaybackReceipt(decision.call_id, decision.selection_id, order, decision.round_id,
                              decision.menu_id, decision.code, decision.exhibit_id,
                              decision.revision_id, decision.audio_id)
    db.execute('INSERT INTO actual_plays VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', astuple(receipt))
    return receipt


def list_actual_plays(db, call_id):
    return [PlaybackReceipt(**dict(row)) for row in db.execute('''
        SELECT * FROM actual_plays WHERE call_id = ? ORDER BY actual_order
    ''', (call_id,))]
