from dataclasses import dataclass

from selection.receipts import PlaybackReceipt


@dataclass(frozen=True)
class ReviewProvenance:
    round_id: str
    menu_id: str
    code: str
    exhibit_id: str
    revision_id: str
    audio_id: str


def get_playback_provenance(receipt: PlaybackReceipt):
    return ReviewProvenance(receipt.round_id, receipt.menu_id, receipt.code, receipt.exhibit_id,
                            receipt.revision_id, receipt.audio_id)
