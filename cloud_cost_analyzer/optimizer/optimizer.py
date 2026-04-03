"""Cost optimization recommendation engine."""

from dataclasses import dataclass

from core.cost_model import ServiceCost


@dataclass
class Recommendation:
    service: str
    action: str
    description: str
    monthly_savings: float
    annual_savings: float
    effort: str  # 'Low', 'Medium', 'High'


class CostOptimizer:
    def analyze(self, report_dict: dict) -> list[Recommendation]:
        recs = []
        for service_name, data in report_dict["services"].items():
            for lever in data["savings_levers"]:
                # Parse dollar amount from lever string if it contains '$'
                import re

                match = re.search(r"\$([0-9.]+)", lever)
                saving = (
                    float(match.group(1))
                    if match
                    else round(data["monthly_cost"] * 0.20, 2)
                )
                effort = (
                    "Low"
                    if "storage class" in lever.lower() or "reserved" in lever.lower()
                    else "Medium"
                )
                recs.append(
                    Recommendation(
                        service=service_name,
                        action=lever.split(":")[0].strip(),
                        description=lever,
                        monthly_savings=saving,
                        annual_savings=round(saving * 12, 2),
                        effort=effort,
                    )
                )
        recs.sort(key=lambda r: r.monthly_savings, reverse=True)
        for i, r in enumerate(recs):
            r.priority = i + 1
        return recs[:10]

    def total_possible_savings(self, recs) -> float:
        return round(sum(r.monthly_savings for r in recs), 2)
