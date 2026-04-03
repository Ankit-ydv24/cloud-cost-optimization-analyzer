"""RDS monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    hourly_rate = client.get_price_cached("AmazonRDS", {"instanceType": usage.instance_type})
    instance_cost = hourly_rate * 730 * (2.0 if usage.multi_az else 1.0)
    storage_cost = usage.storage_gb * 0.115
    total = instance_cost + storage_cost

    breakdown = {"instance": instance_cost, "storage": storage_cost}
    savings_levers = [
        "1-yr Reserved RDS: save ~40%",
        "Disable Multi-AZ for dev/test"
        if usage.multi_az
        else "Enable Multi-AZ only for production",
    ]

    return ServiceCost(
        service_name="RDS",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
