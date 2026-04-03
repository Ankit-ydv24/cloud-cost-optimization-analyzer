"""CloudFront monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    transfer_cost = usage.data_transfer_gb * 0.0085
    request_cost = (usage.requests / 10_000) * 0.0100
    total = transfer_cost + request_cost

    breakdown = {"data_transfer": transfer_cost, "requests": request_cost}
    savings_levers = [
        "Increase cache TTL to reduce origin requests",
        "Enable compression to reduce transfer GB",
    ]

    return ServiceCost(
        service_name="CLOUDFRONT",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
