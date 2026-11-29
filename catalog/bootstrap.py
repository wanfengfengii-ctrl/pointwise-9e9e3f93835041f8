import json
from pathlib import Path

from catalog.codes import initialize_drafts, save_code_draft
from catalog.publication import initialize_publications, publish_menu
from catalog.scripts import initialize_scripts, save_revision


GALLERY_SEED = Path(__file__).resolve().parents[1] / 'data' / 'gallery.json'


def initialize_catalog(db):
    initialize_scripts(db)
    initialize_drafts(db)
    initialize_publications(db)
    db.execute('''
        CREATE TABLE IF NOT EXISTS gallery_bootstrap (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            outcome TEXT NOT NULL
        )
    ''')


def load_gallery_seed(path=GALLERY_SEED):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def seed_empty_gallery(db, seed):
    marker = db.execute('SELECT outcome FROM gallery_bootstrap WHERE singleton = 1').fetchone()
    if marker is not None:
        return marker['outcome']
    existing = db.execute('''
        SELECT EXISTS(SELECT 1 FROM script_revisions)
            OR EXISTS(SELECT 1 FROM code_drafts)
            OR EXISTS(SELECT 1 FROM frozen_menus)
            OR EXISTS(SELECT 1 FROM current_menus)
    ''').fetchone()[0]
    outcome = 'preserved' if existing else 'seeded'
    if not existing:
        for revision in seed['revisions']:
            save_revision(db, **revision)
        for menu in seed['menus']:
            save_code_draft(db, menu['draft_id'], menu['rows'])
            publish_menu(db, menu['menu_id'], menu['menu_key'], menu['draft_id'])
    db.execute('INSERT INTO gallery_bootstrap VALUES (1, ?)', (outcome,))
    return outcome
