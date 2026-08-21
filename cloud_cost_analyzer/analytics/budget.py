"""Budget tracking and a closure plan for going over.

The old version's "cuts needed" list told you to delete your largest service
outright. This one closes the gap using the optimizer's actual recommendations,
cheapest-and-easiest first, and says plainly when the gap cannot be closed by
optimisation alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.optimizer.models import Recommendation


class BudgetState(str, Enum):
    HEALTHY = "Healthy"
    WATCH = "Watch"
    AT_RISK = "At risk"
    OVER = "Over budget"

    @property
    def status_token(self) -> str:
        """Maps to the reserved status palette: good / warning / serious / critical."""
        return {
            "Healthy": "good",
            "Watch": "warning",
            "At risk": "serious",
            "Over budget": "critical",
        }[self.value]


@dataclass
class ServiceBudgetLine:
    service: str
    display_name: str
    actual: float
    share_pct: float
    proportional_budget: float
    variance: float

    @property
    def over(self) -> bool:
        return self.variance > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "service": self.service,
            "display_name": self.display_name,
            "actual": round(self.actual, 2),
            "share_pct": self.share_pct,
            "proportional_budget": round(self.proportional_budget, 2),
            "variance": round(self.variance, 2),
            "over": self.over,
        }


@dataclass
class BudgetAnalysis:
    monthly_budget: float
    actual: float
    state: BudgetState
    utilization_pct: float
    variance: float
    headroom: float
    lines: list[ServiceBudgetLine] = field(default_factory=list)
    closure_plan: list[Recommendation] = field(default_factory=list)
    closure_savings: float = 0.0
    residual_gap: float = 0.0
    annual_variance: float = 0.0

    @property
    def is_over(self) -> bool:
        return self.state is BudgetState.OVER

    @property
    def can_close_with_optimization(self) -> bool:
        return self.is_over and self.residual_gap <= 0.01

    @property
    def projected_after_plan(self) -> float:
        return round(max(0.0, self.actual - self.closure_savings), 2)

    def message(self) -> str:
        if not self.is_over:
            return (
                f"${self.headroom:,.2f}/month of headroom remains "
                f"({self.utilization_pct:.1f}% of budget used)."
            )
        if self.can_close_with_optimization:
            return (
                f"Over budget by ${self.variance:,.2f}/month, but {len(self.closure_plan)} "
                f"recommendation(s) close the gap entirely."
            )
        return (
            f"Over budget by ${self.variance:,.2f}/month. Optimisation recovers "
            f"${self.closure_savings:,.2f}; the remaining ${self.residual_gap:,.2f} needs a "
            "scope decision, not a tuning decision."
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "monthly_budget": round(self.monthly_budget, 2),
            "actual": round(self.actual, 2),
            "state": self.state.value,
            "status_token": self.state.status_token,
            "utilization_pct": self.utilization_pct,
            "variance": round(self.variance, 2),
            "annual_variance": round(self.annual_variance, 2),
            "headroom": round(self.headroom, 2),
            "is_over": self.is_over,
            "closure_savings": round(self.closure_savings, 2),
            "residual_gap": round(self.residual_gap, 2),
            "projected_after_plan": self.projected_after_plan,
            "can_close_with_optimization": self.can_close_with_optimization,
            "lines": [line.to_dict() for line in self.lines],
            "closure_plan": [r.to_dict() for r in self.closure_plan],
            "message": self.message(),
        }


def _classify(utilization_pct: float) -> BudgetState:
    if utilization_pct > 100:
        return BudgetState.OVER
    if utilization_pct >= 90:
        return BudgetState.AT_RISK
    if utilization_pct >= 75:
        return BudgetState.WATCH
    return BudgetState.HEALTHY


def analyze_budget(analysis: Analysis, monthly_budget: float) -> BudgetAnalysis:
    """Compare spend to budget and, if over, build a plan that closes the gap."""
    actual = analysis.total_monthly_cost
    budget = max(0.0, float(monthly_budget))
    utilization = round(actual / budget * 100, 1) if budget > 0 else 0.0
    state = _classify(utilization) if budget > 0 else BudgetState.OVER
    variance = round(max(0.0, actual - budget), 2)
    headroom = round(max(0.0, budget - actual), 2)

    lines: list[ServiceBudgetLine] = []
    for svc in analysis.report.ranked():
        share = svc.monthly_cost / actual if actual > 0 else 0.0
        proportional = budget * share
        lines.append(
            ServiceBudgetLine(
                service=svc.service,
                display_name=svc.display_name,
                actual=svc.monthly_cost,
                share_pct=round(share * 100, 1),
                proportional_budget=round(proportional, 2),
                variance=round(svc.monthly_cost - proportional, 2),
            )
        )

    closure_plan: list[Recommendation] = []
    closure_savings = 0.0
    if variance > 0:
        # Take the cheapest-to-implement wins first, only as many as the gap needs.
        candidates = sorted(
            (r for r in analysis.plan.selected() if r.monthly_savings > 0),
            key=lambda r: (r.effort.rank, r.risk.rank, -r.monthly_savings),
        )
        for rec in candidates:
            if closure_savings >= variance:
                break
            closure_plan.append(rec)
            # Recompute from scratch: adding this recommendation's dollars would
            # overstate the plan whenever it touches a service already in it.
            closure_savings = analysis.plan.compose(closure_plan)

    return BudgetAnalysis(
        monthly_budget=budget,
        actual=actual,
        state=state,
        utilization_pct=utilization,
        variance=variance,
        headroom=headroom,
        lines=lines,
        closure_plan=closure_plan,
        closure_savings=closure_savings,
        residual_gap=round(max(0.0, variance - closure_savings), 2),
        annual_variance=round(variance * 12, 2),
    )


def suggest_budget(analysis: Analysis, stretch: bool = False) -> float:
    """A defensible budget: the optimised run-rate, plus a small buffer.

    ``stretch=True`` returns the fully-optimised floor with no buffer - useful as
    a target rather than a plan.
    """
    optimized = analysis.optimized_monthly_cost
    if stretch:
        return round(optimized, 2)
    return round(optimized * 1.1, 2)
