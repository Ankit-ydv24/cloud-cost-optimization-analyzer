"""Application settings, resolved from environment with safe defaults.

Settings are read once and cached. Every value can be overridden with an
environment variable so the same image runs in local, CI and container
deployments without code changes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = PACKAGE_ROOT.parent
DATA_DIR = PACKAGE_ROOT / "data"

_TRUTHY = {"1", "true", "yes", "on"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in _TRUTHY


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    return raw.strip() if raw and raw.strip() else default


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration."""

    # --- Pricing ------------------------------------------------------------
    default_region: str = field(default_factory=lambda: _env_str("CCA_REGION", "us-east-1"))
    live_pricing: bool = field(default_factory=lambda: _env_bool("CCA_LIVE_PRICING", False))
    pricing_api_region: str = field(
        default_factory=lambda: _env_str("CCA_PRICING_API_REGION", "us-east-1")
    )
    catalog_path: Path = field(default_factory=lambda: DATA_DIR / "pricing_catalog.json")
    cache_path: Path = field(
        default_factory=lambda: Path(_env_str("CCA_CACHE_PATH", str(PROJECT_ROOT / ".cache" / "price_cache.json")))
    )
    cache_ttl_seconds: int = field(default_factory=lambda: _env_int("CCA_CACHE_TTL", 24 * 3600))

    # --- Financial modelling ------------------------------------------------
    hours_per_month: int = 730
    currency: str = field(default_factory=lambda: _env_str("CCA_CURRENCY", "USD"))

    # --- AI -----------------------------------------------------------------
    ai_provider: str = field(default_factory=lambda: _env_str("CCA_AI_PROVIDER", "auto"))
    gemini_model: str = field(default_factory=lambda: _env_str("GEMINI_MODEL", ""))
    anthropic_model: str = field(
        default_factory=lambda: _env_str("ANTHROPIC_MODEL", "claude-sonnet-5")
    )
    ai_timeout_seconds: int = field(default_factory=lambda: _env_int("CCA_AI_TIMEOUT", 60))
    ai_max_output_tokens: int = field(default_factory=lambda: _env_int("CCA_AI_MAX_TOKENS", 4000))

    # --- Observability ------------------------------------------------------
    log_level: str = field(default_factory=lambda: _env_str("CCA_LOG_LEVEL", "INFO"))

    @property
    def offline(self) -> bool:
        return not self.live_pricing


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()


def reload_settings() -> Settings:
    """Drop the cached settings so a new environment takes effect (tests, UI toggles)."""
    get_settings.cache_clear()
    return get_settings()
