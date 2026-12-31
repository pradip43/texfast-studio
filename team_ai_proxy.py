"""Server-side Team AI Proxy with per-user daily rate limiting (pure Python stdlib).

Allows collaborators without local Ollama or personal API keys to use AI Assist
and Auto-Diagnose & Fix safely. The API key lives strictly in server environment
variables (never shipped to browsers or desktop bundles).

Environment variables:
  TEXFAST_AI_API_KEY      - API key for an OpenAI-compatible chat endpoint
  TEXFAST_AI_API_URL      - Base URL (default: https://api.openai.com/v1)
  TEXFAST_AI_MODEL        - Model name (default: gpt-4o-mini)
  TEXFAST_AI_DAILY_LIMIT  - Max AI requests per user per day (default: 30)
"""
from __future__ import annotations

import os
import threading
import time
from typing import Dict, Tuple


def _today_str() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


class DailyQuotaTracker:
    """Thread-safe per-user daily request counter with automatic UTC day rollover."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._day = _today_str()
        self._counts: Dict[str, int] = {}

    def _rollover(self, now_day: str) -> None:
        if now_day != self._day:
            self._day = now_day
            self._counts.clear()

    def remaining(self, user_key: str, limit: int, today: str | None = None) -> int:
        day = today or _today_str()
        with self._lock:
            self._rollover(day)
            used = self._counts.get(user_key or "default", 0)
            return max(0, int(limit) - used)

    def consume(self, user_key: str, limit: int, today: str | None = None) -> Tuple[bool, int]:
        day = today or _today_str()
        key = user_key or "default"
        with self._lock:
            self._rollover(day)
            used = self._counts.get(key, 0)
            if used >= int(limit):
                return False, 0
            self._counts[key] = used + 1
            return True, max(0, int(limit) - (used + 1))


QUOTA = DailyQuotaTracker()


def get_proxy_config() -> dict:
    api_key = os.environ.get("TEXFAST_AI_API_KEY", "").strip()
    api_url = os.environ.get("TEXFAST_AI_API_URL", "https://api.openai.com/v1").strip().rstrip("/")
    model = os.environ.get("TEXFAST_AI_MODEL", "gpt-4o-mini").strip()
    try:
        daily_limit = max(1, int(os.environ.get("TEXFAST_AI_DAILY_LIMIT", "30")))
    except ValueError:
        daily_limit = 30
    return {
        "enabled": bool(api_key),
        "api_key": api_key,
        "api_url": api_url,
        "model": model,
        "daily_limit": daily_limit,
    }


def get_public_status(user_key: str = "local") -> dict:
    """Return safe, non-secret status for the UI (never exposes the API key)."""
    cfg = get_proxy_config()
    return {
        "enabled": cfg["enabled"],
        "model": cfg["model"] if cfg["enabled"] else "",
        "daily_limit": cfg["daily_limit"],
        "remaining": QUOTA.remaining(user_key, cfg["daily_limit"]) if cfg["enabled"] else 0,
    }
