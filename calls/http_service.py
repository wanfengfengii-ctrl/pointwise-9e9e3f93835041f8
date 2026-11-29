import argparse
import json
from dataclasses import asdict, dataclass, is_dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from calls.closing import hang_up_call
from calls.lookup import get_call, initialize_calls, list_pending_prompt_requests
from calls.opening import open_call
from calls.switching import request_menu_switch
from catalog.bootstrap import initialize_catalog, load_gallery_seed, seed_empty_gallery
from catalog.codes import get_code_draft, save_code_draft
from catalog.preview import build_preview
from catalog.publication import get_current_menu, get_frozen_menu, publish_menu
from catalog.scripts import get_revision, save_revision
from guide_store import GuideError, NotFound, open_store, required_text, transaction
from line.deadlines import capture_due_deadline, initialize_deadlines, list_due_deadlines
from line.digits import capture_ambiguous_digit, capture_digit
from line.evidence import export_report, initialize_evidence, receive_event
from line.prompts import get_prompt_playback, play_menu_prompt
from line.rounds import initialize_rounds
from review.lookup import find_review_for_call, get_sealed_review, initialize_reviews
from review.seal import seal_call_review
from selection.clarification import (answer_question, initialize_clarifications,
                                     offer_question)
from selection.decisions import (get_call_selection_status, get_selection,
                                 initialize_decisions, reconcile_selections)
from selection.playback import drain_ready_playback, play_next_selection
from selection.queue import initialize_play_queue
from selection.receipts import initialize_receipts


MAX_BODY = 256_000


def _receive(db_path, call_id, event_id):
    required_text(event_id, 'event_id')
    with open_store(db_path, device=True) as db, transaction(db):
        report = export_report(db, call_id, event_id)
    with open_store(db_path) as db, transaction(db, write=True):
        received = receive_event(db, report)
        reconcile_selections(db, call_id)
    return received


def _deadlines(db, call_id):
    get_call(db, call_id)
    return list_due_deadlines(db, call_id)


def _selection_status(db, call_id):
    get_call(db, call_id)
    return get_call_selection_status(db, call_id)


def _original_selection(db, call_id, selection_id):
    get_call(db, call_id)
    return get_selection(db, call_id, required_text(selection_id, 'selection_id'))


def _review_for_call(db, call_id):
    get_call(db, call_id)
    review = find_review_for_call(db, call_id)
    if review is None:
        raise NotFound(f'no sealed review for {call_id}')
    return review


def _original_review(db, review_id):
    return get_sealed_review(db, required_text(review_id, 'review_id'))


def _one_play(db_path, call_id, confirm=True):
    with open_store(db_path) as db:
        get_call(db, call_id)
        receipt = play_next_selection(db, call_id, confirm=confirm)
    if receipt is None:
        return 200, {'status': 'idle'}
    if not confirm:
        return 202, {'status': 'awaiting_ack'}
    return 200, {'status': 'played', 'receipt': receipt}


def _drain(db_path, call_id):
    with open_store(db_path) as db:
        get_call(db, call_id)
        return 200, {'receipts': drain_ready_playback(db, call_id)}


@dataclass(frozen=True)
class Route:
    handler: object
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    device: bool = False

    def validate(self, fields):
        missing = set(self.required) - fields.keys()
        extra = fields.keys() - set(self.required) - set(self.optional)
        if missing:
            raise GuideError(f'missing fields: {", ".join(sorted(missing))}')
        if extra:
            raise GuideError(f'unknown fields: {", ".join(sorted(extra))}')


READ_ROUTES = {
    ('/menus', 'revision'): Route(get_revision, ('exhibit_id', 'revision_id')),
    ('/menus', 'draft'): Route(get_code_draft, ('draft_id',)),
    ('/menus', 'preview'): Route(build_preview, ('draft_id',)),
    ('/menus', 'frozen'): Route(get_frozen_menu, ('menu_id',)),
    ('/menus', 'current'): Route(get_current_menu, ('menu_key',)),
    ('/call', 'snapshot'): Route(get_call, ('call_id',)),
    ('/call', 'pending-prompts'): Route(list_pending_prompt_requests, ('call_id',), device=True),
    ('/events', 'prompt'): Route(get_prompt_playback, ('call_id', 'request_id'), device=True),
    ('/events', 'deadlines'): Route(_deadlines, ('call_id',), device=True),
    ('/selection', 'status'): Route(_selection_status, ('call_id',)),
    ('/selection', 'original'): Route(_original_selection, ('call_id', 'selection_id')),
    ('/review', 'original'): Route(_original_review, ('review_id',)),
    ('/review', 'for-call'): Route(_review_for_call, ('call_id',)),
}

WRITE_ROUTES = {
    ('/menus', 'revision'): Route(save_revision, ('exhibit_id', 'revision_id', 'text', 'audio_id')),
    ('/menus', 'draft'): Route(save_code_draft, ('draft_id', 'rows')),
    ('/menus', 'publish'): Route(publish_menu, ('menu_id', 'menu_key', 'draft_id')),
    ('/call', 'open'): Route(open_call, ('call_id', 'request_id', 'menu_id'), device=True),
    ('/call', 'switch'): Route(request_menu_switch, ('call_id', 'request_id', 'menu_id'),
                               device=True),
    ('/call', 'hangup'): Route(hang_up_call, ('call_id', 'request_id'), ('tick',), device=True),
    ('/events', 'prompt'): Route(play_menu_prompt, ('call_id', 'request_id', 'event_id', 'tick'),
                                 device=True),
    ('/events', 'digit'): Route(capture_digit, ('call_id', 'event_id', 'tick', 'digit'), device=True),
    ('/events', 'ambiguous-digit'): Route(capture_ambiguous_digit,
                                          ('call_id', 'event_id', 'tick', 'candidates'),
                                          device=True),
    ('/events', 'deadline'): Route(capture_due_deadline, ('call_id', 'digit_event_id', 'tick'),
                                   device=True),
    ('/selection', 'offer'): Route(offer_question, ('call_id', 'event_id', 'request_id'),
                                   device=True),
    ('/selection', 'answer'): Route(answer_question,
                                    ('call_id', 'question_id', 'option_id', 'request_id'),
                                    device=True),
    ('/review', 'seal'): Route(seal_call_review, ('call_id',)),
}


def _receive_request(db_path, call_id, event_id):
    return 200, _receive(db_path, call_id, event_id)


BOUNDARY_ROUTES = {
    ('/events', 'receive'): Route(_receive_request, ('call_id', 'event_id')),
    ('/selection', 'drain'): Route(_drain, ('call_id',)),
    ('/selection', 'play-one'): Route(_one_play, ('call_id',), ('confirm',)),
}


def _dispatch(db_path, method, path, fields):
    action = required_text(fields.pop('action', None), 'action')
    key = (path, action)
    if method == 'POST' and key in BOUNDARY_ROUTES:
        route = BOUNDARY_ROUTES[key]
        route.validate(fields)
        return route.handler(db_path, **fields)
    routes = READ_ROUTES if method == 'GET' else WRITE_ROUTES
    route = routes.get(key)
    if route is None:
        raise NotFound('unknown interface or action')
    route.validate(fields)
    with open_store(db_path, device=route.device) as db:
        with transaction(db, write=method == 'POST'):
            return 200, route.handler(db, **fields)


def _json_default(value):
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f'cannot serialize {type(value).__name__}')


class GuideRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle('GET')

    def do_POST(self):
        self._handle('POST')

    def _get_fields(self, method, target):
        if method == 'GET':
            fields = parse_qs(target.query, keep_blank_values=True)
            if any(len(values) != 1 for values in fields.values()):
                raise GuideError('query parameters must be unique')
            return {name: values[0] for name, values in fields.items()}
        if target.query:
            raise GuideError('POST fields belong in the JSON body')
        if self.headers.get_content_type() != 'application/json':
            raise GuideError('POST requires application/json')
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as exc:
            raise GuideError('invalid Content-Length') from exc
        if not 0 < length <= MAX_BODY:
            raise GuideError('JSON body length is outside the allowed range')
        try:
            fields = json.loads(self.rfile.read(length).decode('utf-8'))
        except (ValueError, RecursionError) as exc:
            raise GuideError('invalid UTF-8 JSON body') from exc
        if not isinstance(fields, dict):
            raise GuideError('JSON body must be an object')
        return fields

    def _handle(self, method):
        try:
            try:
                target = urlsplit(self.path)
            except ValueError as exc:
                raise GuideError('invalid request target') from exc
            fields = self._get_fields(method, target)
            status, result = _dispatch(self.server.db_path, method, target.path, fields)
        except GuideError as exc:
            status, result = exc.status, {'error': str(exc)}
        body = json.dumps(result, ensure_ascii=True, default=_json_default).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def initialize_service(db_path):
    seed = load_gallery_seed()
    with open_store(db_path, device=True) as db:
        db.execute('PRAGMA main.journal_mode = DELETE')
        db.execute('PRAGMA device.journal_mode = DELETE')
        with transaction(db, write=True):
            initialize_catalog(db)
            initialize_calls(db)
            initialize_evidence(db)
            initialize_rounds(db)
            initialize_deadlines(db)
            initialize_decisions(db)
            initialize_play_queue(db)
            initialize_receipts(db)
            initialize_clarifications(db)
            initialize_reviews(db)
            return seed_empty_gallery(db, seed)


def build_server(db_path, port=0):
    path = Path(db_path).resolve()
    initialize_service(path)
    server = ThreadingHTTPServer(('127.0.0.1', port), GuideRequestHandler)
    server.db_path = path
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='Community science museum telephone guide')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8080)
    args = parser.parse_args(argv)
    with build_server(args.db, args.port) as server:
        host, port = server.server_address
        print(f'http://{host}:{port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
