"""Lambda monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    FREE_REQUESTS = 1_000_000
    FREE_GB_SECONDS = 400_000

    billable_requests = max(0, usage.requests_per_month - FREE_REQUESTS)
    gb_seconds = (
        (usage.memory_mb / 1024)
        * (usage.avg_duration_ms / 1000)
        * usage.requests_per_month
    )
    billable_gb_seconds = max(0, gb_seconds - FREE_GB_SECONDS)
    request_cost = (billable_requests / 1_000_000) * 0.20
    duration_cost = billable_gb_seconds * 0.0000166667

    total = request_cost + duration_cost
    breakdown = {
        "requests": request_cost,
        "duration": duration_cost,
        "free_tier_saved": round(
            (min(usage.requests_per_month, FREE_REQUESTS) / 1_000_000) * 0.20,
            4,
        ),
    }
    savings_levers = [
        f"Reduce memory from {usage.memory_mb}MB if underutilized",
        "Optimize function duration",
    ]

    return ServiceCost(
        service_name="LAMBDA",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
