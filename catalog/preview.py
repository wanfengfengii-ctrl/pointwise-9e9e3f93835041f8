from dataclasses import dataclass

from catalog.codes import CodeEntry, get_code_draft, validate_codebook


@dataclass(frozen=True)
class MenuPreview:
    draft_id: str
    entries: list[CodeEntry]
    instructions: list[dict]


def render_code_instructions(entries):
    codes = [entry.code for entry in entries]
    instructions = []
    for entry in entries:
        continuations = [code for code in codes
                         if code != entry.code and code.startswith(entry.code)]
        if continuations:
            choices = '、'.join(continuations)
            hint = f'按 {entry.code} 后等候，或继续输入以完成 {choices}。'
        else:
            hint = f'按 {entry.code} 立即选择。'
        instructions.append({
            'code': entry.code,
            'audio_id': entry.script.audio_id,
            'waits': bool(continuations),
            'continuations': continuations,
            'hint': hint,
        })
    return instructions


def build_preview(db, draft_id):
    draft = get_code_draft(db, draft_id)
    entries = validate_codebook(db, draft['rows'])
    return MenuPreview(draft_id, entries, render_code_instructions(entries))
