"""Cost result types.

The central invariant of this module: a :class:`ServiceCost` is built from
:class:`CostLineItem` objects and its ``monthly_cost`` is *derived* from them.
Nothing can report a total that disagrees with its own breakdown, which is what
lets the UI render a breakdown chart whose parts genuinely sum to the whole.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

MONTHS_PER_YEAR = 12


def money(value: float) -> float:
    """Round to cents, normalising ``-0.0`` to ``0.0``."""
    rounded = round(float(value) + 0.0, 2)
    return 0.0 if rounded == 0 else rounded


@dataclass(frozen=True)
class CostLineItem:
    """One billable dimension of a service.

    ``amount`` is authoritative. ``quantity``/``unit``/``unit_price`` are the
    audit trail that lets a report explain *why* the amount is what it is.
    """

    key: str
    label: str
    amount: float
    quantity: float = 0.0
    unit: str = ""
    unit_price: float = 0.0
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "amount": money(self.amount),
            "quantity": round(self.quantity, 4),
            "unit": self.unit,
            "unit_price": round(self.unit_price, 8),
            "note": self.note,
        }

    @property
    def basis(self) -> str:
        """Human-readable derivation, e.g. ``500 GB-month x $0.023``."""
        if not self.unit or self.quantity == 0:
            return ""
        qty = f"{self.quantity:,.2f}".rstrip("0").rstrip(".")
        return f"{qty} {self.unit} x ${self.unit_price:,.6f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class SavingsLever:
    """A named opportunity attached to a service, sized in dollars per month."""

    key: str
    label: str
    monthly_savings: float
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "monthly_savings": money(self.monthly_savings),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ServiceCost:
    """The monthly cost of one AWS service under a given usage profile."""

    service: str
    display_name: str
    region: str
    line_items: tuple[CostLineItem, ...]
    pricing_model: str = "ON_DEMAND"
    levers: tuple[SavingsLever, ...] = ()
    free_tier_credit: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def monthly_cost(self) -> float:
        return money(sum(item.amount for item in self.line_items))

    @property
    def annual_cost(self) -> float:
        return money(self.monthly_cost * MONTHS_PER_YEAR)

    @property
    def breakdown(self) -> dict[str, float]:
        """Line-item amounts keyed by label. Sums exactly to ``monthly_cost``."""
        out: dict[str, float] = {}
        for item in self.line_items:
            out[item.label] = money(out.get(item.label, 0.0) + item.amount)
        return out

    def top_cost_item(self) -> CostLineItem | None:
        billable = [i for i in self.line_items if i.amount > 0]
        return max(billable, key=lambda i: i.amount) if billable else None

    def to_dict(self) -> dict[str, Any]:
        top = self.top_cost_item()
        return {
            "service": self.service,
            "display_name": self.display_name,
            "region": self.region,
            "monthly_cost": self.monthly_cost,
            "annual_cost": self.annual_cost,
            "pricing_model": self.pricing_model,
            "free_tier_credit": money(self.free_tier_credit),
            "line_items": [i.to_dict() for i in self.line_items],
            "breakdown": self.breakdown,
            "levers": [lever.to_dict() for lever in self.levers],
            "top_cost_item": top.label if top else None,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class CostReport:
    """The aggregate view across every analysed service."""

    region: str
    currency: str
    services: tuple[ServiceCost, ...]
    generated_at: str = ""

    @property
    def total_monthly_cost(self) -> float:
        return money(sum(s.monthly_cost for s in self.services))

    @property
    def total_annual_cost(self) -> float:
        return money(self.total_monthly_cost * MONTHS_PER_YEAR)

    @property
    def total_free_tier_credit(self) -> float:
        return money(sum(s.free_tier_credit for s in self.services))

    @property
    def service_count(self) -> int:
        return len(self.services)

    @property
    def billable_service_count(self) -> int:
        return sum(1 for s in self.services if s.monthly_cost > 0)

    def by_name(self) -> dict[str, ServiceCost]:
        return {s.service: s for s in self.services}

    def get(self, service: str) -> ServiceCost | None:
        return self.by_name().get(service)

    def cost_of(self, service: str) -> float:
        found = self.get(service)
        return found.monthly_cost if found else 0.0

    def share_of_total(self, service: str) -> float:
        total = self.total_monthly_cost
        return round(self.cost_of(service) / total * 100, 1) if total > 0 else 0.0

    def ranked(self) -> list[ServiceCost]:
        return sorted(self.services, key=lambda s: s.monthly_cost, reverse=True)

    def to_dict(self) -> dict[str, Any]:
        total = self.total_monthly_cost
        services: dict[str, Any] = {}
        for svc in self.services:
            entry = svc.to_dict()
            entry["percent_of_total"] = (
                round(svc.monthly_cost / total * 100, 1) if total > 0 else 0.0
            )
            services[svc.service] = entry
        return {
            "region": self.region,
            "currency": self.currency,
            "generated_at": self.generated_at,
            "total_monthly_cost": total,
            "total_annual_cost": self.total_annual_cost,
            "total_free_tier_credit": self.total_free_tier_credit,
            "service_count": self.service_count,
            "billable_service_count": self.billable_service_count,
            "services": services,
        }


def sum_line_items(items: Iterable[CostLineItem]) -> float:
    return money(sum(i.amount for i in items))
