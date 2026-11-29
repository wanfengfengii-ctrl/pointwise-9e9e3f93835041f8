from guide_store import GuideError, check_tick, identifier
from line.deadlines import capture_deadlines_before, schedule_deadline
from line.evidence import capture_event, find_captured_event


def validate_digit(digit):
    if not isinstance(digit, str) or len(digit) != 1 or digit not in '0123456789':
        raise GuideError('digit must be one ASCII decimal key')
    return digit


def capture_digit(db, call_id, event_id, tick, digit):
    identifier(call_id, 'call_id')
    identifier(event_id, 'event_id')
    check_tick(tick)
    validate_digit(digit)
    previous = find_captured_event(db, call_id, event_id)
    if previous is None:
        capture_deadlines_before(db, call_id, tick)
    event = capture_event(db, call_id, event_id, 'digit', tick, {'digit': digit})
    if previous is None:
        schedule_deadline(db, event)
    return event
