import json
from dataclasses import dataclass

from guide_store import Conflict, NotFound, check_tick, encode, identifier


@dataclass(frozen=True)
class LineEvent:
    call_id: str
    event_id: str
    kind: str
    tick: int
    position: int
    data: dict


@dataclass(frozen=True)
class EvidenceWindow:
    confirmed: list[LineEvent]
    unconfirmed: list[LineEvent]
    known_through: int
    verified_through: int
    first_missing: int | None


def initialize_evidence(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS device.capture_heads (
            call_id TEXT PRIMARY KEY,
            tail INTEGER NOT NULL DEFAULT 0,
            tick INTEGER NOT NULL DEFAULT 0,
            stopped INTEGER NOT NULL DEFAULT 0
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS device.captured_events (
            call_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            tick INTEGER NOT NULL,
            position INTEGER NOT NULL,
            payload TEXT NOT NULL,
            PRIMARY KEY (call_id, event_id),
            UNIQUE (call_id, position)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS received_events (
            arrival INTEGER PRIMARY KEY,
            call_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            tick INTEGER NOT NULL,
            position INTEGER NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE (call_id, event_id),
            UNIQUE (call_id, position)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS evidence_ends (
            call_id TEXT PRIMARY KEY,
            position INTEGER NOT NULL
        )
    ''')


def _event(row):
    return LineEvent(row['call_id'], row['event_id'], row['kind'], row['tick'],
                     row['position'], json.loads(row['payload']))


def _event_values(event):
    return (event.call_id, event.event_id, event.kind, event.tick, event.position,
            encode(event.data))


def open_capture(db, call_id):
    db.execute('INSERT INTO device.capture_heads (call_id) VALUES (?)', (call_id,))


def _capture_head(db, call_id):
    identifier(call_id, 'call_id')
    row = db.execute('SELECT * FROM device.capture_heads WHERE call_id = ?',
                     (call_id,)).fetchone()
    if row is None:
        raise NotFound(f'unknown call {call_id}')
    return row


def find_captured_event(db, call_id, event_id):
    row = db.execute('''
        SELECT * FROM device.captured_events WHERE call_id = ? AND event_id = ?
    ''', (call_id, event_id)).fetchone()
    return _event(row) if row is not None else None


def capture_event(db, call_id, event_id, kind, tick, data):
    check_tick(tick)
    head = _capture_head(db, call_id)
    previous = find_captured_event(db, call_id, event_id)
    if previous is not None:
        if (previous.kind, previous.tick, previous.data) != (kind, tick, data):
            raise Conflict('event_id already has different arguments')
        return previous
    if head['stopped']:
        raise Conflict('call has ended')
    if tick < head['tick']:
        raise Conflict('line clock cannot go backwards')
    event = LineEvent(call_id, event_id, kind, tick, head['tail'] + 1, data)
    db.execute('INSERT INTO device.captured_events VALUES (?, ?, ?, ?, ?, ?)',
               _event_values(event))
    db.execute('UPDATE device.capture_heads SET tail = ?, tick = ? WHERE call_id = ?',
               (event.position, tick, call_id))
    return event


def export_report(db, call_id, event_id):
    _capture_head(db, call_id)
    event = find_captured_event(db, call_id, event_id)
    if event is None:
        raise NotFound(f'unknown captured event {event_id}')
    return event


def receive_event(db, report):
    row = db.execute('''
        SELECT * FROM received_events WHERE call_id = ? AND event_id = ?
    ''', (report.call_id, report.event_id)).fetchone()
    if row is not None:
        recorded = _event(row)
        if recorded != report:
            raise Conflict('report contradicts the event already received')
        return recorded
    boundary = db.execute('SELECT position FROM evidence_ends WHERE call_id = ?',
                          (report.call_id,)).fetchone()
    if boundary is not None and report.position > boundary['position']:
        raise Conflict('report lies beyond the call boundary')
    db.execute('''
        INSERT INTO received_events (call_id, event_id, kind, tick, position, payload)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', _event_values(report))
    return report


def get_evidence_window(db, call_id):
    reports = [_event(row) for row in db.execute('''
        SELECT * FROM received_events WHERE call_id = ? ORDER BY position
    ''', (call_id,))]
    boundary = db.execute('SELECT position FROM evidence_ends WHERE call_id = ?',
                          (call_id,)).fetchone()
    known_through = reports[-1].position if reports else 0
    if boundary is not None:
        known_through = max(known_through, boundary['position'])
    verified_through = 0
    for report in reports:
        if report.position != verified_through + 1:
            break
        verified_through = report.position
    missing = verified_through + 1 if verified_through < known_through else None
    return EvidenceWindow(reports[:verified_through], reports[verified_through:],
                          known_through, verified_through, missing)


def stop_capture(db, call_id, tick=None):
    head = _capture_head(db, call_id)
    final_tick = head['tick'] if tick is None else check_tick(tick)
    if head['stopped'] or final_tick < head['tick']:
        raise Conflict('line cannot close at that position')
    db.execute('UPDATE device.capture_heads SET stopped = 1, tick = ? WHERE call_id = ?',
               (final_tick, call_id))
    db.execute('INSERT INTO evidence_ends VALUES (?, ?)', (call_id, head['tail']))
    return {'position': head['tail'], 'tick': final_tick}
