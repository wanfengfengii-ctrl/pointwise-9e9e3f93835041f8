"""Dual-candidate key clarification for fixed-menu calls.

A call may capture one ambiguous digit whose real value is one of two ASCII
digits.  The guide side keeps both interpretations open until the visitor
answers a clarification question.  Before the answer, only the selections that
belong to the common prefix of the two interpretations may be played; after
the answer, listening continues along the chosen interpretation.
"""
import json

from calls.lookup import get_call
from catalog.publication import get_frozen_menu
from guide_store import Conflict, GuideError, NotFound, encode, identifier, required_text
from line.evidence import _event, get_evidence_window
from line.rounds import round_from_prompt_event
from selection.prefixes import PrefixState, advance_prefix, build_prefix_index, resolve_expired_prefix


MODE = 'digit'


def initialize_clarifications(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS clarification_requests (
            call_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            request_kind TEXT NOT NULL,
            arguments TEXT NOT NULL,
            result_json TEXT NOT NULL,
            question_id TEXT,
            PRIMARY KEY (call_id, request_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS clarification_questions (
            call_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            answered INTEGER NOT NULL DEFAULT 0,
            answer_option_id TEXT,
            PRIMARY KEY (call_id, question_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS clarification_resolutions (
            call_id TEXT PRIMARY KEY,
            event_id TEXT NOT NULL,
            digit TEXT NOT NULL
        )
    ''')


def find_received_ambiguous(db, call_id):
    row = db.execute('''
        SELECT * FROM received_events
        WHERE call_id = ? AND kind = 'ambiguous-digit'
        ORDER BY position LIMIT 1
    ''', (call_id,)).fetchone()
    if row is None:
        return None
    return _event(row)


def get_resolution(db, call_id):
    row = db.execute('''
        SELECT event_id, digit FROM clarification_resolutions WHERE call_id = ?
    ''', (call_id,)).fetchone()
    return None if row is None else {'event_id': row['event_id'], 'digit': row['digit']}


# --------------------------------------------------------------------------- #
# Dual-track interpretation
# --------------------------------------------------------------------------- #

def _simulate_track(db, events, ambiguous_event_id, digit):
    """Walk confirmed events interpreting the ambiguous key as ``digit``."""
    current_round = None
    prefix = PrefixState()
    indexes = {}
    outcomes = []
    for event in events:
        if event.kind == 'prompt':
            current_round = round_from_prompt_event(event)
            if current_round.menu_id not in indexes:
                menu = get_frozen_menu(db, current_round.menu_id)
                indexes[current_round.menu_id] = build_prefix_index(menu.entries)
            prefix = PrefixState()
            continue
        if current_round is None:
            outcomes.append((event, None, None))
            continue
        index = indexes[current_round.menu_id]
        if event.kind == 'ambiguous-digit':
            key = digit if event.event_id == ambiguous_event_id else event.data['candidates'][0]
            outcome = advance_prefix(index, prefix, key, event.event_id)
        elif event.kind == 'digit':
            outcome = advance_prefix(index, prefix, event.data['digit'], event.event_id)
        else:
            outcome = resolve_expired_prefix(index, prefix, event.data['digit_event_id'])
        prefix = outcome.state
        outcomes.append((event, current_round, outcome.selected))
    return outcomes


def _signature(round_, entry, selection_id):
    script = entry.script
    return (selection_id, entry.code, round_.round_id, round_.menu_id,
            script.exhibit_id, script.revision_id, script.audio_id)


def _common_prefix_ids(track_a, track_b):
    selected_a = [(event, round_, entry) for event, round_, entry in track_a if entry is not None]
    selected_b = [(event, round_, entry) for event, round_, entry in track_b if entry is not None]
    formal = set()
    for (event_a, round_a, entry_a), (event_b, round_b, entry_b) in zip(selected_a, selected_b):
        sig_a = _signature(round_a, entry_a, f'selection:{event_a.event_id}')
        sig_b = _signature(round_b, entry_b, f'selection:{event_b.event_id}')
        if sig_a != sig_b:
            break
        formal.add(f'selection:{event_a.event_id}')
    return formal


def reconcile_ambiguous(db, call_id, ambiguous_event, store):
    """Reconcile a call whose ambiguous key has already been handed over."""
    from selection.decisions import _formal_decision
    from selection.queue import enqueue_selection

    window = get_evidence_window(db, call_id)
    candidates = ambiguous_event.data['candidates']
    resolution = get_resolution(db, call_id)
    track_a = _simulate_track(db, window.confirmed, ambiguous_event.event_id, candidates[0])
    track_b = _simulate_track(db, window.confirmed, ambiguous_event.event_id, candidates[1])
    by_id_a = {event.event_id: (round_, entry) for event, round_, entry in track_a}
    by_id_b = {event.event_id: (round_, entry) for event, round_, entry in track_b}

    if resolution is None:
        formal_ids = _common_prefix_ids(track_a, track_b)
        for event_id, (round_a, entry_a) in by_id_a.items():
            entry_b = by_id_b[event_id][1]
            selection_id = f'selection:{event_id}'
            if entry_a is None and entry_b is None:
                store(event_id, 'no_selection', None, force=True)
            elif selection_id in formal_ids:
                decision = _formal_decision(_event_of(window, event_id), round_a, entry_a)
                store(event_id, 'ready', decision, force=True)
                enqueue_selection(db, decision)
            else:
                store(event_id, 'pending', None, force=True)
    else:
        if not _matches_resolution(ambiguous_event, resolution):
            raise Conflict('recorded resolution does not match the ambiguous key')
        chosen = by_id_a if resolution['digit'] == candidates[0] else by_id_b
        for event_id, (round_, entry) in chosen.items():
            if entry is None:
                store(event_id, 'no_selection', None, force=True)
            else:
                decision = _formal_decision(_event_of(window, event_id), round_, entry)
                store(event_id, 'ready', decision, force=True)
                enqueue_selection(db, decision)

    for event in window.unconfirmed:
        if event.kind != 'prompt':
            store(event.event_id, 'pending', None, force=False)
    return window


def _matches_resolution(ambiguous_event, resolution):
    return resolution['event_id'] == ambiguous_event.event_id and \
        resolution['digit'] in ambiguous_event.data['candidates']


def _event_of(window, event_id):
    for event in window.confirmed:
        if event.event_id == event_id:
            return event
    raise NotFound(f'unknown event {event_id}')


# --------------------------------------------------------------------------- #
# Questions and answers
# --------------------------------------------------------------------------- #

def _replay_request(db, call_id, request_id, kind, arguments):
    required_text(request_id, 'request_id')
    row = db.execute('''
        SELECT request_kind, arguments, result_json FROM clarification_requests
        WHERE call_id = ? AND request_id = ?
    ''', (call_id, request_id)).fetchone()
    if row is None:
        return None
    if row['request_kind'] != kind or json.loads(row['arguments']) != arguments:
        raise Conflict('request_id already has different arguments')
    return json.loads(row['result_json'])


def _save_request(db, call_id, request_id, kind, arguments, result, question_id=None):
    db.execute('''
        INSERT INTO clarification_requests
            (call_id, request_id, request_kind, arguments, result_json, question_id)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (call_id, request_id, kind, encode(arguments), encode(result), question_id))


def offer_question(db, call_id, event_id, request_id):
    identifier(call_id, 'call_id')
    identifier(event_id, 'event_id')
    arguments = {'event_id': event_id}
    replay = _replay_request(db, call_id, request_id, 'offer', arguments)
    if replay is not None:
        return replay

    captured = db.execute('''
        SELECT kind, payload FROM device.captured_events
        WHERE call_id = ? AND event_id = ?
    ''', (call_id, event_id)).fetchone()
    if captured is None or captured['kind'] != 'ambiguous-digit':
        raise NotFound(f'unknown ambiguous key {event_id}')

    ambiguous = find_received_ambiguous(db, call_id)
    if ambiguous is None or ambiguous.event_id != event_id or get_resolution(db, call_id):
        return {'status': 'pending'}

    candidates = json.loads(captured['payload'])['candidates']
    question_id = f'question:{request_id}'
    options = [{'option_id': f'option:{question_id}:{digit}', 'digit': digit}
               for digit in candidates]
    result = {'status': 'offered', 'mode': MODE, 'question_id': question_id, 'options': options}
    db.execute('''
        INSERT INTO clarification_questions
            (call_id, question_id, event_id, mode, snapshot_json)
        VALUES (?, ?, ?, ?, ?)
    ''', (call_id, question_id, event_id, MODE, encode(result)))
    _save_request(db, call_id, request_id, 'offer', arguments, result, question_id)
    return result


def _get_question(db, call_id, question_id):
    row = db.execute('''
        SELECT * FROM clarification_questions WHERE call_id = ? AND question_id = ?
    ''', (call_id, question_id)).fetchone()
    if row is None:
        raise NotFound(f'unknown question {question_id}')
    return row


def answer_question(db, call_id, question_id, option_id, request_id):
    identifier(call_id, 'call_id')
    required_text(question_id, 'question_id')
    required_text(option_id, 'option_id')
    arguments = {'question_id': question_id, 'option_id': option_id}
    replay = _replay_request(db, call_id, request_id, 'answer', arguments)
    if replay is not None:
        return replay

    question = _get_question(db, call_id, question_id)
    snapshot = json.loads(question['snapshot_json'])
    option = next((item for item in snapshot['options'] if item['option_id'] == option_id), None)
    if option is None:
        raise GuideError('option does not belong to this question')
    if question['answered']:
        raise Conflict('this question already has an accepted answer')
    if get_call(db, call_id).status == 'ended':
        raise Conflict('call has ended before the first answer')

    result = {'status': 'accepted', 'call_id': call_id, 'question_id': question_id,
              'option_id': option_id, 'request_id': request_id}
    db.execute('''
        INSERT INTO clarification_resolutions (call_id, event_id, digit)
        VALUES (?, ?, ?)
    ''', (call_id, question['event_id'], option['digit']))
    db.execute('''
        UPDATE clarification_questions SET answered = 1, answer_option_id = ?
        WHERE call_id = ? AND question_id = ?
    ''', (option_id, call_id, question_id))
    _save_request(db, call_id, request_id, 'answer', arguments, result, question_id)

    from selection.decisions import reconcile_selections
    reconcile_selections(db, call_id)
    return result
