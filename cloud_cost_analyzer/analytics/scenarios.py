"""What-if scenario modelling.

A scenario is a set of overrides on the baseline usage profile, re-priced
through the same engine. Because it uses the real pipeline rather than applying
percentage guesses, a scenario result is directly comparable with the baseline -
including its own optimizer findings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cloud_cost_analyzer.core.engine import Analysis, AnalysisEngine
from cloud_cost_analyzer.core.settings import Settings
from cloud_cost_analyzer.core.usage import UsageProfile


@dataclass
class ScenarioResult:
    name: str
    description: str
    overrides: dict[str, dict[str, Any]]
    analysis: Analysis
    baseline_monthly_cost: float

    @property
    def monthly_cost(self) -> float:
        return self.analysis.total_monthly_cost

    @property
    def annual_cost(self) -> float:
        return self.analysis.total_annual_cost

    @property
    def delta(self) -> float:
        """Negative means the scenario is cheaper than the baseline."""
        return round(self.monthly_cost - self.baseline_monthly_cost, 2)

    @property
    def savings(self) -> float:
        return round(-self.delta, 2)

    @property
    def savings_pct(self) -> float:
        base = self.baseline_monthly_cost
        return round(self.savings / base * 100, 1) if base > 0 else 0.0

    def cost_by_service(self) -> dict[str, float]:
        return {s.service: s.monthly_cost for s in self.analysis.report.services}

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "overrides": self.overrides,
            "monthly_cost": self.monthly_cost,
            "annual_cost": self.annual_cost,
            "delta": self.delta,
            "savings": self.savings,
            "savings_pct": self.savings_pct,
            "cost_by_service": self.cost_by_service(),
            "efficiency_score": self.analysis.efficiency_score,
        }


def run_scenario(
    baseline: Analysis,
    overrides: dict[str, dict[str, Any]],
    name: str = "Scenario",
    description: str = "",
    settings: Settings | None = None,
) -> ScenarioResult:
    """Re-price the baseline profile with ``overrides`` applied."""
    profile = baseline.profile.with_overrides(overrides)
    profile.name = name
    engine = AnalysisEngine(settings)
    analysis = engine.analyze(profile)
    return ScenarioResult(
        name=name,
        description=description,
        overrides=overrides,
        analysis=analysis,
        baseline_monthly_cost=baseline.total_monthly_cost,
    )


@dataclass
class ScenarioComparison:
    baseline: Analysis
    results: list[ScenarioResult] = field(default_factory=list)

    def best(self) -> ScenarioResult | None:
        candidates = [r for r in self.results if r.savings > 0]
        return max(candidates, key=lambda r: r.savings) if candidates else None

    def as_rows(self) -> list[dict[str, Any]]:
        """One row per service, one column per scenario."""
        services = [s.service for s in self.baseline.report.ranked()]
        rows = []
        for service in services:
            row: dict[str, Any] = {
                "Service": service,
                "Baseline": self.baseline.report.cost_of(service),
            }
            for result in self.results:
                row[result.name] = result.cost_by_service().get(service, 0.0)
            rows.append(row)
        total_row: dict[str, Any] = {
            "Service": "TOTAL",
            "Baseline": self.baseline.total_monthly_cost,
        }
        for result in self.results:
            total_row[result.name] = result.monthly_cost
        rows.append(total_row)
        return rows

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_monthly_cost": self.baseline.total_monthly_cost,
            "scenarios": [r.to_dict() for r in self.results],
            "best": self.best().name if self.best() else None,
        }


# --- Prebuilt scenarios ----------------------------------------------------
# Each is a named override set, so the UI can offer one-click comparisons that
# still go through the real pricing engine.

PRESET_SCENARIOS: dict[str, dict[str, Any]] = {
    "committed_use": {
        "label": "Buy commitments",
        "description": "1-year Savings Plan on EC2 and Reserved Instances on RDS.",
        "overrides": {
            "EC2": {"pricing_model": "SAVINGS_PLAN_1YR"},
            "RDS": {"pricing_model": "RESERVED_1YR_NO_UPFRONT"},
        },
    },
    "modernize": {
        "label": "Move to Graviton",
        "description": "arm64 across EC2, RDS and Lambda.",
        "overrides": {
            "EC2": {"instance_type": "m6g.large"},
            "RDS": {"instance_type": "db.m6g.large"},
            "LAMBDA": {"architecture": "arm64"},
        },
    },
    "storage_discipline": {
        "label": "Storage discipline",
        "description": "gp3 volumes and Intelligent-Tiering on S3.",
        "overrides": {
            "EBS": {"volume_type": "gp3"},
            "S3": {"storage_class": "INTELLIGENT_TIERING"},
        },
    },
    "nonprod_diet": {
        "label": "Non-production diet",
        "description": "Business-hours-only compute, Single-AZ databases, Spot instances.",
        "overrides": {
            "EC2": {"hours_per_month": 264, "pricing_model": "SPOT", "environment": "development"},
            "RDS": {"hours_per_month": 264, "multi_az": False, "environment": "development"},
        },
    },
}


def run_presets(
    baseline: Analysis,
    keys: list[str] | None = None,
    settings: Settings | None = None,
) -> ScenarioComparison:
    """Run the built-in scenario library against a baseline analysis."""
    selected = keys if keys is not None else list(PRESET_SCENARIOS)
    results = []
    for key in selected:
        preset = PRESET_SCENARIOS.get(key)
        if not preset:
            continue
        results.append(
            run_scenario(
                baseline,
                overrides=preset["overrides"],
                name=preset["label"],
                description=preset["description"],
                settings=settings,
            )
        )
    return ScenarioComparison(baseline=baseline, results=results)


def blank_profile_like(profile: UsageProfile, name: str) -> UsageProfile:
    """A copy of ``profile`` under a new name - the starting point for a custom scenario."""
    return UsageProfile(name=name, region=profile.region, usages=dict(profile.usages))
