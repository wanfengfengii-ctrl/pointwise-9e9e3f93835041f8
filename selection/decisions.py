import json
from dataclasses import asdict, dataclass

from catalog.publication import get_frozen_menu
from guide_store import NotFound, encode
from line.evidence import get_evidence_window
from line.rounds import round_from_prompt_event
from selection.prefixes import (PrefixState, advance_prefix, build_prefix_index,
                                resolve_expired_prefix)
from selection.queue import count_unacknowledged, enqueue_selection
from selection.receipts import get_playback_receipt, list_actual_plays


@dataclass(frozen=True)
class SelectionDecision:
    call_id: str
    selection_id: str
    event_id: str
    position: int
    round_id: str
    menu_id: str
    code: str
    exhibit_id: str
    revision_id: str
    audio_id: str


def initialize_decisions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS selection_results (
            call_id TEXT NOT NULL,
            selection_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            status TEXT NOT NULL,
            decision_json TEXT,
            PRIMARY KEY (call_id, selection_id)
        )
    ''')


def _selection_id(event):
    return f'selection:{event.event_id}'


def _store_result(db, event, status, decision=None, *, force=False):
    payload = encode(asdict(decision)) if decision is not None else None
    if force:
        db.execute('''
            INSERT INTO selection_results VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(call_id, selection_id) DO UPDATE SET
                status = excluded.status, decision_json = excluded.decision_json
        ''', (event.call_id, _selection_id(event), event.event_id, status, payload))
        return
    db.execute('''
        INSERT INTO selection_results VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(call_id, selection_id) DO UPDATE SET
            status = excluded.status, decision_json = excluded.decision_json
        WHERE selection_results.status = 'pending'
    ''', (event.call_id, _selection_id(event), event.event_id, status, payload))


def _formal_decision(event, round_, entry):
    script = entry.script
    return SelectionDecision(event.call_id, _selection_id(event), event.event_id,
                             event.position, round_.round_id, round_.menu_id, entry.code,
                             script.exhibit_id, script.revision_id, script.audio_id)


def reconcile_selections(db, call_id):
    from selection.clarification import find_received_ambiguous, reconcile_ambiguous

    ambiguous = find_received_ambiguous(db, call_id)
    if ambiguous is not None:
        def store(event_id, status, decision, force):
            window = get_evidence_window(db, call_id)
            event = next(item for item in [*window.confirmed, *window.unconfirmed]
                         if item.event_id == event_id)
            _store_result(db, event, status, decision, force=force)

        return reconcile_ambiguous(db, call_id, ambiguous, store)

    window = get_evidence_window(db, call_id)
    current_round = None
    prefix = PrefixState()
    indexes = {}
    for event in window.confirmed:
        if event.kind == 'prompt':
            current_round = round_from_prompt_event(event)
            menu_id = current_round.menu_id
            if menu_id not in indexes:
                indexes[menu_id] = build_prefix_index(get_frozen_menu(db, menu_id).entries)
            prefix = PrefixState()
            continue
        if current_round is None:
            _store_result(db, event, 'no_selection')
            continue
        index = indexes[current_round.menu_id]
        if event.kind == 'digit':
            outcome = advance_prefix(index, prefix, event.data['digit'], event.event_id)
        else:
            outcome = resolve_expired_prefix(index, prefix, event.data['digit_event_id'])
        prefix = outcome.state
        if outcome.selected is None:
            _store_result(db, event, 'no_selection')
        else:
            decision = _formal_decision(event, current_round, outcome.selected)
            _store_result(db, event, 'ready', decision)
            enqueue_selection(db, decision)
    for event in window.unconfirmed:
        if event.kind != 'prompt':
            _store_result(db, event, 'pending')
    return window


def _get_result(db, call_id, selection_id):
    row = db.execute('''
        SELECT * FROM selection_results WHERE call_id = ? AND selection_id = ?
    ''', (call_id, selection_id)).fetchone()
    if row is None:
        raise NotFound(f'unknown selection {selection_id}')
    return row


def get_ready_decision(db, call_id, selection_id):
    row = _get_result(db, call_id, selection_id)
    return SelectionDecision(**json.loads(row['decision_json']))


def get_selection(db, call_id, selection_id):
    row = _get_result(db, call_id, selection_id)
    response = {'call_id': call_id, 'selection_id': selection_id,
                'event_id': row['event_id'], 'status': row['status']}
    if row['decision_json'] is not None:
        response['decision'] = json.loads(row['decision_json'])
        receipt = get_playback_receipt(db, call_id, selection_id)
        if receipt is not None:
            response['status'] = 'played'
            response['receipt'] = receipt
    return response


def get_call_selection_status(db, call_id):
    window = get_evidence_window(db, call_id)
    queued = count_unacknowledged(db, call_id)
    status = 'caught_up'
    if window.first_missing is not None:
        status = 'pending'
    elif queued:
        status = 'ready'
    return {'call_id': call_id, 'status': status, 'verified_through': window.verified_through,
            'known_through': window.known_through, 'first_missing': window.first_missing,
            'queued': queued, 'actual': list_actual_plays(db, call_id)}
