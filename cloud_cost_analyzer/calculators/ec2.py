"""EC2 monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    hourly_rate = client.get_price_cached("AmazonEC2", {"instanceType": usage.instance_type})
    on_demand = round(hourly_rate * usage.hours_per_month, 2)
    reserved = round(on_demand * 0.60, 2)
    spot = round(on_demand * 0.35, 2)

    actual_cost = (
        on_demand
        if usage.pricing_model == "ON_DEMAND"
        else reserved
        if usage.pricing_model == "RESERVED_1YR"
        else spot
    )

    breakdown = {"compute": actual_cost}
    savings_levers = [
        f"Switch to 1-yr Reserved: save ${round(on_demand - reserved, 2)}/mo",
        f"Use Spot Instance: save ${round(on_demand - spot, 2)}/mo (fault-tolerant workloads only)",
    ]

    return ServiceCost(
        service_name="EC2",
        monthly_cost=actual_cost,
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model=usage.pricing_model,
    )
