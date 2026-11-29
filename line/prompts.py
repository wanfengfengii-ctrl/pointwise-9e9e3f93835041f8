from dataclasses import dataclass

from calls.lookup import get_call, get_call_request
from catalog.publication import get_frozen_menu
from guide_store import Conflict, NotFound, check_tick, identifier
from line.deadlines import capture_deadlines_before
from line.evidence import capture_event
from line.rounds import MenuRound, get_round_for_request, record_prompt_round


@dataclass(frozen=True)
class PromptPlayback:
    round: MenuRound
    audio_id: str


def play_menu_prompt(db, call_id, request_id, event_id, tick):
    identifier(event_id, 'event_id')
    check_tick(tick)
    get_call(db, call_id)
    request = get_call_request(db, call_id, request_id)
    if request is None or request.kind not in {'open', 'switch'}:
        raise NotFound(f'unknown prompt request {request_id}')
    menu = get_frozen_menu(db, request.arguments['menu_id'])
    existing = get_round_for_request(db, call_id, request_id)
    if existing is not None:
        if (existing.event_id, existing.start_tick) != (event_id, tick):
            raise Conflict('prompt request already rang with different arguments')
        return PromptPlayback(existing, menu.prompt_audio_id)
    capture_deadlines_before(db, call_id, tick)
    report = capture_event(db, call_id, event_id, 'prompt', tick, {
        'request_id': request_id,
        'menu_id': menu.menu_id,
        'round_id': f'round:{request_id}',
        'audio_id': menu.prompt_audio_id,
    })
    return PromptPlayback(record_prompt_round(db, report), menu.prompt_audio_id)


def get_prompt_playback(db, call_id, request_id):
    get_call(db, call_id)
    identifier(request_id, 'request_id')
    round_ = get_round_for_request(db, call_id, request_id)
    if round_ is None:
        raise NotFound(f'no first sound for request {request_id}')
    return PromptPlayback(round_, get_frozen_menu(db, round_.menu_id).prompt_audio_id)
