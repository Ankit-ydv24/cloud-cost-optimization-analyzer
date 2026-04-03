"""S3 monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    storage_prices = {
        "STANDARD": 0.023,
        "STANDARD_IA": 0.0125,
        "GLACIER": 0.004,
        "INTELLIGENT_TIERING": 0.023,
    }
    storage_cost = usage.storage_gb * storage_prices[usage.storage_class]
    put_cost = (usage.put_requests / 1000) * 0.005
    get_cost = (usage.get_requests / 1000) * 0.0004
    transfer_cost = usage.data_transfer_gb * 0.09

    total = storage_cost + put_cost + get_cost + transfer_cost
    breakdown = {
        "storage": storage_cost,
        "put_requests": put_cost,
        "get_requests": get_cost,
        "data_transfer": transfer_cost,
    }
    savings_levers = [
        "Migrate non-critical data from STANDARD to STANDARD_IA",
        "Move cold archives from STANDARD to GLACIER",
        "Use INTELLIGENT_TIERING for unpredictable access patterns",
    ]

    return ServiceCost(
        service_name="S3",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
