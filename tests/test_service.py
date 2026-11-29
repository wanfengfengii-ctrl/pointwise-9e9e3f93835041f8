from pathlib import Path

from catalog.bootstrap import initialize_catalog
from catalog.scripts import save_revision
from guide_store import open_store, transaction
from tests.support import GuideTest, LocalGuide


class ServiceTests(GuideTest):
    def test_reinitialize(self):
        revision = self.guide.post('/menus', 'revision', exhibit_id='lens', revision_id='r2',
                                   text='观察镜片与屏幕的距离。', audio_id='audio:lens:r2')
        draft = self.guide.post('/menus', 'draft', draft_id='alpha-draft', rows=[
            {'code': '03', 'exhibit_id': 'lens', 'revision_id': 'r2'},
        ])
        current = self.guide.post('/menus', 'publish', draft_id='alpha-draft',
                                  menu_id='custom-alpha', menu_key='alpha')
        self.open_alpha()
        before_call = self.guide.get('/call', 'snapshot', call_id=self.call_id)
        self.guide.restart()
        self.assertEqual(self.guide.get('/menus', 'draft', draft_id='alpha-draft'), draft)
        self.assertEqual(self.guide.get('/menus', 'revision', exhibit_id='lens', revision_id='r2'),
                         revision)
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='alpha'), current)
        self.assertEqual(self.guide.get('/call', 'snapshot', call_id=self.call_id), before_call)
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='beta')['menu_id'], 'beta-v1')
        self.assertEqual(self.guide.get('/menus', 'frozen', menu_id='alpha-v1')['prompt_audio_id'],
                         'prompt:alpha-v1')

    def test_existing_custom_catalog_is_not_seeded(self):
        custom_path = Path(self.temp.name) / 'custom.sqlite'
        with open_store(custom_path) as db, transaction(db, write=True):
            initialize_catalog(db)
            save_revision(db, 'pendulum', 'r1', '观察摆的周期。', 'audio:pendulum:r1')
        custom = LocalGuide(custom_path)
        self.addCleanup(custom.close)
        custom.get('/menus', 'current', 404, menu_key='alpha')
        revision = custom.get('/menus', 'revision', exhibit_id='pendulum', revision_id='r1')
        self.assertEqual(revision['audio_id'], 'audio:pendulum:r1')
        custom.restart()
        self.assertEqual(custom.get('/menus', 'revision', exhibit_id='pendulum', revision_id='r1'),
                         revision)
        custom.get('/menus', 'current', 404, menu_key='beta')

    def test_rejected_request_preserves_call(self):
        self.guide.post('/call', 'open', 404, call_id=self.call_id, request_id='open',
                        menu_id='unknown')
        self.guide.get('/call', 'snapshot', 404, call_id=self.call_id)
        self.open_alpha()
        self.guide.post('/call', 'open', 409, call_id=self.call_id, request_id='open',
                        menu_id='beta-v1')
        self.assertEqual(self.guide.get('/call', 'snapshot', call_id=self.call_id)['initial_menu_id'],
                         'alpha-v1')
        self.guide.post('/call', 'switch', 404, call_id=self.call_id, request_id='change',
                        menu_id='unknown')
        self.assertEqual(self.guide.get('/call', 'pending-prompts', call_id=self.call_id), [])

    def test_rejects_missing_fields(self):
        bad = self.guide.post('/events', 'digit', 400, call_id=self.call_id, tick=1)
        self.assertIn('event_id', bad['error'])
        self.guide.get('/menus', 'unsupported', 404)
