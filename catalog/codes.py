import json
import re
from dataclasses import dataclass

from catalog.scripts import ScriptRevision, get_revision
from guide_store import GuideError, NotFound, encode, identifier, required_text


@dataclass(frozen=True)
class CodeEntry:
    code: str
    script: ScriptRevision


def initialize_drafts(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS code_drafts (
            draft_id TEXT PRIMARY KEY,
            rows_json TEXT NOT NULL
        )
    ''')


def save_code_draft(db, draft_id, rows):
    identifier(draft_id, 'draft_id')
    if not isinstance(rows, list):
        raise GuideError('rows must be an array')
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'code', 'exhibit_id', 'revision_id'}:
            raise GuideError('each row requires code, exhibit_id and revision_id')
        required_text(row['code'], 'code')
        identifier(row['exhibit_id'], 'exhibit_id')
        identifier(row['revision_id'], 'revision_id')
    db.execute('''
        INSERT INTO code_drafts (draft_id, rows_json) VALUES (?, ?)
        ON CONFLICT(draft_id) DO UPDATE SET rows_json = excluded.rows_json
    ''', (draft_id, encode(rows)))
    return get_code_draft(db, draft_id)


def get_code_draft(db, draft_id):
    identifier(draft_id, 'draft_id')
    row = db.execute('SELECT rows_json FROM code_drafts WHERE draft_id = ?',
                     (draft_id,)).fetchone()
    if row is None:
        raise NotFound(f'unknown draft {draft_id}')
    return {'draft_id': draft_id, 'rows': json.loads(row['rows_json'])}


def validate_codebook(db, rows):
    if not rows:
        raise GuideError('a menu requires at least one code')
    seen = set()
    for index, row in enumerate(rows, 1):
        code = row['code']
        if re.fullmatch(r'[0-9]+', code) is None:
            raise GuideError(f'row {index} has an invalid decimal code')
        if code in seen:
            raise GuideError(f'duplicate code {code} at row {index}')
        seen.add(code)
    entries = []
    for index, row in enumerate(rows, 1):
        try:
            script = get_revision(db, row['exhibit_id'], row['revision_id'])
        except NotFound as exc:
            raise GuideError(f'row {index}: {exc}') from exc
        entries.append(CodeEntry(row['code'], script))
    return sorted(entries, key=lambda entry: entry.code)
