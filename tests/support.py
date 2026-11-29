import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from calls.http_service import build_server


class LocalGuide:
    def __init__(self, db_path):
        self.db_path = db_path
        self.server = None
        self.thread = None
        self.start()

    def start(self):
        server = build_server(self.db_path)
        self.server = server
        host, port = server.server_address
        self.origin = f'http://{host}:{port}'
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    def close(self):
        if self.server is not None:
            self.server.shutdown()
            self.thread.join()
            self.server.server_close()
            self.server = None

    def restart(self):
        self.close()
        self.start()

    def request(self, method, path, action, **fields):
        payload = {'action': action, **fields}
        headers = {}
        body = None
        if method == 'GET':
            path += '?' + urlencode(payload)
        else:
            body = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = Request(self.origin + path, data=body, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def _checked(self, method, path, action, expected_status, fields):
        status, body = self.request(method, path, action, **fields)
        if status != expected_status:
            raise AssertionError(f'{method} {path} {action}: expected {expected_status}, '
                                 f'got {status}: {body}')
        return body

    def get(self, path, action, expected_status=200, **fields):
        return self._checked('GET', path, action, expected_status, fields)

    def post(self, path, action, expected_status=200, **fields):
        return self._checked('POST', path, action, expected_status, fields)

    def receive(self, call_id, *events):
        return [self.post('/events', 'receive', call_id=call_id, event_id=event_id)
                for event_id in events]


class GuideTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='museum-guide-')
        self.addCleanup(self.temp.cleanup)
        self.guide = LocalGuide(Path(self.temp.name) / 'gallery.sqlite')
        self.addCleanup(self.guide.close)
        self.call_id = 'visit'

    def open_alpha(self):
        self.guide.post('/call', 'open', call_id=self.call_id, request_id='open', menu_id='alpha-v1')
        self.prompt('open', 'p-a', 0)
        self.reports('p-a')

    def switch_beta(self):
        return self.guide.post('/call', 'switch', call_id=self.call_id,
                               request_id='switch', menu_id='beta-v1')

    def prompt(self, request, event, tick):
        return self.guide.post('/events', 'prompt', call_id=self.call_id, request_id=request,
                               event_id=event, tick=tick)

    def digit(self, event, key, tick, expected_status=200):
        return self.guide.post('/events', 'digit', expected_status, call_id=self.call_id,
                               event_id=event, digit=key, tick=tick)

    def expiry(self, event, tick, expected_status=200):
        return self.guide.post('/events', 'deadline', expected_status, call_id=self.call_id,
                               digit_event_id=event, tick=tick)

    def reports(self, *events):
        return self.guide.receive(self.call_id, *events)

    def state(self):
        return self.guide.get('/selection', 'status', call_id=self.call_id)

    def original(self, event, expected_status=200):
        return self.guide.get('/selection', 'original', expected_status,
                              call_id=self.call_id, selection_id=f'selection:{event}')

    def play(self):
        return self.guide.post('/selection', 'drain', call_id=self.call_id)['receipts']

    def end_call(self):
        return self.guide.post('/call', 'hangup', call_id=self.call_id, request_id='hangup')

    def seal(self, expected_status=200):
        return self.guide.post('/review', 'seal', expected_status, call_id=self.call_id)


def scenario(case_id, input_, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': input_, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True), flush=True)


def demo():
    path = Path(__file__).resolve().parents[1] / 'data' / 'workday.json'
    workday = json.loads(path.read_text(encoding='utf-8'))
    call_id = workday['call_id']
    with TemporaryDirectory(prefix='museum-workday-') as directory:
        guide = LocalGuide(Path(directory) / 'gallery.sqlite')
        try:
            preview = guide.get('/menus', 'preview', draft_id=workday['draft_id'])
            published = guide.get('/menus', 'frozen', menu_id='alpha-v1')
            instructions = [(row['code'], row['waits']) for row in preview['instructions']]
            if instructions != [('03', False), ('1', True), ('12', False)]:
                raise AssertionError(f'unexpected preview: {instructions}')
            if published['instructions'] != preview['instructions']:
                raise AssertionError('frozen prompts differ from the seeded preview')
            for route, action, fields in workday['actions']:
                guide.post(route, action, call_id=call_id, **fields)
            guide.receive(call_id, *workday['early_reports'])
            pending = guide.get('/selection', 'status', call_id=call_id)
            early = guide.post('/selection', 'drain', call_id=call_id)
            actual = {'before': pending['status'], 'early_play': early['receipts']}
            expected = {'before': 'pending', 'early_play': [],
                        'played': ['alpha-short', 'beta-item']}
            guide.receive(call_id, workday['backfill'])
            playback = guide.post('/selection', 'drain', call_id=call_id)
            actual['played'] = [item['exhibit_id'] for item in playback['receipts']]
            if actual != expected:
                raise AssertionError(f'expected {expected}, got {actual}')
            guide.post('/call', 'hangup', call_id=call_id, request_id='end')
            sealed = guide.post('/review', 'seal', call_id=call_id)
            guide.restart()
            guide.receive(call_id, workday['backfill'], 'key-b')
            if guide.post('/selection', 'drain', call_id=call_id)['receipts']:
                raise AssertionError('replayed reports produced new audio')
            reclaimed = guide.get('/review', 'original', review_id=sealed['review_id'])
            if reclaimed != sealed:
                raise AssertionError('the sealed review changed on reopen')
            downstream = [[entry['actual_order'], entry['selection_id'],
                           entry['provenance']['round_id'], entry['provenance']['menu_id']]
                          for entry in reclaimed['entries']]
            expected_downstream = [[1, 'selection:deadline:key-a', 'round:open', 'alpha-v1'],
                                   [2, 'selection:key-b', 'round:change', 'beta-v1']]
            if downstream != expected_downstream:
                raise AssertionError(f'unexpected review provenance: {downstream}')
            scenario('V6.TiedExpiryFirst', workday, expected, actual, expected_downstream,
                     downstream, ['line/evidence.py', 'selection/decisions.py',
                                  'selection/playback.py', 'review/timeline.py'],
                     '甲的 1 在第 4 拍先届期，乙首响在同拍随后发生。'+
                     '因此甲短先成选，乙的 2 只能选乙项。')
        finally:
            guide.close()


if __name__ == '__main__':
    demo()
