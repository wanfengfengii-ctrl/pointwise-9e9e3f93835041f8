from dataclasses import dataclass

from guide_store import GuideError, MAX_TICK, NotFound, check_tick, identifier
from line.evidence import capture_event, find_captured_event


WAIT_TICKS = 3


@dataclass(frozen=True)
class DigitDeadline:
    digit_event_id: str
    event_id: str
    due_tick: int
    captured: bool


def initialize_deadlines(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS device.digit_deadlines (
            call_id TEXT NOT NULL,
            digit_event_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            digit_position INTEGER NOT NULL,
            due_tick INTEGER NOT NULL,
            captured INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (call_id, digit_event_id)
        )
    ''')
    db.execute('''
        CREATE INDEX IF NOT EXISTS device.deadlines_by_tick
        ON digit_deadlines (call_id, captured, due_tick, digit_position)
    ''')


def schedule_deadline(db, digit_event):
    if digit_event.tick > MAX_TICK - WAIT_TICKS:
        raise GuideError('digit tick leaves no room for its deadline')
    deadline = DigitDeadline(digit_event.event_id, f'deadline:{digit_event.event_id}',
                             digit_event.tick + WAIT_TICKS, False)
    db.execute('''
        INSERT INTO device.digit_deadlines
            (call_id, digit_event_id, event_id, digit_position, due_tick)
        VALUES (?, ?, ?, ?, ?)
    ''', (digit_event.call_id, deadline.digit_event_id, deadline.event_id,
          digit_event.position, deadline.due_tick))
    return deadline


def _deadline(row):
    return DigitDeadline(row['digit_event_id'], row['event_id'], row['due_tick'],
                         bool(row['captured']))


def _record_deadline(db, call_id, deadline):
    event = capture_event(db, call_id, deadline.event_id, 'deadline', deadline.due_tick,
                          {'digit_event_id': deadline.digit_event_id})
    db.execute('''
        UPDATE device.digit_deadlines SET captured = 1
        WHERE call_id = ? AND digit_event_id = ?
    ''', (call_id, deadline.digit_event_id))
    return event


def capture_deadlines_before(db, call_id, tick):
    check_tick(tick)
    rows = db.execute('''
        SELECT digit_event_id, event_id, due_tick, captured FROM device.digit_deadlines
        WHERE call_id = ? AND captured = 0 AND due_tick < ?
        ORDER BY due_tick, digit_position
    ''', (call_id, tick)).fetchall()
    for row in rows:
        _record_deadline(db, call_id, _deadline(row))


def capture_due_deadline(db, call_id, digit_event_id, tick):
    identifier(call_id, 'call_id')
    identifier(digit_event_id, 'digit_event_id')
    check_tick(tick)
    row = db.execute('''
        SELECT digit_event_id, event_id, due_tick, captured FROM device.digit_deadlines
        WHERE call_id = ? AND digit_event_id = ?
    ''', (call_id, digit_event_id)).fetchone()
    if row is None:
        raise NotFound(f'no deadline for {digit_event_id}')
    deadline = _deadline(row)
    if tick != deadline.due_tick:
        raise GuideError(f'deadline is scheduled at tick {deadline.due_tick}')
    if deadline.captured:
        return find_captured_event(db, call_id, deadline.event_id)
    capture_deadlines_before(db, call_id, tick)
    return _record_deadline(db, call_id, deadline)


def list_due_deadlines(db, call_id):
    identifier(call_id, 'call_id')
    rows = db.execute('''
        SELECT digit_event_id, event_id, due_tick, captured FROM device.digit_deadlines
        WHERE call_id = ? ORDER BY due_tick, digit_position
    ''', (call_id,))
    return [_deadline(row) for row in rows]
