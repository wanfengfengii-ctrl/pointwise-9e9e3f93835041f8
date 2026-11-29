from tests.support import GuideTest


class CatalogTests(GuideTest):
    def test_freeze_menu(self):
        original = self.guide.post('/menus', 'publish', menu_id='alpha-spring',
                                   menu_key='alpha', draft_id='alpha-draft')
        self.guide.post('/menus', 'revision', exhibit_id='alpha-short', revision_id='r2',
                        text='对比不同齿轮的转速。', audio_id='audio:gears:intro:r2')
        draft = self.guide.get('/menus', 'draft', draft_id='alpha-draft')
        for row in draft['rows']:
            if row['code'] == '1':
                row['revision_id'] = 'r2'
        self.guide.post('/menus', 'draft', **draft)
        current = self.guide.post('/menus', 'publish', menu_id='alpha-summer',
                                  menu_key='alpha', draft_id='alpha-draft')
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='alpha'), current)
        old = self.guide.get('/menus', 'frozen', menu_id='alpha-spring')
        self.assertEqual(old, original)
        old_script = next(row['script'] for row in old['entries'] if row['code'] == '1')
        new_script = next(row['script'] for row in current['entries'] if row['code'] == '1')
        self.assertEqual((old_script['revision_id'], old_script['audio_id'], old_script['text']),
                         ('r1', 'audio:gears:intro:r1', '转动手轮，观察齿轮的传动方向。'))
        self.assertEqual((new_script['revision_id'], new_script['audio_id']),
                         ('r2', 'audio:gears:intro:r2'))
        self.assertEqual(old['prompt_audio_id'], 'prompt:alpha-spring')

    def test_duplicate_code_rejected(self):
        before = self.guide.get('/menus', 'current', menu_key='alpha')
        rows = [
            {'code': '1', 'exhibit_id': 'alpha-short', 'revision_id': 'r1'},
            {'code': '1', 'exhibit_id': 'alpha-long', 'revision_id': 'r1'},
        ]
        self.guide.post('/menus', 'draft', draft_id='conflict', rows=rows)
        self.assertEqual(self.guide.get('/menus', 'draft', draft_id='conflict')['rows'], rows)
        failed = self.guide.post('/menus', 'publish', 400, menu_id='invalid', menu_key='alpha',
                                 draft_id='conflict')
        self.assertIn('duplicate code 1', failed['error'])
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='alpha'), before)
        self.guide.get('/menus', 'frozen', 404, menu_id='invalid')

    def test_preview(self):
        before = self.guide.get('/menus', 'current', menu_key='alpha')
        preview = self.guide.get('/menus', 'preview', draft_id='alpha-draft')
        rows = [(row['code'], row['waits'], row['continuations'], row['audio_id'])
                for row in preview['instructions']]
        self.assertEqual(rows, [('03', False, [], 'audio:lens:r1'),
                                ('1', True, ['12'], 'audio:gears:intro:r1'),
                                ('12', False, [], 'audio:gears:ratio:r1')])
        self.assertIn('继续输入以完成 12', preview['instructions'][1]['hint'])
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='alpha'), before)

    def test_missing_revision(self):
        before = self.guide.get('/menus', 'current', menu_key='alpha')
        self.guide.post('/menus', 'draft', draft_id='missing', rows=[
            {'code': '0', 'exhibit_id': 'lens', 'revision_id': 'unwritten'},
        ])
        preview = self.guide.get('/menus', 'preview', 400, draft_id='missing')
        rejected = self.guide.post('/menus', 'publish', 400, menu_id='unwritten',
                                   menu_key='alpha', draft_id='missing')
        self.assertIn('lens/unwritten', preview['error'])
        self.assertEqual(preview, rejected)
        self.assertEqual(self.guide.get('/menus', 'current', menu_key='alpha'), before)
        self.guide.get('/menus', 'frozen', 404, menu_id='unwritten')
