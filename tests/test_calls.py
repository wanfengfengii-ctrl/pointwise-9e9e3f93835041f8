from tests.support import GuideTest, scenario


class CallTests(GuideTest):
    def test_long_code_before_deadline(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.reports('a1')
        self.assertEqual(self.play(), [])
        self.digit('a2', '2', 2)
        self.reports('a2')
        actual = self.play()
        self.assertEqual([(item['exhibit_id'], item['code'], item['round_id']) for item in actual],
                         [('alpha-long', '12', 'round:open')])
        self.assertEqual(self.original('a2')['receipt'], actual[0])

    def test_short_code_on_deadline(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.reports('a1')
        self.expiry('a1', 3, 400)
        self.assertEqual(self.play(), [])
        self.expiry('a1', 4)
        self.reports('deadline:a1')
        actual = self.play()
        self.assertEqual([(item['exhibit_id'], item['selection_id']) for item in actual],
                         [('alpha-short', 'selection:deadline:a1')])

    def test_late_menu_prompt(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.reports('a1')
        self.switch_beta()
        self.prompt('switch', 'p-b', 2)
        self.digit('b2', '2', 3)
        self.reports('b2')
        self.assertEqual(self.state()['status'], 'pending')
        self.assertEqual(self.original('b2')['status'], 'pending')
        self.assertEqual(self.play(), [])
        self.assertEqual(self.state()['actual'], [])
        self.reports('p-b')
        actual = self.play()
        self.assertEqual([(p['exhibit_id'], p['round_id']) for p in actual],
                         [('beta-item', 'round:switch')])
        self.assertEqual(self.original('b2')['selection_id'], 'selection:b2')
        self.end_call()
        entry = self.seal()['entries'][0]
        self.assertEqual(entry['provenance']['menu_id'], 'beta-v1')
        self.assertEqual(entry['selection_id'], 'selection:b2')

    def test_late_short_selection(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.reports('a1')
        self.switch_beta()
        self.expiry('a1', 4)
        self.prompt('switch', 'p-b', 5)
        self.digit('b2', '2', 6)
        self.reports('p-b', 'b2')
        self.assertEqual(self.original('b2')['status'], 'pending')
        self.assertEqual(self.play(), [])
        self.reports('deadline:a1')
        plays = self.play()
        self.assertEqual([(item['exhibit_id'], item['round_id'], item['actual_order']) for item in plays],
                         [('alpha-short', 'round:open', 1), ('beta-item', 'round:switch', 2)])
        self.guide.restart()
        self.reports('b2', 'deadline:a1', 'p-b')
        self.assertEqual(self.play(), [])
        self.assertEqual(self.state()['actual'], plays)
        self.assertEqual(self.original('deadline:a1')['receipt'], plays[0])

    def test_stale_deadline(self):
        self.open_alpha()
        self.digit('first', '1', 1)
        self.digit('finish', '2', 2)
        self.digit('second', '1', 3)
        self.reports('first', 'finish', 'second')
        self.assertEqual([item['exhibit_id'] for item in self.play()], ['alpha-long'])
        self.expiry('first', 4)
        self.reports('deadline:first')
        self.assertEqual(self.original('deadline:first')['status'], 'no_selection')
        self.assertEqual(self.play(), [])
        self.expiry('second', 6)
        self.reports('deadline:second')
        self.assertEqual(self.state()['first_missing'], 6)
        self.assertEqual(self.play(), [])
        self.reports('deadline:finish')
        actual = self.play()
        self.assertEqual([(item['exhibit_id'], item['selection_id']) for item in actual],
                         [('alpha-short', 'selection:deadline:second')])
        self.assertEqual([item['exhibit_id'] for item in self.state()['actual']],
                         ['alpha-long', 'alpha-short'])

    def test_request_before_prompt(self):
        self.open_alpha()
        self.digit('a1', '1', 1)
        intent = self.switch_beta()
        self.assertEqual(self.guide.get('/call', 'pending-prompts', call_id=self.call_id), [intent])
        self.digit('a2', '2', 2)
        self.reports('a1', 'a2')
        parked = self.play()
        self.assertEqual([(item['exhibit_id'], item['menu_id']) for item in parked],
                         [('alpha-long', 'alpha-v1')])
        sounded = self.prompt('switch', 'p-b', 3)
        self.assertEqual(self.guide.get('/call', 'pending-prompts', call_id=self.call_id), [])
        self.assertEqual(self.guide.get('/events', 'prompt', call_id=self.call_id,
                                        request_id='switch'), sounded)
        self.assertEqual(self.prompt('switch', 'p-b', 3), sounded)
        self.assertEqual(self.switch_beta(), intent)
        self.reports('p-b')
        self.assertEqual(self.state()['actual'], parked)

    def test_event_identity(self):
        self.open_alpha()
        self.digit('input', '２', 1, 400)
        first = self.digit('input', '1', 1)
        self.assertEqual(self.digit('input', '1', 1), first)
        self.digit('input', '2', 1, 409)
        self.digit('input', '1', 2, 409)
        self.assertEqual(self.reports('input', 'input'), [first, first])
        self.digit('finish', '2', 2)
        self.reports('finish')
        self.assertEqual([item['exhibit_id'] for item in self.play()], ['alpha-long'])

    def _tied_handoff(self, expiry_first):
        self.open_alpha()
        self.digit('a1', '1', 1)
        self.reports('a1')
        self.switch_beta()
        if expiry_first:
            self.expiry('a1', 4)
            self.prompt('switch', 'p-b', 4)
        else:
            self.prompt('switch', 'p-b', 4)
            self.expiry('a1', 4)
        self.digit('b2', '2', 5)
        self.reports('b2', 'p-b')
        pending = self.state()
        actual = {'pending': pending['status'], 'early_play': self.play()}
        self.assertEqual(self.original('b2')['status'], 'pending')
        original = self.reports('deadline:a1')[0]
        expected_position = 3 if expiry_first else 4
        self.assertEqual((original['tick'], original['position']), (4, expected_position))
        actual['played'] = [row['exhibit_id'] for row in self.play()]
        expected = {'pending': 'pending', 'early_play': [],
                    'played': ['alpha-short', 'beta-item'] if expiry_first else ['beta-item']}
        self.assertEqual(actual, expected)
        self.end_call()
        sealed = self.seal()
        downstream = [[row['selection_id'], row['provenance']['round_id'],
                       row['provenance']['menu_id']] for row in sealed['entries']]
        expected_downstream = [['selection:b2', 'round:switch', 'beta-v1']]
        if expiry_first:
            expected_downstream.insert(0, ['selection:deadline:a1', 'round:open', 'alpha-v1'])
        self.assertEqual(downstream, expected_downstream)
        scenario('V6.TiedExpiryFirst' if expiry_first else 'V5.TiedSwitchFirst',
                 {'alpha_input': '1', 'tick': 4, 'expiry_first': expiry_first,
                  'report_order': ['b2', 'p-b', 'deadline:a1']}, expected, actual,
                 expected_downstream, downstream,
                 ['line/evidence.py', 'selection/decisions.py', 'selection/playback.py',
                  'review/timeline.py'],
                 '手算旧届期在先选甲短，乙首响在先丢弃旧输入，两种情形的新键均选乙项。')

    def test_tied_switch_first(self):
        self._tied_handoff(expiry_first=False)

    def test_tied_expiry_first(self):
        self._tied_handoff(expiry_first=True)

    def test_safe_prefix_can_play_across_gap(self):
        self.open_alpha()
        self.digit('zero', '0', 1)
        self.digit('three', '3', 2)
        self.reports('zero', 'three')
        self.switch_beta()
        self.prompt('switch', 'p-b', 3)
        self.digit('b2', '2', 3)
        self.reports('b2')
        self.assertEqual(self.state()['status'], 'pending')
        early = self.play()
        self.assertEqual([(p['exhibit_id'], p['code']) for p in early], [('lens', '03')])
        self.reports('p-b')
        self.assertEqual([p['exhibit_id'] for p in self.play()], ['beta-item'])
        self.assertEqual([p['actual_order'] for p in self.state()['actual']], [1, 2])

    def test_wait_retains_most_recent_complete_code(self):
        self.guide.post('/menus', 'draft', draft_id='deep', rows=[
            {'code': '1', 'exhibit_id': 'alpha-short', 'revision_id': 'r1'},
            {'code': '123', 'exhibit_id': 'alpha-long', 'revision_id': 'r1'},
        ])
        self.guide.post('/menus', 'publish', draft_id='deep', menu_id='deep-v1', menu_key='deep')
        self.guide.post('/call', 'open', call_id=self.call_id, request_id='deep', menu_id='deep-v1')
        self.prompt('deep', 'p-deep', 0)
        self.digit('deep1', '1', 1)
        self.digit('deep2', '2', 2)
        self.expiry('deep2', 5)
        self.reports('p-deep', 'deep1', 'deep2', 'deadline:deep1', 'deadline:deep2')
        self.assertEqual(self.original('deadline:deep1')['status'], 'no_selection')
        self.assertEqual([(p['code'], p['exhibit_id']) for p in self.play()],
                         [('1', 'alpha-short')])

    def test_unmatched_attempt_clears_prefix(self):
        self.open_alpha()
        self.digit('first', '1', 1)
        self.digit('bad', '9', 2)
        self.digit('zero', '0', 3)
        self.digit('three', '3', 3)
        self.reports('first', 'bad', 'zero', 'three')
        self.assertEqual(self.original('bad')['status'], 'no_selection')
        self.assertEqual([p['exhibit_id'] for p in self.play()], ['lens'])
