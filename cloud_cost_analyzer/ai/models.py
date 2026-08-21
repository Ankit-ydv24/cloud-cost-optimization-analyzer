"""The structured report an AI provider must return.

Providers produce an :class:`AIReport`, never a wall of text. That gives the UI
and the PDF exporter real fields to lay out, and it means a provider that
returns malformed output fails loudly at parse time instead of rendering
literal asterisks on screen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class ReportSection:
    heading: str
    body: str = ""
    bullets: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"heading": self.heading, "body": self.body, "bullets": list(self.bullets)}

    def to_markdown(self) -> str:
        parts = [f"### {self.heading}"]
        if self.body:
            parts.append(self.body)
        if self.bullets:
            parts.extend(f"- {b}" for b in self.bullets)
        return "\n\n".join(parts)


@dataclass(frozen=True)
class ActionItem:
    """One prioritised action, with the dollars and the owner-facing timeframe."""

    title: str
    detail: str = ""
    monthly_savings: float = 0.0
    timeframe: str = "This month"
    owner: str = "Platform team"
    effort: str = "Medium"

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "detail": self.detail,
            "monthly_savings": round(self.monthly_savings, 2),
            "annual_savings": round(self.monthly_savings * 12, 2),
            "timeframe": self.timeframe,
            "owner": self.owner,
            "effort": self.effort,
        }


@dataclass(frozen=True)
class AIReport:
    """A complete FinOps narrative over an analysis."""

    title: str
    executive_summary: str
    provider: str
    model: str
    sections: tuple[ReportSection, ...] = ()
    actions: tuple[ActionItem, ...] = ()
    risks: tuple[str, ...] = ()
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    degraded: bool = False
    degraded_reason: str = ""
    raw: str = ""

    @property
    def action_savings(self) -> float:
        return round(sum(a.monthly_savings for a in self.actions), 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "executive_summary": self.executive_summary,
            "provider": self.provider,
            "model": self.model,
            "generated_at": self.generated_at,
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
            "sections": [s.to_dict() for s in self.sections],
            "actions": [a.to_dict() for a in self.actions],
            "risks": list(self.risks),
        }

    def to_markdown(self) -> str:
        parts = [f"# {self.title}", "", f"*Generated {self.generated_at} by {self.provider}*", ""]
        if self.degraded:
            parts.append(f"> **Note:** {self.degraded_reason}\n")
        parts.append("## Executive summary\n")
        parts.append(self.executive_summary)
        for section in self.sections:
            parts.append("")
            parts.append(section.to_markdown())
        if self.actions:
            parts.append("\n## Action plan\n")
            parts.append("| Action | Timeframe | Effort | Monthly saving |")
            parts.append("| --- | --- | --- | ---: |")
            for action in self.actions:
                parts.append(
                    f"| {action.title} | {action.timeframe} | {action.effort} | "
                    f"${action.monthly_savings:,.2f} |"
                )
        if self.risks:
            parts.append("\n## Risks and caveats\n")
            parts.extend(f"- {r}" for r in self.risks)
        return "\n".join(parts)
