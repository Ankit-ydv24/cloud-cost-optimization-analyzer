"""EBS monthly cost calculator."""

from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost


def calculate(usage, client: AWSPricingClient) -> ServiceCost:
    storage_cost = usage.size_gb * 0.08
    iops_cost = max(0, usage.iops - 3000) * 0.005 if usage.volume_type == "gp3" else 0
    throughput_cost = (
        max(0, usage.throughput_mbps - 125) * 0.04 if usage.volume_type == "gp3" else 0
    )
    total = storage_cost + iops_cost + throughput_cost

    breakdown = {
        "storage": storage_cost,
        "iops": iops_cost,
        "throughput": throughput_cost,
    }
    savings_levers = [
        "Reduce provisioned IOPS to actual usage",
        "Migrate io2 to gp3 if IOPS < 16000: save ~40%",
    ]

    return ServiceCost(
        service_name="EBS",
        monthly_cost=round(total, 2),
        breakdown=breakdown,
        savings_levers=savings_levers,
        pricing_model="ON_DEMAND",
    )
