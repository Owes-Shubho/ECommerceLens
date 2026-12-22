"""Check the OpenRouter connection from the command line.

Run from the analytics-service folder (with its virtual environment active):

    python scripts/check_llm.py
    python scripts/check_llm.py "Which product category usually has the highest revenue in e-commerce?"

It prints the configured models, sends one short question and shows the reply, the model that
answered, the token counts and the time taken. No data from the dataset is sent.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai import openrouter_client as llm  # noqa: E402
from config import Config  # noqa: E402


def main() -> int:
    question = " ".join(sys.argv[1:]) or "Reply with one short sentence confirming you can help analyse e-commerce sales data."
    print(f"Models (in order): {', '.join(Config.LLM_MODELS)}")
    print(f"Reasoning: {Config.LLM_REASONING} | timeout: {Config.LLM_TIMEOUT_S:.0f}s | max tokens: {Config.LLM_MAX_TOKENS}")
    if not llm.is_configured():
        print("\nOPENROUTER_API_KEY is not set. Add it to analytics-service/.env and run this again.")
        return 1
    print(f"\nQuestion: {question}\nWaiting for the model...")
    try:
        r = llm.chat([{"role": "user", "content": question}], max_tokens=512)
    except llm.LLMError as e:
        print(f"\nFAILED ({e.code}): {e}")
        for a in e.attempts:
            print(f"  - {a['model']}: {a.get('code', 'ok')} {a.get('message', '')}")
        return 2
    print(f"\nAnswer: {r.text}")
    print(f"\nModel: {r.model} | {r.latency_ms} ms | tokens in/out: {r.prompt_tokens}/{r.completion_tokens}")
    if len(r.attempts) > 1:
        print("Fallback used: " + " -> ".join(f"{a['model']} ({a.get('code', 'ok')})" for a in r.attempts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
