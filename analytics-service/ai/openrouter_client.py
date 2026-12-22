"""OpenRouter client: sends chat messages to the configured LLM and falls back to the next model on failure.

The model list comes from Config.LLM_MODELS: the main model (LLM_MODEL, Gemma 4 31B free by default)
followed by LLM_FALLBACK_MODELS. A model is skipped and the next one tried when it is rate limited,
times out, returns a server error or returns an empty answer. Errors that another model would not fix
(a bad key, a bad request) are raised straight away. A truncated answer moves on to the next model,
because reasoning models can spend the whole token budget thinking.

A rate-limited model is retried once after LLM_RATE_LIMIT_WAIT_S seconds before moving on, because
free models are often busy for only a few seconds at peak times.

Only this module talks to the network; the rest of the AI layer calls chat() and gets an LLMResult back.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from config import Config

# Error codes that are worth retrying on the next model in the list.
RETRYABLE = {"rate_limited", "unavailable", "provider_error", "timeout", "empty", "truncated"}


class NotConfigured(RuntimeError):
    """Raised when OPENROUTER_API_KEY is missing."""


class LLMError(RuntimeError):
    """A failed LLM call. `code` is one of: rate_limited, unavailable, provider_error, timeout, empty,
    truncated, auth, bad_request. `attempts` lists every model tried, for logging and the AI observatory."""

    def __init__(self, code: str, message: str, attempts: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.attempts = attempts or []


@dataclass
class LLMResult:
    """A successful answer, with the numbers the observatory and the report need."""

    text: str
    model: str
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    attempts: list[dict] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def is_configured() -> bool:
    """True when an API key is set (no network call)."""
    return bool(Config.OPENROUTER_API_KEY)


def _post(payload: dict, timeout: float) -> dict:
    """POST one request to OpenRouter's chat completions endpoint and return the decoded JSON."""
    headers = {
        "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "X-Title": Config.OPENROUTER_APP_NAME,  # shows the app name on the OpenRouter dashboard
    }
    if Config.OPENROUTER_APP_URL:
        headers["HTTP-Referer"] = Config.OPENROUTER_APP_URL
    req = urllib.request.Request(
        f"{Config.OPENROUTER_BASE_URL}/chat/completions",
        data=json.dumps(payload).encode(),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https endpoint from config
        return json.loads(resp.read())


def _reasoning_option() -> dict | None:
    """Map LLM_REASONING to OpenRouter's `reasoning` field. 'default' sends nothing (the model's own default)."""
    mode = Config.LLM_REASONING
    if mode == "off":
        return {"enabled": False}
    if mode in ("low", "medium", "high"):
        return {"effort": mode, "exclude": True}  # think, but don't return the thinking text
    return None


def _http_error_code(status: int) -> str:
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "auth"
    if status == 404:
        return "unavailable"  # OpenRouter: no provider can serve this model right now (or it was withdrawn)
    if status in (400, 413, 422):
        return "bad_request"
    return "provider_error"  # 402 (no credit), 408, 5xx and anything unexpected


def _call_one(model: str, messages: list[dict], *, json_mode: bool, max_tokens: int,
              temperature: float, timeout: float) -> LLMResult:
    """Call a single model and validate the answer. Raises LLMError on any problem."""
    payload: dict = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    reasoning = _reasoning_option()
    if reasoning:
        payload["reasoning"] = reasoning

    started = time.perf_counter()
    try:
        data = _post(payload, timeout)
    except urllib.error.HTTPError as e:  # must come before URLError (it is a subclass)
        try:
            detail = json.loads(e.read() or b"{}").get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        raise LLMError(_http_error_code(e.code), f"HTTP {e.code} from {model}: {detail or e.reason}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise LLMError("timeout", f"No answer from {model} within {timeout:.0f}s ({e})") from e
    latency_ms = round((time.perf_counter() - started) * 1000)

    if "error" in data:  # OpenRouter can return 200 with an error body
        err = data["error"] or {}
        code = _http_error_code(int(err.get("code", 500))) if str(err.get("code", "")).isdigit() else "provider_error"
        raise LLMError(code, f"{model}: {err.get('message', 'unknown error')}")

    choices = data.get("choices") or []
    if not choices:
        raise LLMError("empty", f"{model} returned no choices")
    choice = choices[0]
    text = ((choice.get("message") or {}).get("content") or "").strip()
    finish = choice.get("finish_reason") or choice.get("native_finish_reason") or "unknown"
    if finish == "length":
        raise LLMError("truncated", f"{model} stopped at the token limit ({max_tokens}); the answer is incomplete")
    if not text:
        raise LLMError("empty", f"{model} returned an empty answer")

    usage = data.get("usage") or {}
    return LLMResult(
        text=text,
        model=data.get("model", model),
        finish_reason=finish,
        prompt_tokens=int(usage.get("prompt_tokens", 0)),
        completion_tokens=int(usage.get("completion_tokens", 0)),
        latency_ms=latency_ms,
    )


def chat(messages: list[dict], *, model: str | None = None, json_mode: bool = False,
         max_tokens: int | None = None, temperature: float = 0.2, timeout: float | None = None) -> LLMResult:
    """Send `messages` (OpenAI format: [{"role": "system"|"user"|"assistant", "content": str}]).

    Tries `model` alone if given, otherwise every model in Config.LLM_MODELS in order.
    Returns the first valid answer; raises NotConfigured without a key, LLMError if every model fails.
    """
    if not is_configured():
        raise NotConfigured("OPENROUTER_API_KEY is not set in analytics-service/.env")
    models = [model] if model else list(Config.LLM_MODELS)
    max_tokens = max_tokens or Config.LLM_MAX_TOKENS
    timeout = timeout or Config.LLM_TIMEOUT_S

    attempts: list[dict] = []
    last: LLMError | None = None
    wait = Config.LLM_RATE_LIMIT_WAIT_S
    for i, m in enumerate(models):
        tries = 2 if wait > 0 and i == 0 else 1  # only the main model gets a second chance after a short wait
        for n in range(tries):
            try:
                result = _call_one(m, messages, json_mode=json_mode, max_tokens=max_tokens,
                                   temperature=temperature, timeout=timeout)
            except LLMError as e:
                attempts.append({"model": m, "ok": False, "code": e.code, "message": str(e)})
                last = e
                if e.code == "rate_limited" and n + 1 < tries:
                    time.sleep(wait)
                    continue
                break
            attempts.append({"model": m, "ok": True, "latencyMs": result.latency_ms})
            result.attempts = attempts
            return result
        if last is not None and last.code not in RETRYABLE:
            break

    assert last is not None
    raise LLMError(last.code, str(last), attempts)
