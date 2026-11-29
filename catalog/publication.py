import json
from dataclasses import asdict, dataclass

from catalog.codes import CodeEntry
from catalog.preview import build_preview
from catalog.scripts import ScriptRevision
from guide_store import Conflict, NotFound, encode, identifier


@dataclass(frozen=True)
class FrozenMenu:
    menu_id: str
    menu_key: str
    draft_id: str
    prompt_audio_id: str
    entries: list[CodeEntry]
    instructions: list[dict]


def initialize_publications(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS frozen_menus (
            menu_id TEXT PRIMARY KEY,
            menu_json TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS current_menus (
            menu_key TEXT PRIMARY KEY,
            menu_id TEXT NOT NULL
        )
    ''')


def publish_menu(db, menu_id, menu_key, draft_id):
    identifier(menu_id, 'menu_id')
    identifier(menu_key, 'menu_key')
    preview = build_preview(db, draft_id)
    frozen = FrozenMenu(menu_id, menu_key, draft_id, f'prompt:{menu_id}',
                        preview.entries, preview.instructions)
    body = encode(asdict(frozen))
    old = db.execute('SELECT menu_json FROM frozen_menus WHERE menu_id = ?',
                     (menu_id,)).fetchone()
    if old is not None:
        if old['menu_json'] != body:
            raise Conflict('menu_id is already frozen with different content')
        return get_frozen_menu(db, menu_id)
    db.execute('INSERT INTO frozen_menus VALUES (?, ?)', (menu_id, body))
    db.execute('''
        INSERT INTO current_menus VALUES (?, ?)
        ON CONFLICT(menu_key) DO UPDATE SET menu_id = excluded.menu_id
    ''', (menu_key, menu_id))
    return frozen


def get_frozen_menu(db, menu_id):
    identifier(menu_id, 'menu_id')
    row = db.execute('SELECT menu_json FROM frozen_menus WHERE menu_id = ?',
                     (menu_id,)).fetchone()
    if row is None:
        raise NotFound(f'unknown frozen menu {menu_id}')
    payload = json.loads(row['menu_json'])
    payload['entries'] = [CodeEntry(entry['code'], ScriptRevision(**entry['script']))
                          for entry in payload['entries']]
    return FrozenMenu(**payload)


def get_current_menu(db, menu_key):
    identifier(menu_key, 'menu_key')
    row = db.execute('SELECT menu_id FROM current_menus WHERE menu_key = ?',
                     (menu_key,)).fetchone()
    if row is None:
        raise NotFound(f'unknown current menu {menu_key}')
    return get_frozen_menu(db, row['menu_id'])
