"""Foundation pipeline smoke test for Ankit's core layer."""

import json
import os
import sys


PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
CORE_IMPORT_ROOT = os.path.join(PROJECT_ROOT, "cloud_cost_analyzer")
if CORE_IMPORT_ROOT not in sys.path:
    sys.path.insert(0, CORE_IMPORT_ROOT)

from core.aggregator import CostAggregator
from core.aws_pricing_client import AWSPricingClient
from core.cost_model import ServiceCost
from core.usage_schema import EC2Usage, S3Usage


def main() -> None:
    usage_path = os.path.join(PROJECT_ROOT, "sample_usage.json")
    with open(usage_path) as f:
        usage_data = json.load(f)

    pricing_client = AWSPricingClient()
    _ = pricing_client

    aggregator = CostAggregator()

    ec2 = EC2Usage(**usage_data["EC2"])
    ec2.validate()
    ec2_cost = ServiceCost(
        service_name="EC2",
        monthly_cost=30.0,
        breakdown={"compute": 30.0},
        savings_levers=["Switch to Reserved: save $18/mo"],
        pricing_model="ON_DEMAND",
    )
    aggregator.add_service_cost(ec2_cost)

    s3 = S3Usage(**usage_data["S3"])
    s3.validate()
    s3_cost = ServiceCost(
        service_name="S3",
        monthly_cost=12.50,
        breakdown={"storage": 10.0, "requests": 2.5},
        savings_levers=["Move cold objects to STANDARD_IA"],
        pricing_model="ON_DEMAND",
    )
    aggregator.add_service_cost(s3_cost)

    report = aggregator.to_report_dict()
    print(json.dumps(report, indent=2))

    assert report["total_monthly_cost"] == 42.50
    print("FOUNDATION OK")


if __name__ == "__main__":
    main()
