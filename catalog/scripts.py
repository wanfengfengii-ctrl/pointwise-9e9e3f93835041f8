from dataclasses import dataclass

from guide_store import Conflict, NotFound, identifier, required_text


@dataclass(frozen=True)
class ScriptRevision:
    exhibit_id: str
    revision_id: str
    text: str
    audio_id: str


def initialize_scripts(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS script_revisions (
            exhibit_id TEXT NOT NULL,
            revision_id TEXT NOT NULL,
            text TEXT NOT NULL,
            audio_id TEXT NOT NULL,
            PRIMARY KEY (exhibit_id, revision_id)
        )
    ''')


def save_revision(db, exhibit_id, revision_id, text, audio_id):
    revision = ScriptRevision(
        identifier(exhibit_id, 'exhibit_id'),
        identifier(revision_id, 'revision_id'),
        required_text(text, 'text'),
        required_text(audio_id, 'audio_id'),
    )
    try:
        existing = get_revision(db, exhibit_id, revision_id)
    except NotFound:
        db.execute('INSERT INTO script_revisions VALUES (?, ?, ?, ?)',
                   (exhibit_id, revision_id, text, audio_id))
    else:
        if existing != revision:
            raise Conflict('script revision already has different content')
    return revision


def get_revision(db, exhibit_id, revision_id):
    identifier(exhibit_id, 'exhibit_id')
    identifier(revision_id, 'revision_id')
    row = db.execute('''
        SELECT exhibit_id, revision_id, text, audio_id FROM script_revisions
        WHERE exhibit_id = ? AND revision_id = ?
    ''', (exhibit_id, revision_id)).fetchone()
    if row is None:
        raise NotFound(f'unknown script revision {exhibit_id}/{revision_id}')
    return ScriptRevision(**dict(row))
