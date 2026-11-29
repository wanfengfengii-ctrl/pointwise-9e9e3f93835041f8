from dataclasses import asdict

from calls.closing import get_close_boundary
from guide_store import Conflict, encode
from review.lookup import SealedReview, find_review_for_call
from review.timeline import build_review_timeline
from selection.decisions import get_call_selection_status


def seal_call_review(db, call_id):
    existing = find_review_for_call(db, call_id)
    if existing is not None:
        return existing
    boundary = get_close_boundary(db, call_id)
    if boundary is None:
        raise Conflict('call must end before sealing')
    state = get_call_selection_status(db, call_id)
    if state['verified_through'] < boundary['position'] or state['queued']:
        return {'call_id': call_id, 'status': 'pending', 'review_id': None,
                'first_missing': state['first_missing'], 'queued': state['queued']}
    timeline = [asdict(entry) for entry in build_review_timeline(db, call_id)]
    sealed = SealedReview(f'review:{call_id}', call_id, timeline)
    db.execute('INSERT INTO sealed_reviews VALUES (?, ?, ?)',
               (sealed.review_id, call_id, encode(timeline)))
    return sealed
