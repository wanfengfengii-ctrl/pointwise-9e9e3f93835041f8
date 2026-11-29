from calls.lookup import get_call, replay_request, store_call_request
from catalog.publication import get_frozen_menu
from guide_store import Conflict, identifier
from line.digits import has_ambiguous_capture


def request_menu_switch(db, call_id, request_id, menu_id):
    identifier(menu_id, 'menu_id')
    arguments = {'menu_id': menu_id}
    replay = replay_request(db, call_id, request_id, 'switch', arguments)
    if replay is not None:
        return replay
    if get_call(db, call_id).status == 'ended':
        raise Conflict('call has ended')
    if has_ambiguous_capture(db, call_id):
        raise Conflict('menu switch cannot follow an ambiguous digit')
    get_frozen_menu(db, menu_id)
    result = {'call_id': call_id, 'request_id': request_id, 'menu_id': menu_id,
              'status': 'accepted', 'kind': 'switch'}
    return store_call_request(db, call_id, request_id, 'switch', arguments, result)
