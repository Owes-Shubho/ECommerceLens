"""Settings for the analytics service, read from environment variables (or a .env file)."""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    PORT = int(os.getenv("ANALYTICS_PORT", "5001"))
    # "demo" = generated dataset identical to the frontend's. "csv" arrives with the data layer (Phase 2).
    DATA_SOURCE = os.getenv("DATA_SOURCE", "demo")
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:4000").split(",") if o.strip()]
    # Guardrail limits for executing query plans.
    MAX_RESULT_ROWS = int(os.getenv("MAX_RESULT_ROWS", "500"))
    MAX_EXECUTION_MS = int(os.getenv("MAX_EXECUTION_MS", "3000"))
    # OpenRouter key and models. Without a key the AI layer falls back to the rule-based planner.
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME", "ECommerceLens")
    OPENROUTER_APP_URL = os.getenv("OPENROUTER_APP_URL", "")
    # LLM models, tried in order: the main model first, then each fallback (comma-separated).
    LLM_MODEL = os.getenv("LLM_MODEL", "google/gemma-4-31b-it:free")
    LLM_FALLBACK_MODELS = [m.strip() for m in os.getenv("LLM_FALLBACK_MODELS", "openrouter/free").split(",") if m.strip()]
    LLM_MODELS = list(dict.fromkeys([LLM_MODEL, *LLM_FALLBACK_MODELS]))  # main first, no duplicates
    LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "45"))
    LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "2048"))
    # Seconds to wait before retrying a rate-limited model once (0 = move to the fallback straight away).
    LLM_RATE_LIMIT_WAIT_S = float(os.getenv("LLM_RATE_LIMIT_WAIT_S", "2"))
    # Reasoning ("thinking") mode: default (model decides), off, low, medium or high.
    LLM_REASONING = os.getenv("LLM_REASONING", "default").strip().lower()
    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "60"))
