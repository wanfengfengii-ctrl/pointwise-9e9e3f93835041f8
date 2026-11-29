import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class GuideError(Exception):
    status = 400


class NotFound(GuideError):
    status = 404


class Conflict(GuideError):
    status = 409


ID_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,80}')
MAX_TICK = (1 << 63) - 4


def identifier(value, field):
    if not isinstance(value, str) or ID_PATTERN.fullmatch(value) is None:
        raise GuideError(f'invalid {field}')
    return value


def required_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise GuideError(f'{field} must be non-empty text')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise GuideError(f'{field} must be valid Unicode') from exc
    return value


def check_tick(tick):
    if type(tick) is not int or not 0 <= tick <= MAX_TICK:
        raise GuideError('tick must be a non-negative integer within clock range')
    return tick


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


@contextmanager
def open_store(path, *, device=False):
    path = Path(path)
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        if device:
            device_path = path.with_name(f'{path.name}.line')
            db.execute('ATTACH DATABASE ? AS device', (str(device_path),))
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=False):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise
