"""Conversation memory: the last 5 question/answer turns per conversation (Task B4).

Each turn keeps the question, the plan, the code and a short version of the answer, so the model
can resolve follow-ups like "what about profit?" or "only for 2024". Held in memory here; the
Express API stores full chat history in MongoDB.
"""
from __future__ import annotations

import threading
from collections import OrderedDict, deque

MAX_TURNS = 5
MAX_CONVERSATIONS = 1000
_store: "OrderedDict[str, deque]" = OrderedDict()
_lock = threading.Lock()


def turns(conversation_id: str | None) -> list[dict]:
    if not conversation_id:
        return []
    with _lock:
        return list(_store.get(conversation_id, ()))


def add(conversation_id: str | None, turn: dict) -> int:
    """Store a turn; return how many turns the conversation now remembers."""
    if not conversation_id:
        return 0
    with _lock:
        d = _store.setdefault(conversation_id, deque(maxlen=MAX_TURNS))
        d.append(turn)
        _store.move_to_end(conversation_id)
        while len(_store) > MAX_CONVERSATIONS:
            _store.popitem(last=False)
        return len(d)


def clear(conversation_id: str) -> None:
    with _lock:
        _store.pop(conversation_id, None)


def as_messages(conversation_id: str | None) -> list[dict]:
    """Earlier turns as chat messages for the code-writing step."""
    msgs: list[dict] = []
    for t in turns(conversation_id):
        msgs.append({"role": "user", "content": t["question"]})
        if t.get("code"):
            msgs.append({"role": "assistant", "content": _json({"needs_data": True, "plan": t.get("plan", ""), "code": t["code"]})})
            if t.get("answer"):
                msgs.append({"role": "user", "content": f"(Answer shown to the user: {t['answer'][:300]})"})
                msgs.append({"role": "assistant", "content": "Noted."})
        else:
            msgs.append({"role": "assistant", "content": _json({"needs_data": False, "answer": t.get("answer", "")[:300]})})
    return msgs


def _json(d: dict) -> str:
    import json

    return json.dumps(d, ensure_ascii=False)
