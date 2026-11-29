from guide_store import GuideError, transaction
from selection.decisions import get_ready_decision
from selection.queue import acknowledge_playback, get_next_queued_selection
from selection.receipts import record_actual_play


def play_next_selection(db, call_id, confirm=True):
    if type(confirm) is not bool:
        raise GuideError('confirm must be a JSON boolean')
    with transaction(db, write=True):
        queued = get_next_queued_selection(db, call_id)
        if queued is None:
            return None
        decision = get_ready_decision(db, call_id, queued.selection_id)
        receipt = record_actual_play(db, decision)
    if confirm:
        with transaction(db, write=True):
            acknowledge_playback(db, queued)
    return receipt


def drain_ready_playback(db, call_id):
    receipts = []
    while (receipt := play_next_selection(db, call_id)) is not None:
        receipts.append(receipt)
    return receipts
