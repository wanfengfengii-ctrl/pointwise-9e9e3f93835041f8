from dataclasses import dataclass

from catalog.codes import CodeEntry


@dataclass(frozen=True)
class PrefixIndex:
    exact: dict[str, CodeEntry]
    extendable: frozenset[str]


@dataclass(frozen=True)
class PrefixState:
    digits: str = ''
    candidate: str | None = None
    waiting_for: str | None = None


@dataclass(frozen=True)
class PrefixOutcome:
    state: PrefixState
    selected: CodeEntry | None = None


def build_prefix_index(entries):
    exact = {entry.code: entry for entry in entries}
    extendable = frozenset(code[:end] for code in exact for end in range(1, len(code)))
    return PrefixIndex(exact, extendable)


def advance_prefix(index, state, digit, event_id):
    digits = state.digits + digit
    matched = index.exact.get(digits)
    if digits in index.extendable:
        candidate = matched.code if matched is not None else state.candidate
        return PrefixOutcome(PrefixState(digits, candidate, event_id))
    return PrefixOutcome(PrefixState(), matched)


def resolve_expired_prefix(index, state, digit_event_id):
    if state.waiting_for != digit_event_id:
        return PrefixOutcome(state)
    return PrefixOutcome(PrefixState(), index.exact.get(state.candidate))
