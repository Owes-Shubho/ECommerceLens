"""The 3-phase Text-to-Code pipeline (Task B2), live on the configured OpenRouter model.

    question ─► guardrails ─► Phase 1: the LLM writes pandas code (schema-aware prompt + last 5 turns)
                                 │
                                 ▼
                         Phase 2: the sandbox runs the code on the real data
                                 │  fails? → send the error back to the LLM once, run the fixed code
                                 ▼
                         Phase 3: the LLM writes the Markdown answer, picks a chart and a caption
                                   from the result only

Every LLM call is validated (empty answer, truncated answer, timeout, invalid JSON) and logged with
its model, tokens and latency. Nothing is simulated: without an API key the endpoint says so.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from data.loader import get_dataset
from guardrails import audit, input_guard, pii_guard

from . import memory, openrouter_client as llm, prompts
from .sandbox import SandboxError, SandboxResult, run_code

CHART_TYPES = {"bar", "line", "scatter", "table", "none"}
_log: deque = deque(maxlen=500)
_log_lock = threading.Lock()


class PipelineError(Exception):
    """A step failed in a way the user should see. `code` is a short machine-readable reason."""

    def __init__(self, code: str, message: str, calls: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.calls = calls or []


# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------
def parse_json(text: str) -> dict:
    """Read a JSON object from a model reply, also when it is wrapped in ``` fences or prose."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if fence:
        t = fence.group(1)
    try:
        out = json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start < 0 or end <= start:
            raise
        out = json.loads(t[start:end + 1])
    if not isinstance(out, dict):
        raise json.JSONDecodeError("not an object", t, 0)
    return out


def _call(stage: str, messages: list[dict], calls: list[dict], max_tokens: int | None = None) -> dict:
    """One LLM call in JSON mode; records it in `calls` and returns the parsed JSON."""
    try:
        r = llm.chat(messages, json_mode=True, max_tokens=max_tokens, temperature=0.1)
    except llm.LLMError as e:
        calls.append({"stage": stage, "ok": False, "error": e.code, "attempts": e.attempts})
        tried = list(dict.fromkeys(a["model"] for a in e.attempts))
        if len(tried) > 1 and e.code in llm.RETRYABLE:
            raise PipelineError(f"llm_{e.code}", f"All {len(tried)} configured AI models are busy or unavailable right now ("
                                + ", ".join(f"{m.split('/')[-1]}: {next(a['code'] for a in reversed(e.attempts) if a['model'] == m)}" for m in tried)
                                + "). Free models are often congested at peak times: try again in a minute, or add a paid fallback model in LLM_FALLBACK_MODELS.", calls) from e
        msg = {
            "unavailable": "The AI model is not available from any provider right now. Try again, or choose another model in LLM_MODEL.",
            "rate_limited": "The AI models are busy right now (rate limited). Wait a minute and try again.",
            "timeout": "The AI model did not answer in time. Try again, or ask a simpler question.",
            "truncated": "The AI model's answer was cut off (token limit). Ask a narrower question.",
            "empty": "The AI model returned an empty answer. Try again.",
            "auth": "The OpenRouter API key was rejected. Check OPENROUTER_API_KEY in analytics-service/.env.",
        }.get(e.code, f"The AI model call failed: {e}")
        raise PipelineError(f"llm_{e.code}", msg, calls) from e
    entry = {"stage": stage, "ok": True, "model": r.model, "promptTokens": r.prompt_tokens, "completionTokens": r.completion_tokens,
             "latencyMs": r.latency_ms, "attempts": r.attempts}
    calls.append(entry)
    try:
        return parse_json(r.text)
    except json.JSONDecodeError as e:
        entry["ok"] = False
        entry["error"] = "invalid_json"
        raise PipelineError("llm_invalid_json", "The AI model did not reply in the expected format. Try asking again.", calls) from e


def tables() -> dict:
    ds = get_dataset()
    t = {"orders": ds.orders, "customers": ds.customers, "products": ds.products}
    if ds.items is not None:
        t["order_items"] = ds.items
    return t


def pick_chart(res: SandboxResult, suggested: dict | None) -> dict:
    """Use the model's chart if its columns exist; otherwise choose one from the result's shape."""
    if res.kind == "value" or not res.rows:
        return {"type": "none", "x": "", "y": ""}
    cols = res.columns
    s = suggested or {}
    t = str(s.get("type", "")).lower()
    if t in CHART_TYPES and (t in ("table", "none") or (s.get("x") in cols and s.get("y") in cols)):
        return {"type": t, "x": s.get("x", "") or "", "y": s.get("y", "") or ""}
    sample = res.rows[0]
    numeric = [c for c in cols if isinstance(sample.get(c), (int, float)) and not isinstance(sample.get(c), bool)]
    labels = [c for c in cols if c not in numeric]
    if not numeric:
        return {"type": "table", "x": "", "y": ""}
    if labels:
        x = labels[0]
        periodic = all(re.fullmatch(r"\d{4}(-\d{2})?(-\d{2})?|\d{4}Q\d", str(r.get(x, ""))) for r in res.rows[:20])
        return {"type": "line" if periodic and len(res.rows) > 2 else "bar", "x": x, "y": numeric[0]}
    if len(numeric) >= 2:
        return {"type": "scatter", "x": numeric[0], "y": numeric[1]}
    return {"type": "table", "x": "", "y": ""}


def _record(entry: dict) -> None:
    with _log_lock:
        _log.append(entry)


def requests_log(limit: int = 200) -> list[dict]:
    with _log_lock:
        return list(_log)[-limit:]


def _summary(calls: list[dict]) -> dict:
    ok = [c for c in calls if c.get("model")]
    return {
        "calls": calls,
        "models": sorted({c["model"] for c in ok}),
        "promptTokens": sum(c["promptTokens"] for c in ok),
        "completionTokens": sum(c["completionTokens"] for c in ok),
        "totalTokens": sum(c["promptTokens"] + c["completionTokens"] for c in ok),
        "llmLatencyMs": sum(c["latencyMs"] for c in ok),
    }


# ---------------------------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------------------------
def ask(question: str, conversation_id: str | None = None) -> dict:
    """Answer one question. Always returns a dict with status answered, blocked or error."""
    q = question.strip()
    t0 = time.perf_counter()
    base = {"id": uuid.uuid4().hex[:12], "question": q, "conversationId": conversation_id,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    block = input_guard.check(q) or pii_guard.check(q)
    if block:
        audit.record(block.rule, "blocked", q)
        out = {**base, "status": "blocked", "guard": {"outcome": "blocked", "rule": block.rule}, "answer": block.message,
               "llm": _summary([]), "elapsedMs": round((time.perf_counter() - t0) * 1000), "memoryTurns": len(memory.turns(conversation_id))}
        _record(out)
        return out
    if not llm.is_configured():
        raise PipelineError("llm_not_configured", "The AI assistant needs an OpenRouter API key: set OPENROUTER_API_KEY in analytics-service/.env and restart.")

    calls: list[dict] = []
    retried = False
    code: str | None = None
    try:
        # Phase 1: code generation
        messages = [{"role": "system", "content": prompts.code_system_prompt()}, *memory.as_messages(conversation_id), {"role": "user", "content": q}]
        gen = _call("generate_code", messages, calls)

        if not gen.get("needs_data", True) or not str(gen.get("code", "")).strip():
            answer = str(gen.get("answer") or "I can answer questions about orders, revenue, profit, customers, products, delivery and returns.")
            turns = memory.add(conversation_id, {"question": q, "answer": answer})
            audit.record("Input Guard", "passed", q)
            out = {**base, "status": "answered", "guard": {"outcome": "passed", "rule": None}, "answer": answer, "plan": None, "code": None,
                   "result": None, "chart": {"type": "none", "x": "", "y": ""}, "caption": "", "retried": False,
                   "llm": _summary(calls), "memoryTurns": turns, "elapsedMs": round((time.perf_counter() - t0) * 1000)}
            _record(out)
            return out

        code, plan = str(gen["code"]).strip(), str(gen.get("plan", "")).strip()

        # Phase 2: run in the sandbox, with one automatic repair
        try:
            res = run_code(code, tables())
        except SandboxError as first:
            retried = True
            audit.record(f"Execution Guard: {first.kind}", "repaired", q)
            messages += [{"role": "assistant", "content": json.dumps({"needs_data": True, "plan": plan, "code": code})},
                         {"role": "user", "content": prompts.fix_prompt(str(first))}]
            fixed = _call("fix_code", messages, calls)
            code, plan = str(fixed.get("code", "")).strip(), str(fixed.get("plan", plan)).strip()
            try:
                res = run_code(code, tables())
            except SandboxError as second:
                raise PipelineError(f"code_{second.kind}", f"The generated code failed twice. Last error: {second}", calls) from second

        # Phase 3: answer, chart and caption from the result
        fmt = _call("write_answer", [{"role": "system", "content": prompts.ANSWER_SYSTEM},
                                     {"role": "user", "content": prompts.answer_user_prompt(q, plan, code, res.preview())}], calls)
        answer = str(fmt.get("answer", "")).strip()
        if not answer:
            raise PipelineError("llm_empty", "The AI model returned an empty answer. Try again.", calls)
        chart = pick_chart(res, fmt.get("chart") if isinstance(fmt.get("chart"), dict) else None)
        caption = str(fmt.get("caption", "")).strip()

        turns = memory.add(conversation_id, {"question": q, "plan": plan, "code": code, "answer": answer})
        audit.record("All guardrails", "repaired" if retried else "passed", q)
        out = {**base, "status": "answered", "guard": {"outcome": "repaired" if retried else "passed", "rule": None}, "answer": answer,
               "plan": plan, "code": code, "result": res.to_json(), "chart": chart, "caption": caption, "retried": retried,
               "llm": _summary(calls), "memoryTurns": turns, "elapsedMs": round((time.perf_counter() - t0) * 1000)}
        _record(out)
        return out
    except PipelineError as error:
        out = {**base, "status": "error", "guard": {"outcome": "passed", "rule": None}, "error": {"code": error.code, "message": str(error)},
               "answer": str(error), "retried": retried, "code": code, "llm": _summary(error.calls or calls),
               "memoryTurns": len(memory.turns(conversation_id)), "elapsedMs": round((time.perf_counter() - t0) * 1000)}
        _record(out)
        return out
