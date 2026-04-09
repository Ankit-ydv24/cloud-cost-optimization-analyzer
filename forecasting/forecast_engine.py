from dataclasses import dataclass
from typing import Optional


@dataclass
class ForecastResult:
    months: list[int]
    baseline_costs: list[float]
    optimized_costs: list[float]
    baseline_annual: float
    optimized_annual: float
    total_annual_savings: float
    break_even_month: Optional[int]


def forecast_costs(
    monthly_cost: float,
    monthly_savings: float,
    growth_rate_pct: float = 5.0,
    periods: int = 12
) -> ForecastResult:
    rate = growth_rate_pct / 100
    months = list(range(1, periods + 1))
    baseline = [round(monthly_cost * ((1 + rate) ** m), 2) for m in months]
    optimized_start = max(0, monthly_cost - monthly_savings)
    optimized = [round(optimized_start * ((1 + rate) ** m), 2) for m in months]
    baseline_annual = round(sum(baseline), 2)
    optimized_annual = round(sum(optimized), 2)
    break_even = next((m for m, b, o in zip(months, baseline, optimized) if o < b), None)
    return ForecastResult(
        months=months,
        baseline_costs=baseline,
        optimized_costs=optimized,
        baseline_annual=baseline_annual,
        optimized_annual=optimized_annual,
        total_annual_savings=round(baseline_annual - optimized_annual, 2),
        break_even_month=break_even
    )
