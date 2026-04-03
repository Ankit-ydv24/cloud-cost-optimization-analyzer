"""Core cost output data structures for the foundation layer."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ServiceCost:
    service_name: str
    monthly_cost: float
    breakdown: dict[str, float]
    savings_levers: list[str]
    pricing_model: str

    def total_annual_cost(self) -> float:
        return round(self.monthly_cost * 12, 2)

    def top_cost_item(self) -> tuple[str, float]:
        # returns the breakdown item with the highest cost
        return max(self.breakdown.items(), key=lambda x: x[1])

    def to_dict(self) -> dict:
        # return a plain dict representation (no dataclass types)
        return {
            "service_name": self.service_name,
            "monthly_cost": round(self.monthly_cost, 2),
            "annual_cost": self.total_annual_cost(),
            "breakdown": {k: round(v, 2) for k, v in self.breakdown.items()},
            "savings_levers": self.savings_levers,
            "pricing_model": self.pricing_model,
        }
