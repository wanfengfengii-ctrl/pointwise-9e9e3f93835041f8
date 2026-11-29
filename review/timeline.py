from dataclasses import dataclass

from review.provenance import ReviewProvenance, get_playback_provenance
from selection.receipts import list_actual_plays


@dataclass(frozen=True)
class ReviewEntry:
    actual_order: int
    selection_id: str
    provenance: ReviewProvenance


def build_review_timeline(db, call_id):
    entries = []
    for receipt in list_actual_plays(db, call_id):
        provenance = get_playback_provenance(receipt)
        entries.append(ReviewEntry(receipt.actual_order, receipt.selection_id, provenance))
    return entries
