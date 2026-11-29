from calls.lookup import get_call, replay_request, store_call_request
from guide_store import Conflict, check_tick
from line.deadlines import capture_deadlines_before
from line.evidence import stop_capture


def hang_up_call(db, call_id, request_id, tick=None):
    if tick is not None:
        check_tick(tick)
    arguments = {'tick': tick}
    replay = replay_request(db, call_id, request_id, 'hangup', arguments)
    if replay is not None:
        return replay
    if get_call(db, call_id).status == 'ended':
        raise Conflict('call has ended')
    if tick is not None:
        capture_deadlines_before(db, call_id, tick)
    boundary = stop_capture(db, call_id, tick)
    db.execute('UPDATE calls SET end_position = ?, end_tick = ? WHERE call_id = ?',
               (boundary['position'], boundary['tick'], call_id))
    result = {'call_id': call_id, 'request_id': request_id, 'status': 'ended',
              'boundary': boundary}
    return store_call_request(db, call_id, request_id, 'hangup', arguments, result)


def get_close_boundary(db, call_id):
    call = get_call(db, call_id)
    if call.end_position is None:
        return None
    row = db.execute('SELECT end_tick FROM calls WHERE call_id = ?', (call_id,)).fetchone()
    return {'position': call.end_position, 'tick': row['end_tick']}
