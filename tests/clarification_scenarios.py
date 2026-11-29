import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import LocalGuide


MENU = "clarification-v1"
EXHIBITS = {"1": "alpha-short", "12": "alpha-long", "2": "beta-item", "03": "lens"}


def publish(guide):
    rows = [dict(code=code, exhibit_id=exhibit, revision_id="r1")
            for code, exhibit in EXHIBITS.items()]
    guide.post("/menus", "draft", draft_id="clarification-draft", rows=rows)
    guide.post("/menus", "publish", draft_id="clarification-draft",
               menu_id=MENU, menu_key="clarification")


class Call:
    def __init__(self, guide, call_id):
        self.guide = guide
        self.call_id = call_id
        self.post("/call", "open", request_id="open", menu_id=MENU)
        self.post("/events", "prompt", request_id="open", event_id="p", tick=0)
        self.receive("p")

    def post(self, path, action, status=200, **fields):
        return self.guide.post(path, action, status, call_id=self.call_id, **fields)

    def receive(self, *events):
        return self.guide.receive(self.call_id, *events)

    def key(self, event, digit, tick):
        return self.post("/events", "digit", event_id=event, digit=digit, tick=tick)

    def ambiguous(self, candidates, status=200):
        return self.post("/events", "ambiguous-digit", status,
                         event_id="u", candidates=candidates, tick=1)

    def offer(self, request):
        result = self.post("/selection", "offer", event_id="u", request_id=request)
        assert result["status"] == "offered", result
        assert result["mode"] in {"digit", "list"}, result
        options = result["options"]
        assert len(options) == 2 and len({o["option_id"] for o in options}) == 2, result
        return result

    def answer(self, question, option, request="answer", status=200):
        return self.post("/selection", "answer", status, question_id=question["question_id"],
                         option_id=option, request_id=request)

    def take(self, expected):
        rows = self.post("/selection", "drain")["receipts"]
        observed = [(r["selection_id"], r["code"]) for r in rows]
        assert observed == expected, (self.call_id, expected, observed)
        for row in rows:
            assert (row["menu_id"], row["round_id"], row["exhibit_id"], row["revision_id"]) == (
                MENU, "round:open", EXHIBITS[row["code"]], "r1"), row
        return rows


def list_signature(option):
    return [(row["selection_id"], row["code"]) for row in option["selections"]]


def select(question, digit, selections):
    if question["mode"] == "digit":
        matches = [o for o in question["options"] if o["digit"] == digit]
    else:
        matches = [o for o in question["options"] if list_signature(o) == selections]
    assert len(matches) == 1, (question, digit, selections)
    return matches[0]["option_id"]


def baseline(guide):
    for name, first, expected in (
        ("ordinary-single", None, [("selection:v", "2")]),
        ("ordinary-long", "1", [("selection:v", "12")]),
        ("ordinary-repeat", "2", [("selection:u", "2"), ("selection:v", "2")]),
    ):
        call = Call(guide, name)
        if first is not None:
            call.key("u", first, 1)
        call.key("v", "2", 2)
        call.receive("v")
        if first is not None:
            call.take([])
            call.receive("u")
        played = call.take(expected)
        call.post("/call", "hangup", request_id="end")
        book = call.post("/review", "seal")
        assert [r["selection_id"] for r in book["entries"]] == [r["selection_id"] for r in played]
        guide.restart()
        assert guide.get("/review", "original", review_id=book["review_id"]) == book
        call.take([])


def late_offer(guide):
    call = Call(guide, "late-offer")
    first = call.ambiguous(["1", "2"])
    assert first == call.ambiguous(["1", "2"])
    call.ambiguous(["1", "4"], 409)
    assert (first["event_id"], first["position"], first["tick"]) == ("u", 2, 1), first
    assert sorted(first["data"]["candidates"]) == ["1", "2"], first
    call.post("/call", "switch", 409, request_id="switch", menu_id="beta-v1")
    call.key("v", "2", 2)
    due = guide.get("/events", "deadlines", call_id=call.call_id)
    assert [(d["event_id"], d["due_tick"]) for d in due] == [("deadline:u", 4), ("deadline:v", 5)], due
    assert call.receive("u", "u") == [first, first]
    call.take([])
    old = call.offer("early")
    chosen = select(old, "1", [])
    select(old, "2", [("selection:u", "2")])
    call.receive("v")
    call.take([])
    assert call.offer("early") == old
    if old["mode"] == "list":
        call.answer(old, chosen, request="outdated", status=409)
        call.take([])
        final = call.offer("fresh")
        assert final["mode"] == old["mode"] and final["question_id"] != old["question_id"], final
        chosen = select(final, "1", [("selection:v", "12")])
    else:
        final = old
    receipt = call.answer(final, chosen)
    assert receipt["option_id"] == chosen, receipt
    guide.restart()
    assert call.answer(final, chosen) == receipt
    other = next(o["option_id"] for o in final["options"] if o["option_id"] != chosen)
    call.answer(final, other, status=409)
    played, = call.take([("selection:v", "12")])
    original = guide.get("/selection", "original", call_id=call.call_id, selection_id="selection:v")
    assert original["receipt"] == played, original
    call.take([])
    print("late offer", final["mode"], played["selection_id"], played["code"])
    switched = Call(guide, "switch-first")
    switched.post("/call", "switch", request_id="switch", menu_id="beta-v1")
    switched.ambiguous(["1", "2"], 409)


def gap_and_order(guide):
    call = Call(guide, "gap-and-order")
    call.key("front0", "0", 0)
    call.key("front3", "3", 0)
    call.ambiguous(["1", "2"])
    call.key("v", "2", 2)
    call.key("tail0", "0", 3)
    call.key("tail3", "3", 3)
    call.receive("front0", "front3", "v", "tail0", "tail3")
    state = guide.get("/selection", "status", call_id=call.call_id)
    assert (state["status"], state["first_missing"]) == ("pending", 4), state
    call.take([("selection:front3", "03")])
    call.receive("u")
    call.take([])
    question = call.offer("both")
    expected = [("selection:u", "2"), ("selection:v", "2"), ("selection:tail3", "03")]
    complete_list = [("selection:front3", "03"), *expected]
    call.answer(question, select(question, "2", complete_list))
    call.take(expected)
    call.take([])


def shared_and_closed(guide):
    shared = Call(guide, "shared")
    shared.ambiguous(["4", "5"])
    shared.key("zero", "0", 2)
    shared.key("three", "3", 3)
    shared.receive("three", "zero", "u")
    shared.take([("selection:three", "03")])

    closed = Call(guide, "closed")
    closed.ambiguous(["1", "2"])
    closed.key("v", "2", 2)
    closed.receive("u")
    question = closed.offer("before-end")
    chosen = select(question, "2", [("selection:u", "2")])
    closed.post("/call", "hangup", request_id="end")
    closed.answer(question, chosen, status=409)
    assert closed.post("/review", "seal")["review_id"] is None
    closed.receive("v")
    closed.take([])
    book = closed.post("/review", "seal")
    assert (book["status"], book["entries"]) == ("sealed", []), book
    guide.restart()
    assert guide.get("/review", "original", review_id=book["review_id"]) == book


def deadline(guide):
    call = Call(guide, "shared-deadline")
    call.ambiguous(["1", "2"])
    call.post("/events", "deadline", digit_event_id="u", tick=4)
    call.key("v", "2", 4)
    call.receive("u", "v")
    call.take([])
    call.receive("deadline:u")
    call.take([])
    question = call.offer("expired")
    expected = [("selection:deadline:u", "1"), ("selection:v", "2")]
    call.answer(question, select(question, "1", expected))
    call.take(expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("baseline", "feature"))
    args = parser.parse_args()
    with TemporaryDirectory(prefix="museum-clarification-") as directory:
        guide = LocalGuide(Path(directory) / "gallery.sqlite")
        try:
            publish(guide)
            if args.mode == "baseline":
                baseline(guide)
            else:
                late_offer(guide)
                gap_and_order(guide)
                shared_and_closed(guide)
                deadline(guide)
        finally:
            guide.close()
    print("Clarification scenario passed:", args.mode)


if __name__ == "__main__":
    main()
