from tests.support import GuideTest


class ReviewTests(GuideTest):
    def _short_ready(self):
        self.open_alpha()
        self.digit('short', '1', 1)
        self.expiry('short', 4)
        self.reports('short', 'deadline:short')

    def test_pending_call_cannot_seal(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.expiry('a1', 4)
        self.reports('a1')
        self.seal(409)
        ended = self.end_call()
        self.assertEqual(ended['boundary'], {'position': 3, 'tick': 4})
        pending = self.seal()
        self.assertEqual((pending['status'], pending['review_id'], pending['first_missing']),
                         ('pending', None, 3))
        self.guide.get('/review', 'for-call', 404, call_id=self.call_id)
        self.digit('new', '2', 5, 409)
        self.guide.post('/call', 'switch', 409, call_id=self.call_id,
                        request_id='too-late', menu_id='beta-v1')
        self.assertEqual(self.end_call(), ended)

    def test_backfill_after_hangup(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.expiry('a1', 4)
        self.reports('a1')
        self.end_call()
        self.assertIsNone(self.seal()['review_id'])
        self.guide.restart()
        self.reports('deadline:a1')
        self.assertEqual(self.original('deadline:a1')['status'], 'ready')
        self.assertIsNone(self.seal()['review_id'])
        self.assertEqual([p['exhibit_id'] for p in self.play()], ['alpha-short'])
        sealed = self.seal()
        self.assertEqual(sealed['review_id'], 'review:visit')
        self.assertEqual([entry['selection_id'] for entry in sealed['entries']],
                         ['selection:deadline:a1'])

    def test_reopen_and_replay(self):
        self._short_ready()
        receipt, = self.play()
        ended = self.end_call()
        sealed = self.seal()
        self.guide.restart()
        self.prompt('open', 'p-a', 0)
        self.digit('short', '1', 1)
        self.expiry('short', 4)
        self.reports('p-a', 'short', 'deadline:short')
        self.assertEqual(self.play(), [])
        self.assertEqual(self.end_call(), ended)
        self.assertEqual(self.original('deadline:short')['receipt'], receipt)
        self.assertEqual(self.state()['actual'], [receipt])
        self.assertEqual(self.guide.get('/review', 'original', review_id=sealed['review_id']), sealed)
        self.assertEqual(self.seal(), sealed)
        self.original('unknown', 404)

    def test_play_ack_lost(self):
        self._short_ready()
        before = self.original('deadline:short')
        self.assertEqual(before['status'], 'ready')
        uncertain = self.guide.post('/selection', 'play-one', 202,
                                    call_id=self.call_id, confirm=False)
        self.assertEqual(uncertain, {'status': 'awaiting_ack'})
        actual, = self.state()['actual']
        self.assertEqual(self.state()['queued'], 1)
        self.end_call()
        self.assertIsNone(self.seal()['review_id'])
        self.guide.restart()
        result = self.guide.post('/selection', 'play-one', call_id=self.call_id)
        self.assertEqual(result, {'status': 'played', 'receipt': actual})
        self.reports('deadline:short')
        self.assertEqual(self.play(), [])
        self.assertEqual(self.state()['actual'], [actual])
        self.assertEqual(self.state()['queued'], 0)
        self.assertEqual(len(self.seal()['entries']), 1)

    def test_menu_provenance(self):
        self._short_ready()
        self.switch_beta()
        self.prompt('switch', 'p-b', 4)
        self.digit('b2', '2', 5)
        self.reports('p-b', 'b2')
        plays = self.play()
        self.guide.post('/menus', 'revision', exhibit_id='alpha-short', revision_id='r2',
                        text='新展项讲法。', audio_id='audio:gears:intro:r2')
        self.guide.post('/menus', 'draft', draft_id='new-alpha', rows=[
            {'code': '1', 'exhibit_id': 'alpha-short', 'revision_id': 'r2'},
        ])
        self.guide.post('/menus', 'publish', draft_id='new-alpha', menu_id='alpha-v2', menu_key='alpha')
        self.end_call()
        sealed = self.seal()
        rows = [(entry['actual_order'], entry['selection_id'], entry['provenance'])
                for entry in sealed['entries']]
        self.assertEqual(rows, [
            (1, 'selection:deadline:short', {'round_id': 'round:open', 'menu_id': 'alpha-v1',
              'code': '1', 'exhibit_id': 'alpha-short', 'revision_id': 'r1',
              'audio_id': 'audio:gears:intro:r1'}),
            (2, 'selection:b2', {'round_id': 'round:switch', 'menu_id': 'beta-v1',
              'code': '2', 'exhibit_id': 'beta-item', 'revision_id': 'r1',
              'audio_id': 'audio:tuning-forks:r1'}),
        ])
        self.assertEqual([p['selection_id'] for p in plays], [row[1] for row in rows])
        self.guide.restart()
        self.assertEqual(self.guide.get('/review', 'for-call', call_id=self.call_id), sealed)

    def test_empty_review(self):
        self.guide.post('/call', 'open', call_id=self.call_id, request_id='open', menu_id='alpha-v1')
        self.assertEqual(self.end_call()['boundary']['position'], 0)
        self.assertEqual(self.seal(), {'status': 'sealed', 'review_id': 'review:visit',
                                       'call_id': 'visit', 'entries': []})
