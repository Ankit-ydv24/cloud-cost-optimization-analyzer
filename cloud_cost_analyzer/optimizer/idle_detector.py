from dataclasses import dataclass
from typing import List

from core.usage_schema import (
    EC2Usage,
    EBSUsage,
    S3Usage,
    LambdaUsage,
    RDSUsage,
    ELBUsage,
    CloudFrontUsage,
)


@dataclass
class IdleWarning:
    service: str
    resource_detail: str
    reason: str
    estimated_waste: float
    severity: str
    action: str


def detect_idle_resources(usages: dict, costs: dict) -> List[IdleWarning]:
    warnings = []

    ec2: EC2Usage = usages.get("EC2")
    ebs: EBSUsage = usages.get("EBS")
    lmb: LambdaUsage = usages.get("LAMBDA")
    rds: RDSUsage = usages.get("RDS")
    elb: ELBUsage = usages.get("ELB")
    s3: S3Usage = usages.get("S3")
    cf: CloudFrontUsage = usages.get("CLOUDFRONT")

    ec2_cost = costs.get("EC2", {}).get("monthly_cost", 0)
    ebs_cost = costs.get("EBS", {}).get("monthly_cost", 0)
    lmb_cost = costs.get("LAMBDA", {}).get("monthly_cost", 0)
    rds_cost = costs.get("RDS", {}).get("monthly_cost", 0)
    elb_cost = costs.get("ELB", {}).get("monthly_cost", 0)
    cf_cost = costs.get("CLOUDFRONT", {}).get("monthly_cost", 0)

    # EC2 rules
    if ec2 and ec2.hours_per_month < 100:
        warnings.append(
            IdleWarning(
                "EC2",
                ec2.instance_type,
                f"Instance running only {ec2.hours_per_month}h/mo - likely idle or dev-only.",
                round(ec2_cost * 0.7, 2),
                "High",
                "Stop instance when not in use. Use Instance Scheduler.",
            )
        )

    if ec2 and ec2.pricing_model == "ON_DEMAND" and ec2.hours_per_month >= 500:
        warnings.append(
            IdleWarning(
                "EC2",
                ec2.instance_type,
                f"Running {ec2.hours_per_month}h/mo on On-Demand. Reserved would save ~40%.",
                round(ec2_cost * 0.4, 2),
                "High",
                "Switch to 1-yr Reserved Instance.",
            )
        )

    # EBS rules
    if ebs and ebs.iops < 200 and ebs.volume_type in ("io1", "io2"):
        warnings.append(
            IdleWarning(
                "EBS",
                f"{ebs.volume_type} {ebs.size_gb}GB",
                f"io2/io1 volume with only {ebs.iops} IOPS provisioned - massive over-provisioning.",
                round(ebs_cost * 0.5, 2),
                "High",
                "Migrate to gp3 - same performance at much lower cost.",
            )
        )

    if ebs and ebs.size_gb > 500 and ebs.volume_type == "gp3":
        warnings.append(
            IdleWarning(
                "EBS",
                f"gp3 {ebs.size_gb}GB",
                "Large gp3 volume - verify full disk utilization before month end.",
                round(ebs_cost * 0.2, 2),
                "Low",
                "Check actual disk usage. Delete snapshots older than 90 days.",
            )
        )

    # Lambda rules
    if lmb and lmb.memory_mb >= 1024 and lmb.avg_duration_ms < 100:
        warnings.append(
            IdleWarning(
                "Lambda",
                f"{lmb.memory_mb}MB / {lmb.avg_duration_ms}ms",
                f"High memory ({lmb.memory_mb}MB) for a very short function ({lmb.avg_duration_ms}ms). Memory likely unused.",
                round(lmb_cost * 0.4, 2),
                "Medium",
                "Try reducing memory to 512MB. Test performance before committing.",
            )
        )

    if lmb and lmb.requests_per_month < 100_000:
        warnings.append(
            IdleWarning(
                "Lambda",
                f"{lmb.requests_per_month:,} requests/mo",
                "Very low Lambda invocation count - function may be unused.",
                round(lmb_cost, 2),
                "Low",
                "Verify the function is still needed. If not, delete it.",
            )
        )

    # RDS rules
    if rds and not rds.multi_az and rds_cost > 50:
        warnings.append(
            IdleWarning(
                "RDS",
                f"{rds.instance_type} ({rds.engine})",
                "High-cost RDS without Multi-AZ. If this is production, it has no failover.",
                0,
                "Medium",
                "Enable Multi-AZ for production databases.",
            )
        )

    if rds and rds.storage_gb < 30 and rds_cost > 40:
        warnings.append(
            IdleWarning(
                "RDS",
                f"{rds.instance_type}",
                "Expensive instance with very small storage - likely a dev/test DB.",
                round(rds_cost * 0.6, 2),
                "High",
                "Schedule off-hours shutdown for non-production RDS instances.",
            )
        )

    # ELB rules
    if elb and elb.lcu_per_hour < 0.5:
        warnings.append(
            IdleWarning(
                "ELB",
                f"{elb.lb_type}",
                f"Load balancer with {elb.lcu_per_hour} LCU/hr - very low traffic. May be idle.",
                round(elb_cost * 0.8, 2),
                "High",
                "Remove if unused. You still pay the hourly rate even with zero traffic.",
            )
        )

    # CloudFront rules
    if cf and cf.data_transfer_gb < 10:
        warnings.append(
            IdleWarning(
                "CloudFront",
                f"{cf.data_transfer_gb}GB transfer",
                "Very low CloudFront transfer - distribution may be unused or misconfigured.",
                round(cf_cost * 0.9, 2),
                "Medium",
                "Verify distribution has real traffic. Disable if unused.",
            )
        )

    warnings.sort(key=lambda w: w.estimated_waste, reverse=True)
    _ = s3
    return warnings
