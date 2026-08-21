"""Recommendation types and the savings roll-up.

Two rules make the totals trustworthy, both in
:meth:`OptimizationPlan.savings_by_service`:

1. **Alternatives count once.** Recommendations that are substitutes for one
   another share an ``exclusive_group``; only the best in each group survives.
   You can buy a commitment *or* run on Spot, not both.
2. **Compatible changes compound, they do not add.** Each surviving
   recommendation becomes a fraction of its service's cost, combined as
   ``1 - product(1 - fraction)``. Running an instance on Spot (-70%) *and*
   stopping it outside business hours (-64% of its hours) saves 89% of that
   instance's bill, not 134%. The form is bounded by 100% by construction, so a
   service can never be reported as saving more than it costs.

The engine this replaced summed every lever it could find - including mutually
exclusive ones - and routinely reported savings larger than the bill itself.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Category(str, Enum):
    PURCHASING = "Purchasing"
    RIGHTSIZING = "Rightsizing"
    STORAGE = "Storage tiering"
    WASTE = "Waste elimination"
    ARCHITECTURE = "Architecture"
    SCHEDULING = "Scheduling"
    NETWORKING = "Networking"
    RELIABILITY = "Reliability"


class Effort(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"

    @property
    def rank(self) -> int:
        return {"Low": 0, "Medium": 1, "High": 2}[self.value]


class Risk(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"

    @property
    def rank(self) -> int:
        return {"Low": 0, "Medium": 1, "High": 2}[self.value]


@dataclass(frozen=True)
class Recommendation:
    """One actionable change, sized in dollars and qualified by effort and risk."""

    id: str
    service: str
    category: Category
    title: str
    rationale: str
    monthly_savings: float
    effort: Effort = Effort.MEDIUM
    risk: Risk = Risk.LOW
    confidence: float = 0.8
    steps: tuple[str, ...] = ()
    exclusive_group: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    priority: int = 0

    @property
    def annual_savings(self) -> float:
        return round(self.monthly_savings * 12, 2)

    @property
    def is_quick_win(self) -> bool:
        return self.effort is Effort.LOW and self.risk is Risk.LOW

    @property
    def score(self) -> float:
        """Ranking score: dollars, discounted by effort, risk and confidence."""
        effort_penalty = (1.0, 0.75, 0.5)[self.effort.rank]
        risk_penalty = (1.0, 0.85, 0.6)[self.risk.rank]
        return self.monthly_savings * effort_penalty * risk_penalty * self.confidence

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "service": self.service,
            "category": self.category.value,
            "title": self.title,
            "rationale": self.rationale,
            "monthly_savings": round(self.monthly_savings, 2),
            "annual_savings": self.annual_savings,
            "effort": self.effort.value,
            "risk": self.risk.value,
            "confidence": round(self.confidence, 2),
            "quick_win": self.is_quick_win,
            "steps": list(self.steps),
            "exclusive_group": self.exclusive_group,
            "evidence": self.evidence,
        }


def compose_savings(
    recs: Iterable[Recommendation], service_costs: dict[str, float]
) -> dict[str, float]:
    """Combine savings per service multiplicatively.

    The single implementation of the compounding rule. Any caller that needs the
    real value of a *subset* of recommendations - an action plan, a budget
    closure plan - goes through here rather than summing dollars, which would
    overstate the result.
    """
    remaining: dict[str, float] = {}
    for rec in recs:
        cost = service_costs.get(rec.service)
        if cost is None or cost <= 0:
            continue
        fraction = min(1.0, max(0.0, rec.monthly_savings / cost))
        remaining[rec.service] = remaining.get(rec.service, 1.0) * (1 - fraction)
    return {
        service: round(service_costs[service] * (1 - factor), 2)
        for service, factor in remaining.items()
    }


def compose_total(recs: Iterable[Recommendation], service_costs: dict[str, float]) -> float:
    """Total realizable savings for a set of recommendations."""
    return round(sum(compose_savings(recs, service_costs).values()), 2)


def _select_non_overlapping(recs: Iterable[Recommendation]) -> list[Recommendation]:
    """Keep the highest-saving recommendation from each exclusive group."""
    best: dict[str, Recommendation] = {}
    standalone: list[Recommendation] = []
    for rec in recs:
        if rec.exclusive_group is None:
            standalone.append(rec)
            continue
        current = best.get(rec.exclusive_group)
        if current is None or rec.monthly_savings > current.monthly_savings:
            best[rec.exclusive_group] = rec
    return standalone + list(best.values())


@dataclass
class OptimizationPlan:
    """The full recommendation set plus a defensible savings total."""

    recommendations: tuple[Recommendation, ...]
    service_costs: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ranked = sorted(self.recommendations, key=lambda r: r.score, reverse=True)
        self.recommendations = tuple(
            Recommendation(**{**r.__dict__, "priority": i + 1}) for i, r in enumerate(ranked)
        )

    # -- savings maths -------------------------------------------------------

    def selected(self) -> list[Recommendation]:
        """The mutually-compatible subset that the savings total is built from."""
        chosen = _select_non_overlapping(self.recommendations)
        return sorted(chosen, key=lambda r: r.monthly_savings, reverse=True)

    def savings_by_service(self) -> dict[str, float]:
        """Per-service savings, composed multiplicatively.

        Two compatible changes to the same service act on what the *other* one
        leaves behind, so their savings compound rather than add. Running an
        instance on Spot (-70%) and also stopping it outside business hours
        (-64% of its hours) does not save 134% of the bill; it saves
        ``1 - 0.30 x 0.36 = 89%``.

        Each recommendation is therefore converted to a fraction of its
        service's cost and combined as ``1 - product(1 - fraction)``. That is
        bounded by 100% by construction, so no clamping is needed and a service
        can never be reported as saving more than it costs.
        """
        return compose_savings(self.selected(), self.service_costs)

    @property
    def realizable_monthly_savings(self) -> float:
        return round(sum(self.savings_by_service().values()), 2)

    @property
    def realizable_annual_savings(self) -> float:
        return round(self.realizable_monthly_savings * 12, 2)

    @property
    def headline_monthly_savings(self) -> float:
        """Uncapped sum of every recommendation - always >= the realizable figure.

        Exposed only so the UI can be explicit about the gap rather than quietly
        reporting the bigger number.
        """
        return round(sum(r.monthly_savings for r in self.recommendations), 2)

    # -- slices --------------------------------------------------------------

    def quick_wins(self) -> list[Recommendation]:
        return [r for r in self.recommendations if r.is_quick_win and r.monthly_savings > 0]

    @property
    def quick_win_monthly_savings(self) -> float:
        """Composed, not summed - quick wins on one service compound too."""
        return compose_total(_select_non_overlapping(self.quick_wins()), self.service_costs)

    def compose(self, recs: Iterable[Recommendation]) -> float:
        """Realizable savings for an arbitrary subset of this plan."""
        return compose_total(_select_non_overlapping(recs), self.service_costs)

    def by_category(self) -> dict[str, list[Recommendation]]:
        out: dict[str, list[Recommendation]] = {}
        for rec in self.recommendations:
            out.setdefault(rec.category.value, []).append(rec)
        return out

    def savings_by_category(self) -> dict[str, float]:
        """Realizable savings attributed to each category.

        Because savings compound per service, raw category sums would total more
        than :attr:`realizable_monthly_savings` and the breakdown chart would
        disagree with the headline figure. Each service's realizable savings are
        therefore split across its categories in proportion to their gross
        contribution, so the parts add up to the whole.
        """
        realizable = self.savings_by_service()
        gross: dict[str, dict[str, float]] = {}
        for rec in self.selected():
            if rec.monthly_savings > 0:
                gross.setdefault(rec.service, {})
                gross[rec.service][rec.category.value] = (
                    gross[rec.service].get(rec.category.value, 0.0) + rec.monthly_savings
                )

        out: dict[str, float] = {}
        for service, categories in gross.items():
            total_gross = sum(categories.values())
            if total_gross <= 0:
                continue
            share = realizable.get(service, 0.0) / total_gross
            for category, amount in categories.items():
                out[category] = out.get(category, 0.0) + amount * share

        return dict(
            sorted(
                ((k, round(v, 2)) for k, v in out.items()),
                key=lambda kv: kv[1],
                reverse=True,
            )
        )

    def for_service(self, service: str) -> list[Recommendation]:
        return [r for r in self.recommendations if r.service == service]

    def top(self, n: int = 10) -> list[Recommendation]:
        return list(self.recommendations[:n])

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": len(self.recommendations),
            "realizable_monthly_savings": self.realizable_monthly_savings,
            "realizable_annual_savings": self.realizable_annual_savings,
            "headline_monthly_savings": self.headline_monthly_savings,
            "savings_by_service": self.savings_by_service(),
            "savings_by_category": self.savings_by_category(),
            "quick_win_count": len(self.quick_wins()),
            "quick_win_monthly_savings": self.quick_win_monthly_savings,
            "recommendations": [r.to_dict() for r in self.recommendations],
        }
