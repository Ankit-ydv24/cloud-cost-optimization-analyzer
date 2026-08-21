"""Downstream analytics: forecasting, budgets, scenarios and region comparison.

Every module here consumes an :class:`~cloud_cost_analyzer.core.engine.Analysis`
rather than raw numbers, so each one sees the same costs and the same
recommendation set as the dashboard.
"""

from cloud_cost_analyzer.analytics.budget import (
    BudgetAnalysis,
    BudgetState,
    analyze_budget,
    suggest_budget,
)
from cloud_cost_analyzer.analytics.forecast import Forecast, build_forecast, payback_month
from cloud_cost_analyzer.analytics.regions import RegionComparison, compare_regions
from cloud_cost_analyzer.analytics.scenarios import (
    PRESET_SCENARIOS,
    ScenarioComparison,
    ScenarioResult,
    run_presets,
    run_scenario,
)

__all__ = [
    "analyze_budget",
    "suggest_budget",
    "BudgetAnalysis",
    "BudgetState",
    "build_forecast",
    "payback_month",
    "Forecast",
    "compare_regions",
    "RegionComparison",
    "run_scenario",
    "run_presets",
    "ScenarioResult",
    "ScenarioComparison",
    "PRESET_SCENARIOS",
]
