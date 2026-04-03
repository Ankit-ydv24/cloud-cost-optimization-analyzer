"""ELB monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    hourly_prices = {"ALB": 0.008, "NLB": 0.008, "CLB": 0.025}
    lcu_prices = {"ALB": 0.008, "NLB": 0.006, "CLB": 0.008}

    hourly_cost = hourly_prices[usage.lb_type] * usage.hours_per_month
    lcu_cost = lcu_prices[usage.lb_type] * usage.lcu_per_hour * usage.hours_per_month
    total = hourly_cost + lcu_cost

    breakdown = {"hourly": hourly_cost, "lcu": lcu_cost}
    savings_levers = [
        "Consolidate multiple CLBs into one ALB",
        "Remove idle load balancers",
    ]

    return ServiceCost(
        service_name="ELB",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
