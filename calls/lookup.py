import json
from dataclasses import dataclass

from guide_store import Conflict, NotFound, encode, identifier


@dataclass(frozen=True)
class CallSnapshot:
    call_id: str
    initial_menu_id: str
    status: str
    end_position: int | None


@dataclass(frozen=True)
class CallRequest:
    call_id: str
    request_id: str
    kind: str
    arguments: dict
    result: dict


def initialize_calls(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS calls (
            call_id TEXT PRIMARY KEY,
            initial_menu_id TEXT NOT NULL,
            end_position INTEGER,
            end_tick INTEGER
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS call_requests (
            request_order INTEGER PRIMARY KEY,
            call_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            arguments TEXT NOT NULL,
            result TEXT NOT NULL,
            UNIQUE (call_id, request_id)
        )
    ''')


def get_call(db, call_id):
    identifier(call_id, 'call_id')
    row = db.execute('SELECT * FROM calls WHERE call_id = ?', (call_id,)).fetchone()
    if row is None:
        raise NotFound(f'unknown call {call_id}')
    status = 'active' if row['end_position'] is None else 'ended'
    return CallSnapshot(call_id, row['initial_menu_id'], status, row['end_position'])


def get_call_request(db, call_id, request_id):
    identifier(call_id, 'call_id')
    identifier(request_id, 'request_id')
    row = db.execute('''
        SELECT kind, arguments, result FROM call_requests
        WHERE call_id = ? AND request_id = ?
    ''', (call_id, request_id)).fetchone()
    if row is None:
        return None
    return CallRequest(call_id, request_id, row['kind'], json.loads(row['arguments']),
                       json.loads(row['result']))


def replay_request(db, call_id, request_id, kind, arguments):
    request = get_call_request(db, call_id, request_id)
    if request is None:
        return None
    if request.kind != kind or request.arguments != arguments:
        raise Conflict('request_id already has different arguments')
    return request.result


def store_call_request(db, call_id, request_id, kind, arguments, result):
    db.execute('''
        INSERT INTO call_requests (call_id, request_id, kind, arguments, result)
        VALUES (?, ?, ?, ?, ?)
    ''', (call_id, request_id, kind, encode(arguments), encode(result)))
    return result


def list_pending_prompt_requests(db, call_id):
    if get_call(db, call_id).status == 'ended':
        return []
    rows = db.execute('''
        SELECT request.result FROM call_requests AS request
        LEFT JOIN device.menu_rounds AS round
          ON round.call_id = request.call_id AND round.request_id = request.request_id
        WHERE request.call_id = ? AND request.kind IN ('open', 'switch')
          AND round.request_id IS NULL
        ORDER BY request.request_order
    ''', (call_id,))
    return [json.loads(row['result']) for row in rows]
