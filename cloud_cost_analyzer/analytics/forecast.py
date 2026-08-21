"""Cost forecasting with phased savings realisation.

The old model applied 100% of savings in month 1, which no team has ever
achieved. This one ramps savings in over an adoption period and separates the
three curves a finance reader actually wants: do nothing, do the easy things,
do everything.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from cloud_cost_analyzer.core.engine import Analysis


def _month_labels(periods: int, start: date | None = None) -> list[str]:
    start = start or date.today()
    labels = []
    year, month = start.year, start.month
    for _ in range(periods):
        labels.append(date(year, month, 1).strftime("%b %Y"))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return labels


def _realisation_curve(periods: int, ramp_months: int) -> list[float]:
    """Fraction of total savings realised by the end of each month.

    A linear ramp over ``ramp_months`` then flat at 1.0. Simple, and honest
    about the fact that nothing lands instantly.
    """
    ramp = max(1, ramp_months)
    return [min(1.0, (m + 1) / ramp) for m in range(periods)]


@dataclass
class ForecastScenario:
    """One projected cost curve."""

    key: str
    label: str
    monthly_costs: list[float]
    description: str = ""

    @property
    def total(self) -> float:
        return round(sum(self.monthly_costs), 2)

    @property
    def final_month(self) -> float:
        return round(self.monthly_costs[-1], 2) if self.monthly_costs else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
            "monthly_costs": [round(c, 2) for c in self.monthly_costs],
            "total": self.total,
            "final_month": self.final_month,
        }


@dataclass
class Forecast:
    months: list[str]
    scenarios: list[ForecastScenario]
    growth_rate_pct: float
    ramp_months: int
    cumulative_savings: list[float] = field(default_factory=list)

    def scenario(self, key: str) -> ForecastScenario | None:
        return next((s for s in self.scenarios if s.key == key), None)

    @property
    def baseline(self) -> ForecastScenario:
        return self.scenarios[0]

    @property
    def optimized(self) -> ForecastScenario:
        return self.scenarios[-1]

    @property
    def total_savings(self) -> float:
        return round(self.baseline.total - self.optimized.total, 2)

    @property
    def savings_pct(self) -> float:
        base = self.baseline.total
        return round(self.total_savings / base * 100, 1) if base > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "months": self.months,
            "growth_rate_pct": self.growth_rate_pct,
            "ramp_months": self.ramp_months,
            "scenarios": [s.to_dict() for s in self.scenarios],
            "cumulative_savings": [round(c, 2) for c in self.cumulative_savings],
            "total_savings": self.total_savings,
            "savings_pct": self.savings_pct,
        }

    def as_rows(self) -> list[dict[str, Any]]:
        """Tabular twin of the chart, for the table view and CSV export."""
        rows = []
        for i, month in enumerate(self.months):
            row: dict[str, Any] = {"Month": month}
            for scenario in self.scenarios:
                row[scenario.label] = round(scenario.monthly_costs[i], 2)
            row["Cumulative savings"] = round(self.cumulative_savings[i], 2)
            rows.append(row)
        return rows


def build_forecast(
    analysis: Analysis,
    periods: int = 12,
    growth_rate_pct: float = 5.0,
    ramp_months: int = 3,
    start: date | None = None,
) -> Forecast:
    """Project baseline / quick-win / fully-optimised cost over ``periods`` months."""
    periods = max(1, int(periods))
    monthly = analysis.total_monthly_cost
    growth = growth_rate_pct / 100
    curve = _realisation_curve(periods, ramp_months)

    quick_win_savings = min(
        analysis.plan.quick_win_monthly_savings, analysis.realizable_monthly_savings
    )
    full_savings = analysis.realizable_monthly_savings

    baseline_costs, quick_costs, optimized_costs = [], [], []
    for m in range(periods):
        organic = monthly * ((1 + growth) ** m)
        baseline_costs.append(organic)
        # Savings scale with the estate as it grows, then ramp in over time.
        scale = ((1 + growth) ** m) * curve[m]
        quick_costs.append(max(0.0, organic - quick_win_savings * scale))
        optimized_costs.append(max(0.0, organic - full_savings * scale))

    cumulative = []
    running = 0.0
    for b, o in zip(baseline_costs, optimized_costs):
        running += b - o
        cumulative.append(running)

    scenarios = [
        ForecastScenario(
            key="baseline",
            label="Do nothing",
            monthly_costs=baseline_costs,
            description=f"Current spend growing at {growth_rate_pct:g}%/month",
        ),
        ForecastScenario(
            key="quick_wins",
            label="Quick wins only",
            monthly_costs=quick_costs,
            description=f"{len(analysis.plan.quick_wins())} low-effort, low-risk changes "
            f"(${quick_win_savings:,.2f}/mo)",
        ),
        ForecastScenario(
            key="optimized",
            label="Full plan",
            monthly_costs=optimized_costs,
            description=f"All {len(analysis.plan.recommendations)} recommendations "
            f"(${full_savings:,.2f}/mo), realised over {ramp_months} months",
        ),
    ]

    return Forecast(
        months=_month_labels(periods, start),
        scenarios=scenarios,
        growth_rate_pct=growth_rate_pct,
        ramp_months=ramp_months,
        cumulative_savings=cumulative,
    )


def payback_month(forecast: Forecast, implementation_cost: float) -> int | None:
    """First month where cumulative savings exceed a one-off implementation cost."""
    for i, cumulative in enumerate(forecast.cumulative_savings, start=1):
        if cumulative >= implementation_cost:
            return i
    return None


def compound_annual_cost(monthly_cost: float, growth_rate_pct: float, periods: int = 12) -> float:
    rate = growth_rate_pct / 100
    return round(sum(monthly_cost * ((1 + rate) ** m) for m in range(periods)), 2)


def summarize_scenarios(scenarios: Sequence[ForecastScenario]) -> dict[str, float]:
    return {s.label: s.total for s in scenarios}
