from guide_store import Conflict, GuideError, check_tick, identifier
from line.deadlines import capture_deadlines_before, schedule_deadline
from line.evidence import capture_event, find_captured_event


def validate_digit(digit):
    if not isinstance(digit, str) or len(digit) != 1 or digit not in '0123456789':
        raise GuideError('digit must be one ASCII decimal key')
    return digit


def validate_candidates(candidates):
    if not isinstance(candidates, list) or len(candidates) != 2:
        raise GuideError('candidates must be two distinct ASCII digits')
    if any(not isinstance(value, str) or len(value) != 1 or value not in '0123456789'
           for value in candidates):
        raise GuideError('candidates must be two distinct ASCII digits')
    if candidates[0] == candidates[1]:
        raise GuideError('candidates must be two distinct ASCII digits')
    return list(candidates)


def _replay_or_capture(db, call_id, event_id, kind, tick, data, *, schedule):
    previous = find_captured_event(db, call_id, event_id)
    if previous is None:
        capture_deadlines_before(db, call_id, tick)
    event = capture_event(db, call_id, event_id, kind, tick, data)
    if previous is None and schedule:
        schedule_deadline(db, event)
    return event


def capture_digit(db, call_id, event_id, tick, digit):
    identifier(call_id, 'call_id')
    identifier(event_id, 'event_id')
    check_tick(tick)
    validate_digit(digit)
    return _replay_or_capture(db, call_id, event_id, 'digit', tick, {'digit': digit},
                              schedule=True)


def has_switch_request(db, call_id):
    row = db.execute('''
        SELECT 1 FROM call_requests
        WHERE call_id = ? AND kind = 'switch' LIMIT 1
    ''', (call_id,)).fetchone()
    return row is not None


def has_ambiguous_capture(db, call_id):
    row = db.execute('''
        SELECT 1 FROM device.captured_events
        WHERE call_id = ? AND kind = 'ambiguous-digit' LIMIT 1
    ''', (call_id,)).fetchone()
    return row is not None


def capture_ambiguous_digit(db, call_id, event_id, tick, candidates):
    identifier(call_id, 'call_id')
    identifier(event_id, 'event_id')
    check_tick(tick)
    candidates = validate_candidates(candidates)
    previous = find_captured_event(db, call_id, event_id)
    if previous is not None:
        if (previous.kind, previous.tick, previous.data) != (
                'ambiguous-digit', tick, {'candidates': candidates}):
            raise Conflict('event_id already has different arguments')
        return previous
    if has_switch_request(db, call_id):
        raise Conflict('ambiguous digit cannot follow a menu switch request')
    if has_ambiguous_capture(db, call_id):
        raise Conflict('call already has an ambiguous digit')
    return _replay_or_capture(db, call_id, event_id, 'ambiguous-digit', tick,
                              {'candidates': candidates}, schedule=True)
