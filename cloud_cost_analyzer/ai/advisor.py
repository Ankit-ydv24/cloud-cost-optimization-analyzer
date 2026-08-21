"""Provider selection, caching and graceful degradation.

The contract this module offers callers: :func:`generate_report` always returns
an :class:`AIReport`. If the chosen provider has no key, no SDK, or the request
fails, the built-in analyst produces the report instead and the result is
flagged ``degraded`` with the reason - so the UI can be honest about what the
reader is looking at rather than showing an error string in place of a report.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any

from cloud_cost_analyzer.ai.context import build_context, context_fingerprint
from cloud_cost_analyzer.ai.models import AIReport
from cloud_cost_analyzer.ai.providers import (
    AIProvider,
    AnthropicProvider,
    GeminiProvider,
    HeuristicProvider,
    ProviderUnavailable,
)
from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.core.settings import Settings, get_settings

log = logging.getLogger(__name__)

PROVIDER_KEYS = ("gemini", "anthropic", "heuristic")


@dataclass
class ProviderStatus:
    key: str
    name: str
    available: bool
    model: str
    detail: str


def _build(key: str, settings: Settings) -> AIProvider:
    return {
        "gemini": lambda: GeminiProvider(settings),
        "anthropic": lambda: AnthropicProvider(settings),
        "heuristic": lambda: HeuristicProvider(),
    }[key]()


def provider_statuses(settings: Settings | None = None) -> list[ProviderStatus]:
    """What each provider would do if asked right now - drives the UI's provider picker."""
    settings = settings or get_settings()
    statuses = []
    for key in PROVIDER_KEYS:
        provider = _build(key, settings)
        available = provider.is_available()
        if key == "heuristic":
            detail = "Always available - deterministic, offline, no API key"
        elif available:
            detail = "API key detected"
        else:
            detail = f"Set {key.upper()}_API_KEY to enable"
        statuses.append(
            ProviderStatus(
                key=key,
                name=provider.name,
                available=available,
                model=provider.model_label(),
                detail=detail,
            )
        )
    return statuses


def resolve_provider(preference: str | None = None, settings: Settings | None = None) -> AIProvider:
    """Pick a provider: explicit preference, else the first configured LLM, else heuristic."""
    settings = settings or get_settings()
    preference = (preference or settings.ai_provider or "auto").lower()

    if preference in PROVIDER_KEYS:
        provider = _build(preference, settings)
        if provider.is_available():
            return provider
        log.info("Requested provider %r is unavailable; falling back", preference)

    for key in ("gemini", "anthropic"):
        provider = _build(key, settings)
        if provider.is_available():
            return provider
    return HeuristicProvider()


def active_provider_label(preference: str | None = None, settings: Settings | None = None) -> str:
    provider = resolve_provider(preference, settings)
    return f"{provider.name} ({provider.model_label()})"


def generate_report(
    analysis: Analysis,
    preference: str | None = None,
    settings: Settings | None = None,
    cache: dict[str, AIReport] | None = None,
) -> AIReport:
    """Produce a FinOps report. Never raises; degrades to the built-in analyst."""
    settings = settings or get_settings()
    context = build_context(analysis)
    provider = resolve_provider(preference, settings)

    cache_key = f"{provider.name}:{provider.model_label()}:{context_fingerprint(context)}"
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    try:
        report = provider.generate(context)
        if not report.executive_summary.strip():
            raise ProviderUnavailable("Provider returned a report with no executive summary")
    except Exception as exc:  # noqa: BLE001 - the whole point is that this never propagates
        log.warning("AI provider %s failed: %s", provider.name, exc)
        fallback = HeuristicProvider().generate(context)
        report = replace(
            fallback,
            degraded=True,
            degraded_reason=(
                f"{provider.name} was unavailable ({exc}). This report was produced by the "
                "built-in analyst from the same data."
            ),
        )

    if cache is not None:
        cache[cache_key] = report
    return report


def report_payload(analysis: Analysis, report: AIReport) -> dict[str, Any]:
    """The AI report plus the analysis it was grounded in - for JSON export."""
    return {"analysis": analysis.to_dict(), "ai_report": report.to_dict()}
