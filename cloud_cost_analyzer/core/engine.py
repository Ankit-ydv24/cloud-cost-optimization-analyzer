"""The analysis pipeline: usage profile in, full analysis out.

This is the single entry point every surface uses - the Streamlit UI, the CLI,
the PDF exporter and the tests. Having one path means the number on the
dashboard and the number in the PDF cannot drift apart.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from cloud_cost_analyzer.calculators import CALCULATORS
from cloud_cost_analyzer.core.cost_model import CostReport, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.settings import Settings, get_settings
from cloud_cost_analyzer.core.usage import SERVICE_ORDER, UsageProfile
from cloud_cost_analyzer.optimizer.engine import OptimizationPlan, OptimizerEngine

log = logging.getLogger(__name__)


@dataclass
class Analysis:
    """Everything downstream consumers need, computed once."""

    profile: UsageProfile
    report: CostReport
    plan: OptimizationPlan
    pricing_stats: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    generated_at: str = ""

    @property
    def total_monthly_cost(self) -> float:
        return self.report.total_monthly_cost

    @property
    def total_annual_cost(self) -> float:
        return self.report.total_annual_cost

    @property
    def realizable_monthly_savings(self) -> float:
        return self.plan.realizable_monthly_savings

    @property
    def realizable_annual_savings(self) -> float:
        return round(self.plan.realizable_monthly_savings * 12, 2)

    @property
    def optimized_monthly_cost(self) -> float:
        return round(max(0.0, self.total_monthly_cost - self.realizable_monthly_savings), 2)

    @property
    def savings_pct(self) -> float:
        total = self.total_monthly_cost
        return round(self.realizable_monthly_savings / total * 100, 1) if total > 0 else 0.0

    @property
    def efficiency_score(self) -> int:
        """0-100. How close the current spend is to its own optimised floor.

        A wholly optimised estimate scores 100; one where every dollar is
        addressable scores 0. Reported alongside the savings figure so a reader
        can tell "large bill, well run" from "small bill, badly run".
        """
        total = self.total_monthly_cost
        if total <= 0:
            return 100
        return int(round(max(0.0, 1 - self.realizable_monthly_savings / total) * 100))

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "profile": self.profile.to_dict(),
            "report": self.report.to_dict(),
            "optimization": self.plan.to_dict(),
            "summary": {
                "total_monthly_cost": self.total_monthly_cost,
                "total_annual_cost": self.total_annual_cost,
                "realizable_monthly_savings": self.realizable_monthly_savings,
                "realizable_annual_savings": self.realizable_annual_savings,
                "optimized_monthly_cost": self.optimized_monthly_cost,
                "savings_pct": self.savings_pct,
                "efficiency_score": self.efficiency_score,
            },
            "pricing": self.pricing_stats,
            "errors": self.errors,
        }


class AnalysisEngine:
    """Runs calculators and the optimizer over a usage profile."""

    def __init__(self, settings: Settings | None = None, client: PricingClient | None = None):
        self.settings = settings or get_settings()
        self.client = client or PricingClient(self.settings)
        self.optimizer = OptimizerEngine()

    def price(self, profile: UsageProfile) -> tuple[CostReport, list[str]]:
        """Cost every service in the profile, isolating per-service failures."""
        costs: list[ServiceCost] = []
        errors: list[str] = []
        for name in SERVICE_ORDER:
            usage = profile.usages.get(name)
            calculator = CALCULATORS.get(name)
            if usage is None or calculator is None:
                continue
            try:
                costs.append(calculator(usage, self.client))
            except Exception as exc:  # noqa: BLE001 - one bad service must not sink the report
                message = f"{name}: {exc}"
                errors.append(message)
                log.exception("Calculator failed for %s", name)

        report = CostReport(
            region=profile.region,
            currency=self.settings.currency,
            services=tuple(costs),
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        return report, errors

    def analyze(self, profile: UsageProfile) -> Analysis:
        """Validate, price, and optimize. Raises only on invalid input."""
        profile.validate()
        report, errors = self.price(profile)
        plan = self.optimizer.build_plan(profile, report)
        return Analysis(
            profile=profile,
            report=report,
            plan=plan,
            pricing_stats=self.client.stats(),
            errors=errors,
            generated_at=report.generated_at,
        )


def analyze(profile: UsageProfile, settings: Settings | None = None) -> Analysis:
    """Convenience wrapper for one-shot analysis."""
    return AnalysisEngine(settings).analyze(profile)
