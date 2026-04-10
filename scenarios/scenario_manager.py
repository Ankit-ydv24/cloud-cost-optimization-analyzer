from dataclasses import dataclass, field
from core.usage_schema import (EC2Usage, EBSUsage, S3Usage, LambdaUsage,
                               RDSUsage, ELBUsage, CloudFrontUsage)
from core.aggregator import CostAggregator
from core.aws_pricing_client import AWSPricingClient
from calculators.ec2 import calculate as calc_ec2
from calculators.ebs import calculate as calc_ebs
from calculators.s3 import calculate as calc_s3
from calculators.lambda_calc import calculate as calc_lambda
from calculators.rds import calculate as calc_rds
from calculators.elb import calculate as calc_elb
from calculators.cloudfront import calculate as calc_cloudfront


@dataclass
class Scenario:
    name: str
    total_monthly_cost: float
    cost_by_service: dict[str, float]
    savings_vs_baseline: float
    savings_pct: float


def run_scenario(
    base_usages: dict,
    overrides: dict,
    scenario_name: str,
    baseline_cost: float = 0.0
) -> Scenario:

    client = AWSPricingClient()
    agg = CostAggregator()

    calc_map = {
        'EC2': (calc_ec2, EC2Usage, base_usages.get('EC2')),
        'EBS': (calc_ebs, EBSUsage, base_usages.get('EBS')),
        'S3': (calc_s3, S3Usage, base_usages.get('S3')),
        'LAMBDA': (calc_lambda, LambdaUsage, base_usages.get('LAMBDA')),
        'RDS': (calc_rds, RDSUsage, base_usages.get('RDS')),
        'ELB': (calc_elb, ELBUsage, base_usages.get('ELB')),
        'CLOUDFRONT': (
            calc_cloudfront,
            CloudFrontUsage,
            base_usages.get('CLOUDFRONT')
        ),
    }

    for svc_name, (calc_fn, UsageCls, base_usage) in calc_map.items():
        if base_usage is None:
            continue

        svc_overrides = overrides.get(svc_name, {})

        if svc_overrides:
            import dataclasses
            usage = dataclasses.replace(base_usage, **svc_overrides)
        else:
            usage = base_usage

        cost = calc_fn(usage, client)
        agg.add_service_cost(cost)

    total = agg.total_monthly_cost()
    savings = round(baseline_cost - total, 2) if baseline_cost > 0 else 0.0
    savings_pct = round(
        (savings / baseline_cost * 100) if baseline_cost > 0 else 0,
        1
    )

    return Scenario(
        name=scenario_name,
        total_monthly_cost=total,
        cost_by_service=agg.cost_by_service(),
        savings_vs_baseline=savings,
        savings_pct=savings_pct
    )