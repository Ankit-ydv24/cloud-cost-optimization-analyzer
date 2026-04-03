"""Aggregation utilities for combining service-level cost results."""

from core.cost_model import ServiceCost


class CostAggregator:
    def __init__(self):
        self._costs: list[ServiceCost] = []

    def add_service_cost(self, cost: ServiceCost):
        self._costs.append(cost)

    def total_monthly_cost(self) -> float:
        return round(sum(c.monthly_cost for c in self._costs), 2)

    def cost_by_service(self) -> dict[str, float]:
        return {c.service_name: round(c.monthly_cost, 2) for c in self._costs}

    def all_savings_levers(self) -> list[str]:
        levers = []
        for c in self._costs:
            levers.extend(c.savings_levers)
        return levers

    def to_report_dict(self) -> dict:
        total = self.total_monthly_cost()
        services_dict = {}
        for c in self._costs:
            d = c.to_dict()
            d["percent_of_total"] = round(
                (c.monthly_cost / total * 100) if total > 0 else 0, 1
            )
            services_dict[c.service_name] = d
        return {
            "total_monthly_cost": total,
            "total_annual_cost": round(total * 12, 2),
            "service_count": len(self._costs),
            "services": services_dict,
        }

    def reset(self):
        self._costs = []
