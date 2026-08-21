"""AI report generation.

`generate_report` is the only function most callers need; it always returns an
`AIReport`, falling back to the deterministic built-in analyst when no LLM is
configured or reachable.
"""

from cloud_cost_analyzer.ai.advisor import (
    active_provider_label,
    generate_report,
    provider_statuses,
    resolve_provider,
)
from cloud_cost_analyzer.ai.models import ActionItem, AIReport, ReportSection

__all__ = [
    "generate_report",
    "provider_statuses",
    "resolve_provider",
    "active_provider_label",
    "AIReport",
    "ReportSection",
    "ActionItem",
]
