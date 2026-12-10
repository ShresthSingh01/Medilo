"""
Centralized, thread-safe sliding-window rate limiter for external API keys
(Gemini, OpenRouter, Murf, PageIndex) and endpoint abuse protection.
"""
from collections import deque
import threading
import time
from typing import Dict, Tuple

from config import Config

_LOCK = threading.Lock()

# Provider limits (safe defaults below free/starter tier ceilings)
PROVIDER_LIMITS: Dict[str, Dict[str, int]] = {
    "gemini": {"rpm": Config.GEMINI_RPM, "rpd": Config.GEMINI_RPD},
    "openrouter": {"rpm": Config.OPENROUTER_RPM, "rpd": Config.OPENROUTER_RPD},
    "murf": {"rpm": Config.MURF_RPM, "rpd": Config.MURF_RPD},
    "pageindex": {"rpm": Config.PAGEINDEX_RPM, "rpd": Config.PAGEINDEX_RPD},
}

_WINDOW_MINUTE = 60.0
_WINDOW_DAY = 86400.0

_MINUTE_TIMESTAMPS: Dict[str, deque] = {k: deque() for k in PROVIDER_LIMITS}
_DAY_TIMESTAMPS: Dict[str, deque] = {k: deque() for k in PROVIDER_LIMITS}


def _prune(provider: str, now: float) -> None:
    min_q = _MINUTE_TIMESTAMPS[provider]
    while min_q and now - min_q[0] >= _WINDOW_MINUTE:
        min_q.popleft()

    day_q = _DAY_TIMESTAMPS[provider]
    while day_q and now - day_q[0] >= _WINDOW_DAY:
        day_q.popleft()


def acquire_api_slot(provider: str) -> Tuple[bool, int]:
    """
    Attempt to acquire a rate-limited slot for an external API provider.
    Returns (allowed, retry_after_seconds).
    """
    if provider not in PROVIDER_LIMITS:
        return True, 0

    limits = PROVIDER_LIMITS[provider]
    now = time.time()

    with _LOCK:
        _prune(provider, now)
        min_q = _MINUTE_TIMESTAMPS[provider]
        day_q = _DAY_TIMESTAMPS[provider]

        if len(min_q) >= limits["rpm"]:
            retry_after = max(1, int(_WINDOW_MINUTE - (now - min_q[0])))
            return False, retry_after

        if len(day_q) >= limits["rpd"]:
            retry_after = max(1, int(_WINDOW_DAY - (now - day_q[0])))
            return False, retry_after

        min_q.append(now)
        day_q.append(now)
        return True, 0


def get_rate_limit_status() -> dict:
    """Return current RPM/RPD usage and remaining budget per provider."""
    now = time.time()
    status = {}
    with _LOCK:
        for provider, limits in PROVIDER_LIMITS.items():
            _prune(provider, now)
            used_rpm = len(_MINUTE_TIMESTAMPS[provider])
            used_rpd = len(_DAY_TIMESTAMPS[provider])
            status[provider] = {
                "used_rpm": used_rpm,
                "limit_rpm": limits["rpm"],
                "remaining_rpm": max(0, limits["rpm"] - used_rpm),
                "used_rpd": used_rpd,
                "limit_rpd": limits["rpd"],
                "remaining_rpd": max(0, limits["rpd"] - used_rpd),
            }
    return status


def reset_rate_limits() -> None:
    """Clear all provider rate-limit counters."""
    with _LOCK:
        for provider in PROVIDER_LIMITS:
            _MINUTE_TIMESTAMPS[provider].clear()
            _DAY_TIMESTAMPS[provider].clear()
