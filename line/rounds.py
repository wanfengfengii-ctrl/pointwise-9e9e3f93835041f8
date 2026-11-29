from dataclasses import dataclass


@dataclass(frozen=True)
class MenuRound:
    call_id: str
    round_id: str
    request_id: str
    menu_id: str
    event_id: str
    start_tick: int
    start_position: int


def initialize_rounds(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS device.menu_rounds (
            call_id TEXT NOT NULL,
            round_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            menu_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            start_tick INTEGER NOT NULL,
            start_position INTEGER NOT NULL,
            PRIMARY KEY (call_id, request_id),
            UNIQUE (call_id, round_id)
        )
    ''')


def round_from_prompt_event(event):
    return MenuRound(event.call_id, event.data['round_id'], event.data['request_id'],
                     event.data['menu_id'], event.event_id, event.tick, event.position)


def record_prompt_round(db, event):
    round_ = round_from_prompt_event(event)
    db.execute('INSERT INTO device.menu_rounds VALUES (?, ?, ?, ?, ?, ?, ?)',
               (round_.call_id, round_.round_id, round_.request_id, round_.menu_id,
                round_.event_id, round_.start_tick, round_.start_position))
    return round_


def get_round_for_request(db, call_id, request_id):
    row = db.execute('''
        SELECT * FROM device.menu_rounds WHERE call_id = ? AND request_id = ?
    ''', (call_id, request_id)).fetchone()
    return MenuRound(**dict(row)) if row is not None else None
