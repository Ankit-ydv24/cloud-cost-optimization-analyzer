"""Multi-region cost comparison.

Re-prices the whole profile in each region rather than scaling one blended
multiplier, so a storage-heavy estate and a compute-heavy estate get different
answers - which is the point, since region premiums differ by dimension.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cloud_cost_analyzer.core.engine import Analysis, AnalysisEngine
from cloud_cost_analyzer.core.pricing import load_catalog
from cloud_cost_analyzer.core.settings import Settings


@dataclass
class RegionResult:
    code: str
    label: str
    monthly_cost: float
    annual_cost: float
    delta_vs_current: float
    delta_pct: float
    is_current: bool
    carbon_intensity: float
    cost_by_service: dict[str, float]

    @property
    def is_cheaper(self) -> bool:
        return self.delta_vs_current > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "monthly_cost": self.monthly_cost,
            "annual_cost": self.annual_cost,
            "delta_vs_current": self.delta_vs_current,
            "delta_pct": self.delta_pct,
            "is_current": self.is_current,
            "carbon_intensity": self.carbon_intensity,
            "cost_by_service": self.cost_by_service,
        }


@dataclass
class RegionComparison:
    current_region: str
    results: list[RegionResult]

    @property
    def current(self) -> RegionResult | None:
        return next((r for r in self.results if r.is_current), None)

    @property
    def cheapest(self) -> RegionResult | None:
        return min(self.results, key=lambda r: r.monthly_cost) if self.results else None

    @property
    def greenest(self) -> RegionResult | None:
        return min(self.results, key=lambda r: r.carbon_intensity) if self.results else None

    @property
    def max_savings(self) -> float:
        cheapest = self.cheapest
        return cheapest.delta_vs_current if cheapest else 0.0

    def as_rows(self) -> list[dict[str, Any]]:
        return [
            {
                "Region": r.label,
                "Code": r.code,
                "Monthly": r.monthly_cost,
                "Annual": r.annual_cost,
                "vs current": r.delta_vs_current,
                "Delta %": r.delta_pct,
                "gCO2e/kWh": r.carbon_intensity,
            }
            for r in self.results
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_region": self.current_region,
            "cheapest": self.cheapest.code if self.cheapest else None,
            "greenest": self.greenest.code if self.greenest else None,
            "max_savings": self.max_savings,
            "results": [r.to_dict() for r in self.results],
        }


def compare_regions(
    analysis: Analysis,
    regions: list[str] | None = None,
    settings: Settings | None = None,
) -> RegionComparison:
    """Re-price the profile in every candidate region."""
    catalog = load_catalog()
    candidates = regions if regions is not None else list(catalog.regions())
    current_region = analysis.profile.region
    if current_region not in candidates:
        candidates = [current_region, *candidates]

    engine = AnalysisEngine(settings)
    current_cost = analysis.total_monthly_cost
    results: list[RegionResult] = []

    for code in candidates:
        info = catalog.region(code)
        if code == current_region:
            report = analysis.report
        else:
            profile = analysis.profile.with_overrides({})
            profile.apply_region(code)
            report, _ = engine.price(profile)

        monthly = report.total_monthly_cost
        delta = round(current_cost - monthly, 2)
        results.append(
            RegionResult(
                code=code,
                label=info.label,
                monthly_cost=monthly,
                annual_cost=round(monthly * 12, 2),
                delta_vs_current=delta,
                delta_pct=round(delta / current_cost * 100, 1) if current_cost > 0 else 0.0,
                is_current=(code == current_region),
                carbon_intensity=info.carbon_intensity,
                cost_by_service={s.service: s.monthly_cost for s in report.services},
            )
        )

    results.sort(key=lambda r: r.monthly_cost)
    return RegionComparison(current_region=current_region, results=results)
