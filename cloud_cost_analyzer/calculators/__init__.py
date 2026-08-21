"""Per-service monthly cost calculators.

Every calculator has the same shape::

    calculate(usage, client: PricingClient) -> ServiceCost

and every one returns a :class:`ServiceCost` whose line items sum to its total.
:data:`CALCULATORS` is the registry the engine iterates, so adding a service
means adding a module and one entry here.
"""

from __future__ import annotations

from collections.abc import Callable

from cloud_cost_analyzer.calculators import cloudfront, ebs, ec2, elb, lambda_calc, rds, s3

CALCULATORS: dict[str, Callable] = {
    "EC2": ec2.calculate,
    "EBS": ebs.calculate,
    "S3": s3.calculate,
    "LAMBDA": lambda_calc.calculate,
    "RDS": rds.calculate,
    "ELB": elb.calculate,
    "CLOUDFRONT": cloudfront.calculate,
}

__all__ = ["CALCULATORS", "ec2", "ebs", "s3", "lambda_calc", "rds", "elb", "cloudfront"]
