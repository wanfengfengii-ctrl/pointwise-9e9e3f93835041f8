from calls.lookup import replay_request, store_call_request
from catalog.publication import get_frozen_menu
from guide_store import Conflict, identifier
from line.evidence import open_capture


def open_call(db, call_id, request_id, menu_id):
    identifier(menu_id, 'menu_id')
    arguments = {'menu_id': menu_id}
    replay = replay_request(db, call_id, request_id, 'open', arguments)
    if replay is not None:
        return replay
    if db.execute('SELECT 1 FROM calls WHERE call_id = ?', (call_id,)).fetchone():
        raise Conflict('call_id is already in use')
    get_frozen_menu(db, menu_id)
    db.execute('INSERT INTO calls (call_id, initial_menu_id) VALUES (?, ?)', (call_id, menu_id))
    open_capture(db, call_id)
    result = {'call_id': call_id, 'request_id': request_id, 'menu_id': menu_id,
              'status': 'accepted', 'kind': 'open'}
    return store_call_request(db, call_id, request_id, 'open', arguments, result)
