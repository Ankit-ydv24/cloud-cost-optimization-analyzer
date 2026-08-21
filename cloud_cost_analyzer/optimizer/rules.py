"""The optimization rule set.

Each rule is a function ``(RuleContext) -> Iterable[Recommendation]``. Rules are
pure, independently testable, and every dollar figure is computed from the
priced model rather than parsed out of a sentence.

Rules that propose *alternatives* to one another share an ``exclusive_group`` so
the plan counts only the best of them - e.g. you can buy a Savings Plan or run
on Spot, not both on the same instance-hours.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from cloud_cost_analyzer.core.cost_model import CostReport, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingCatalog
from cloud_cost_analyzer.core.usage import (
    CloudFrontUsage,
    EBSUsage,
    EC2Usage,
    ELBUsage,
    LambdaUsage,
    RDSUsage,
    S3Usage,
    UsageProfile,
)
from cloud_cost_analyzer.optimizer.models import Category, Effort, Recommendation, Risk

NON_PROD = {"development", "test", "staging"}
# Hours a weekday-only 8am-8pm schedule leaves running: 12h x ~22 working days.
BUSINESS_HOURS_PER_MONTH = 264


@dataclass
class RuleContext:
    """Everything a rule may read."""

    profile: UsageProfile
    report: CostReport
    catalog: PricingCatalog

    def usage(self, service: str):
        return self.profile.usages.get(service)

    def cost(self, service: str) -> ServiceCost | None:
        return self.report.get(service)

    def line_amount(self, service: str, key: str) -> float:
        svc = self.cost(service)
        if not svc:
            return 0.0
        return sum(i.amount for i in svc.line_items if i.key == key)


Rule = Callable[[RuleContext], Iterable[Recommendation]]
RULES: list[Rule] = []


def rule(fn: Rule) -> Rule:
    RULES.append(fn)
    return fn


# ---------------------------------------------------------------------------
# EC2
# ---------------------------------------------------------------------------


@rule
def ec2_commitment(ctx: RuleContext) -> Iterable[Recommendation]:
    """Steady-state on-demand compute should be on a commitment or Spot."""
    usage: EC2Usage | None = ctx.usage("EC2")
    svc = ctx.cost("EC2")
    if not usage or not svc or svc.monthly_cost <= 0:
        return
    if usage.pricing_model != "ON_DEMAND":
        return
    if usage.hours_per_month < 500:
        return  # not steady-state enough to commit; the scheduling rule covers it

    compute = ctx.line_amount("EC2", "compute") + ctx.line_amount("EC2", "windows_license")

    options = [
        ("SAVINGS_PLAN_1YR", Effort.LOW, Risk.LOW, 0.95,
         "Compute Savings Plans apply automatically across instance families, sizes and regions.",
         ("Review the last 30 days of on-demand spend in Cost Explorer.",
          "Buy a 1-year no-upfront Compute Savings Plan at ~80% of steady-state usage.",
          "Leave the remaining 20% on on-demand to absorb workload changes.")),
        ("RESERVED_3YR_ALL_UPFRONT", Effort.MEDIUM, Risk.MEDIUM, 0.85,
         "The deepest discount available, in exchange for a 3-year capital commitment.",
         ("Confirm the workload has a 3-year horizon.",
          "Model the cash-flow impact of an all-upfront purchase.",
          "Buy convertible RIs if the instance family may change.")),
        ("SPOT", Effort.HIGH, Risk.HIGH, 0.6,
         "Spot capacity can be reclaimed with a 2-minute warning; only fault-tolerant "
         "workloads qualify.",
         ("Confirm the workload is stateless and interruption-tolerant.",
          "Move it behind an Auto Scaling group with a mixed-instances policy.",
          "Diversify across at least 4 instance types and 3 AZs.")),
    ]

    for term_key, effort, risk, confidence, rationale, steps in options:
        term = ctx.catalog.ec2_term(term_key)
        savings = compute * (1 - float(term["multiplier"]))
        if savings <= 0.01:
            continue
        yield Recommendation(
            id=f"ec2.commitment.{term_key.lower()}",
            service="EC2",
            category=Category.PURCHASING,
            title=f"Move EC2 to {term['label']}",
            rationale=f"{usage.instance_count} x {usage.instance_type} runs "
            f"{usage.hours_per_month:g} h/month on on-demand. {rationale}",
            monthly_savings=savings,
            effort=effort,
            risk=risk,
            confidence=confidence,
            steps=steps,
            exclusive_group="ec2:compute-term",
            evidence={
                "current_model": usage.pricing_model,
                "target_model": term_key,
                "discount_pct": round((1 - float(term["multiplier"])) * 100, 1),
                "addressable_spend": round(compute, 2),
            },
        )


@rule
def ec2_rightsizing(ctx: RuleContext) -> Iterable[Recommendation]:
    """Sustained low CPU *and* memory means the instance is oversized."""
    usage: EC2Usage | None = ctx.usage("EC2")
    svc = ctx.cost("EC2")
    if not usage or not svc or svc.monthly_cost <= 0:
        return
    if usage.cpu_utilization_pct >= 40 or usage.memory_utilization_pct >= 60:
        return

    smaller = ctx.catalog.ec2_smaller_instance(usage.instance_type)
    if not smaller:
        return

    current_hourly = ctx.catalog.ec2_hourly(usage.instance_type, usage.region, usage.os)
    target_hourly = ctx.catalog.ec2_hourly(smaller, usage.region, usage.os)
    multiplier = float(ctx.catalog.ec2_term(usage.pricing_model)["multiplier"])
    hours = usage.hours_per_month * usage.instance_count
    savings = (current_hourly - target_hourly) * multiplier * hours
    if savings <= 0.01:
        return

    target_spec = ctx.catalog.ec2_spec(smaller)
    projected_cpu = usage.cpu_utilization_pct * ctx.catalog.ec2_spec(usage.instance_type).vcpu / target_spec.vcpu

    yield Recommendation(
        id="ec2.rightsize",
        service="EC2",
        category=Category.RIGHTSIZING,
        title=f"Downsize {usage.instance_type} to {smaller}",
        rationale=f"CPU averages {usage.cpu_utilization_pct:.0f}% and memory "
        f"{usage.memory_utilization_pct:.0f}%. On {smaller} the same workload would sit "
        f"near {min(projected_cpu, 95):.0f}% CPU - still inside a safe band.",
        monthly_savings=savings,
        effort=Effort.MEDIUM,
        risk=Risk.MEDIUM if projected_cpu > 70 else Risk.LOW,
        confidence=0.8,
        steps=(
            "Confirm the utilisation pattern over a full 14-day window, including peaks.",
            f"Resize one instance to {smaller} and soak it for a week.",
            "Roll the change out through the launch template once metrics hold.",
        ),
        exclusive_group="ec2:instance-shape",
        evidence={
            "current_type": usage.instance_type,
            "target_type": smaller,
            "current_vcpu": ctx.catalog.ec2_spec(usage.instance_type).vcpu,
            "target_vcpu": target_spec.vcpu,
            "cpu_utilization_pct": usage.cpu_utilization_pct,
            "memory_utilization_pct": usage.memory_utilization_pct,
        },
    )


@rule
def ec2_graviton(ctx: RuleContext) -> Iterable[Recommendation]:
    """Same shape, arm64, lower rate."""
    usage: EC2Usage | None = ctx.usage("EC2")
    svc = ctx.cost("EC2")
    if not usage or not svc or svc.monthly_cost <= 0:
        return
    target = ctx.catalog.ec2_graviton_equivalent(usage.instance_type)
    if not target:
        return

    multiplier = float(ctx.catalog.ec2_term(usage.pricing_model)["multiplier"])
    hours = usage.hours_per_month * usage.instance_count
    savings = (
        ctx.catalog.ec2_hourly(usage.instance_type, usage.region, usage.os)
        - ctx.catalog.ec2_hourly(target, usage.region, usage.os)
    ) * multiplier * hours
    if savings <= 0.01:
        return

    yield Recommendation(
        id="ec2.graviton",
        service="EC2",
        category=Category.ARCHITECTURE,
        title=f"Migrate {usage.instance_type} to Graviton ({target})",
        rationale=f"{target} offers the same vCPU and memory on arm64 at a lower hourly rate. "
        "Interpreted and JVM workloads usually move with only a base-image change.",
        monthly_savings=savings,
        effort=Effort.MEDIUM,
        risk=Risk.MEDIUM,
        confidence=0.75,
        steps=(
            "Audit dependencies for arm64 wheels or native binaries.",
            "Build a multi-arch container image.",
            f"Canary one {target} instance behind the existing load balancer.",
        ),
        exclusive_group="ec2:instance-shape",
        evidence={"current_type": usage.instance_type, "target_type": target},
    )


@rule
def ec2_schedule_nonprod(ctx: RuleContext) -> Iterable[Recommendation]:
    """Non-production compute running 24/7 is paying for nights and weekends."""
    usage: EC2Usage | None = ctx.usage("EC2")
    svc = ctx.cost("EC2")
    if not usage or not svc or svc.monthly_cost <= 0:
        return
    if usage.environment not in NON_PROD or usage.hours_per_month <= BUSINESS_HOURS_PER_MONTH:
        return

    compute = ctx.line_amount("EC2", "compute") + ctx.line_amount("EC2", "windows_license")
    reclaimable_hours = usage.hours_per_month - BUSINESS_HOURS_PER_MONTH
    savings = compute * (reclaimable_hours / usage.hours_per_month)
    if savings <= 0.01:
        return

    yield Recommendation(
        id="ec2.schedule",
        service="EC2",
        category=Category.SCHEDULING,
        title="Stop non-production EC2 outside business hours",
        rationale=f"This is a '{usage.environment}' instance running {usage.hours_per_month:g} h/month. "
        f"A weekday 8am-8pm schedule needs only {BUSINESS_HOURS_PER_MONTH} h, releasing "
        f"{reclaimable_hours:g} h of billed time.",
        monthly_savings=savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.9,
        steps=(
            "Tag the instance with a schedule key (e.g. Schedule=office-hours).",
            "Deploy AWS Instance Scheduler or an EventBridge start/stop pair.",
            "Give the team a self-service override for late work.",
        ),
        evidence={
            "environment": usage.environment,
            "current_hours": usage.hours_per_month,
            "target_hours": BUSINESS_HOURS_PER_MONTH,
        },
    )


# ---------------------------------------------------------------------------
# EBS
# ---------------------------------------------------------------------------


@rule
def ebs_gp3_migration(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: EBSUsage | None = ctx.usage("EBS")
    svc = ctx.cost("EBS")
    if not usage or not svc or usage.volume_type == "gp3":
        return
    lever = next((lv for lv in svc.levers if lv.key == "ebs:migrate_gp3"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return

    yield Recommendation(
        id="ebs.gp3",
        service="EBS",
        category=Category.STORAGE,
        title=f"Migrate {usage.volume_type} volumes to gp3",
        rationale=f"gp3 costs less per GB than {usage.volume_type} and includes 3,000 IOPS and "
        "125 MB/s at no extra charge. The change is online - no snapshot/restore needed.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.95,
        steps=(
            "Run `aws ec2 modify-volume --volume-type gp3` on a non-critical volume first.",
            "Confirm the baseline 3,000 IOPS covers observed demand.",
            "Batch the remaining volumes; the modification is online.",
        ),
        exclusive_group="ebs:volume-type",
        evidence={
            "current_type": usage.volume_type,
            "target_type": "gp3",
            "volume_count": usage.volume_count,
        },
    )


@rule
def ebs_overprovisioned_iops(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: EBSUsage | None = ctx.usage("EBS")
    if not usage:
        return
    iops_cost = ctx.line_amount("EBS", "iops")
    if iops_cost <= 0.01:
        return
    rates = ctx.catalog.ebs_rates(usage.volume_type, usage.region)
    if usage.iops > rates["included_iops"] * 2 or usage.volume_type in ("io1", "io2"):
        yield Recommendation(
            id="ebs.iops",
            service="EBS",
            category=Category.RIGHTSIZING,
            title=f"Right-size provisioned IOPS ({usage.iops:,} currently provisioned)",
            rationale="Provisioned IOPS bill whether or not they are consumed. Most volumes "
            "provisioned above the free baseline never reach it.",
            monthly_savings=iops_cost * 0.6,
            effort=Effort.LOW,
            risk=Risk.MEDIUM,
            confidence=0.7,
            steps=(
                "Chart VolumeReadOps + VolumeWriteOps p99 in CloudWatch over 30 days.",
                "Set provisioned IOPS to p99 x 1.3.",
                "Alarm on VolumeQueueLength so throttling surfaces immediately.",
            ),
            evidence={"provisioned_iops": usage.iops, "included_iops": rates["included_iops"]},
        )


@rule
def ebs_unattached(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: EBSUsage | None = ctx.usage("EBS")
    svc = ctx.cost("EBS")
    if not usage or not svc or usage.attached or svc.monthly_cost <= 0:
        return
    yield Recommendation(
        id="ebs.unattached",
        service="EBS",
        category=Category.WASTE,
        title=f"Delete {usage.volume_count} unattached EBS volume(s)",
        rationale="Unattached volumes bill at the full provisioned rate and serve no workload. "
        "This is the purest form of cloud waste.",
        monthly_savings=svc.monthly_cost,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.95,
        steps=(
            "Snapshot each volume so the data is recoverable.",
            "Confirm no Auto Scaling group or AMI references it.",
            "Delete the volumes and set a lifecycle policy on the snapshots.",
        ),
        evidence={"attached": False, "volume_count": usage.volume_count},
    )


@rule
def ebs_unused_capacity(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: EBSUsage | None = ctx.usage("EBS")
    svc = ctx.cost("EBS")
    if not usage or not svc or not usage.attached:
        return
    if usage.utilization_pct >= 60 or usage.size_gb <= 0:
        return
    lever = next((lv for lv in svc.levers if lv.key == "ebs:rightsize_capacity"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return

    yield Recommendation(
        id="ebs.capacity",
        service="EBS",
        category=Category.RIGHTSIZING,
        title=f"Reclaim unused EBS capacity ({usage.utilization_pct:.0f}% full)",
        rationale=f"{usage.used_gb:g} GB used of {usage.size_gb:g} GB provisioned per volume. "
        "EBS bills provisioned capacity, not consumed capacity.",
        monthly_savings=lever.monthly_savings * 0.7,  # leave 30% growth headroom
        effort=Effort.MEDIUM,
        risk=Risk.MEDIUM,
        confidence=0.7,
        steps=(
            "Confirm the filesystem is not thin-provisioned or heavily fragmented.",
            "Create a smaller volume, sync, and swap during a maintenance window.",
            "Enable EBS Elastic Volumes so future growth is an online operation.",
        ),
        evidence={
            "provisioned_gb": usage.size_gb,
            "used_gb": usage.used_gb,
            "utilization_pct": usage.utilization_pct,
        },
    )


@rule
def ebs_snapshot_lifecycle(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: EBSUsage | None = ctx.usage("EBS")
    snapshot_cost = ctx.line_amount("EBS", "snapshots")
    if not usage or snapshot_cost <= 0.01:
        return
    if usage.snapshot_gb < usage.size_gb * 2:
        return
    yield Recommendation(
        id="ebs.snapshots",
        service="EBS",
        category=Category.WASTE,
        title="Apply a lifecycle policy to EBS snapshots",
        rationale=f"{usage.snapshot_gb:,.0f} GB of snapshots against {usage.size_gb:,.0f} GB of "
        "source volume suggests snapshots are accumulating without expiry.",
        monthly_savings=snapshot_cost * 0.5,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.8,
        steps=(
            "Create a Data Lifecycle Manager policy: daily for 7 days, weekly for 4, monthly for 12.",
            "Archive compliance-hold snapshots to the Snapshot Archive tier.",
            "Delete snapshots orphaned by already-deleted volumes.",
        ),
        evidence={"snapshot_gb": usage.snapshot_gb, "source_gb": usage.size_gb},
    )


# ---------------------------------------------------------------------------
# S3
# ---------------------------------------------------------------------------


@rule
def s3_tiering(ctx: RuleContext) -> Iterable[Recommendation]:
    """Lifecycle cold data down the storage-class ladder."""
    usage: S3Usage | None = ctx.usage("S3")
    svc = ctx.cost("S3")
    if not usage or not svc or usage.cold_gb <= 0:
        return

    targets = {
        "STANDARD_IA": (Effort.LOW, Risk.LOW, 0.9, "Millisecond access retained; 30-day minimum."),
        "GLACIER_IR": (Effort.LOW, Risk.LOW, 0.85, "Millisecond access; 90-day minimum, higher retrieval fee."),
        "GLACIER_FLEXIBLE": (Effort.MEDIUM, Risk.MEDIUM, 0.8, "Minutes-to-hours retrieval; 90-day minimum."),
        "DEEP_ARCHIVE": (Effort.MEDIUM, Risk.HIGH, 0.75, "12-hour retrieval; 180-day minimum. Archives only."),
    }

    for lever in svc.levers:
        if not lever.key.startswith("s3:tier:"):
            continue
        target = lever.key.rsplit(":", 1)[-1]
        if target not in targets or lever.monthly_savings <= 0.01:
            continue
        effort, risk, confidence, note = targets[target]
        spec = ctx.catalog.s3_class(target)
        yield Recommendation(
            id=f"s3.tier.{target.lower()}",
            service="S3",
            category=Category.STORAGE,
            title=f"Lifecycle cold objects to {spec['label']}",
            rationale=f"{usage.cold_data_pct:.0f}% of the bucket ({usage.cold_gb:,.0f} GB) is "
            f"rarely accessed. {note}",
            monthly_savings=lever.monthly_savings,
            effort=effort,
            risk=risk,
            confidence=confidence,
            steps=(
                "Enable S3 Storage Lens to confirm the access pattern per prefix.",
                f"Add a lifecycle rule transitioning objects to {target} after {spec['min_days']} days.",
                "Verify no application path does a synchronous read of archived prefixes.",
            ),
            exclusive_group="s3:cold-tier",
            evidence={
                "cold_gb": usage.cold_gb,
                "target_class": target,
                "min_days": spec["min_days"],
                "retrieval_gb": spec["retrieval_gb"],
            },
        )


@rule
def s3_intelligent_tiering(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: S3Usage | None = ctx.usage("S3")
    svc = ctx.cost("S3")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "s3:intelligent_tiering"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    avg_object_kb = svc.metadata.get("avg_object_kb", 0)
    if avg_object_kb < 128:
        return  # monitoring fee dominates for small objects

    yield Recommendation(
        id="s3.intelligent_tiering",
        service="S3",
        category=Category.STORAGE,
        title="Enable S3 Intelligent-Tiering on the bucket",
        rationale=f"Average object size is {avg_object_kb:,.0f} KB, comfortably above the 128 KB "
        "threshold where the monitoring fee pays for itself. Objects move between tiers "
        "automatically with no retrieval charge.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.85,
        steps=(
            "Apply an Intelligent-Tiering configuration to the bucket.",
            "Opt in to the Archive Access tiers for genuinely cold prefixes.",
            "Leave objects under 128 KB in Standard - they are not eligible.",
        ),
        exclusive_group="s3:cold-tier",
        evidence={"avg_object_kb": avg_object_kb, "object_count": usage.object_count},
    )


@rule
def s3_incomplete_uploads(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: S3Usage | None = ctx.usage("S3")
    svc = ctx.cost("S3")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "s3:abort_multipart"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    yield Recommendation(
        id="s3.multipart",
        service="S3",
        category=Category.WASTE,
        title="Expire incomplete multipart uploads",
        rationale=f"{usage.incomplete_multipart_gb:,.0f} GB of abandoned upload parts are billed as "
        "storage but do not appear in the object listing.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.95,
        steps=(
            "Add an AbortIncompleteMultipartUpload lifecycle rule with a 7-day expiry.",
            "Apply the same rule to every bucket in the account as a standard.",
        ),
        evidence={"incomplete_multipart_gb": usage.incomplete_multipart_gb},
    )


@rule
def s3_egress_via_cloudfront(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: S3Usage | None = ctx.usage("S3")
    svc = ctx.cost("S3")
    if not usage or not svc:
        return
    egress = ctx.line_amount("S3", "data_transfer")
    if egress <= 1.0:
        return
    yield Recommendation(
        id="s3.cloudfront",
        service="S3",
        category=Category.NETWORKING,
        title="Front public S3 objects with CloudFront",
        rationale=f"${egress:,.2f}/month of S3 internet egress. Transfer from S3 to CloudFront is "
        "free, and edge egress is cheaper per GB - the cached share costs nothing to re-serve.",
        monthly_savings=egress * 0.4,
        effort=Effort.MEDIUM,
        risk=Risk.LOW,
        confidence=0.75,
        steps=(
            "Create a distribution with the bucket as an origin, locked to an Origin Access Control.",
            "Block public bucket access so all reads go through the edge.",
            "Set cache headers on the objects so the hit ratio actually lands.",
        ),
        evidence={"s3_egress_cost": round(egress, 2), "data_transfer_gb": usage.data_transfer_gb},
    )


@rule
def s3_versioning_without_lifecycle(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: S3Usage | None = ctx.usage("S3")
    svc = ctx.cost("S3")
    if not usage or not svc or not usage.versioning_enabled:
        return
    storage_cost = ctx.line_amount("S3", "storage")
    if storage_cost <= 0.01:
        return
    yield Recommendation(
        id="s3.noncurrent_versions",
        service="S3",
        category=Category.WASTE,
        title="Expire non-current object versions",
        rationale="Versioning is on. Without a non-current expiry rule every overwrite keeps its "
        "predecessor at full storage price, indefinitely.",
        monthly_savings=storage_cost * 0.15,
        effort=Effort.LOW,
        risk=Risk.MEDIUM,
        confidence=0.6,
        steps=(
            "Use S3 Storage Lens to measure how much of the bucket is non-current versions.",
            "Add a NoncurrentVersionExpiration rule (30-90 days depending on recovery policy).",
            "Transition non-current versions to Glacier where a longer window is required.",
        ),
        evidence={"versioning_enabled": True},
    )


# ---------------------------------------------------------------------------
# Lambda
# ---------------------------------------------------------------------------


@rule
def lambda_memory_rightsizing(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: LambdaUsage | None = ctx.usage("LAMBDA")
    svc = ctx.cost("LAMBDA")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "lambda:rightsize_memory"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    yield Recommendation(
        id="lambda.memory",
        service="LAMBDA",
        category=Category.RIGHTSIZING,
        title=lever.label,
        rationale=f"Peak memory is {usage.peak_memory_used_mb} MB against {usage.memory_mb} MB "
        f"allocated ({usage.memory_headroom_pct:.0f}% unused). Lambda bills GB-seconds, so unused "
        "memory is billed on every invocation. Note that lowering memory also lowers CPU share.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.MEDIUM,
        confidence=0.75,
        steps=(
            "Run AWS Lambda Power Tuning to find the cost/latency optimum, not just the floor.",
            "Change the memory setting on an alias and shift 10% of traffic to it.",
            "Watch p99 duration - a smaller CPU share can raise duration enough to cancel the saving.",
        ),
        evidence={
            "current_memory_mb": usage.memory_mb,
            "peak_memory_used_mb": usage.peak_memory_used_mb,
            "headroom_pct": usage.memory_headroom_pct,
        },
    )


@rule
def lambda_graviton(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: LambdaUsage | None = ctx.usage("LAMBDA")
    svc = ctx.cost("LAMBDA")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "lambda:graviton"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    yield Recommendation(
        id="lambda.graviton",
        service="LAMBDA",
        category=Category.ARCHITECTURE,
        title="Switch Lambda functions to arm64",
        rationale="arm64 is 20% cheaper per GB-second and typically equal or faster. For Python, "
        "Node and Java it is usually a one-line configuration change.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.85,
        steps=(
            "Check that every layer and native dependency publishes an arm64 build.",
            "Set Architectures: [arm64] in the function configuration.",
            "Deploy behind an alias and compare duration before shifting all traffic.",
        ),
        evidence={"current_arch": usage.architecture, "target_arch": "arm64"},
    )


@rule
def lambda_provisioned_concurrency(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: LambdaUsage | None = ctx.usage("LAMBDA")
    svc = ctx.cost("LAMBDA")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "lambda:schedule_provisioned"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    yield Recommendation(
        id="lambda.provisioned",
        service="LAMBDA",
        category=Category.SCHEDULING,
        title="Scale provisioned concurrency on a schedule",
        rationale=f"{usage.provisioned_concurrency} units are held warm around the clock. "
        "Provisioned concurrency bills continuously whether or not it is invoked.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.MEDIUM,
        risk=Risk.MEDIUM,
        confidence=0.75,
        steps=(
            "Register the function alias as an Application Auto Scaling target.",
            "Add scheduled actions that scale to zero outside traffic hours.",
            "Alarm on cold-start latency so the floor can be tuned back up if needed.",
        ),
        evidence={"provisioned_concurrency": usage.provisioned_concurrency},
    )


# ---------------------------------------------------------------------------
# RDS
# ---------------------------------------------------------------------------


@rule
def rds_commitment(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc or usage.pricing_model != "ON_DEMAND":
        return
    instance_cost = ctx.line_amount("RDS", "instance")
    if instance_cost <= 0.01:
        return

    for term_key, effort, risk, confidence in (
        ("RESERVED_1YR_NO_UPFRONT", Effort.LOW, Risk.LOW, 0.9),
        ("RESERVED_3YR_ALL_UPFRONT", Effort.MEDIUM, Risk.MEDIUM, 0.8),
    ):
        term = ctx.catalog.rds_term(term_key)
        savings = instance_cost * (1 - float(term["multiplier"]))
        if savings <= 0.01:
            continue
        yield Recommendation(
            id=f"rds.commitment.{term_key.lower()}",
            service="RDS",
            category=Category.PURCHASING,
            title=f"Purchase RDS {term['label']}",
            rationale="Databases are the most predictable workload in most estates - they are the "
            "safest thing to commit to. Reserved Instances apply automatically to matching usage.",
            monthly_savings=savings,
            effort=effort,
            risk=risk,
            confidence=confidence,
            steps=(
                "Confirm the engine and instance class are stable for the term.",
                f"Buy a {term['label']} RI matching the current class.",
                "Prefer size-flexible RIs so a future resize keeps the discount.",
            ),
            exclusive_group="rds:instance-term",
            evidence={
                "target_model": term_key,
                "discount_pct": round((1 - float(term["multiplier"])) * 100, 1),
                "addressable_spend": round(instance_cost, 2),
            },
        )


@rule
def rds_rightsizing(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc:
        return
    if usage.cpu_utilization_pct >= 40 or usage.connection_utilization_pct >= 50:
        return
    smaller = ctx.catalog.rds_smaller_instance(usage.instance_type)
    if not smaller:
        return

    az = 2.0 if usage.multi_az else 1.0
    multiplier = float(ctx.catalog.rds_term(usage.pricing_model)["multiplier"])
    savings = (
        ctx.catalog.rds_hourly(usage.instance_type, usage.engine, usage.region)
        - ctx.catalog.rds_hourly(smaller, usage.engine, usage.region)
    ) * multiplier * az * usage.hours_per_month
    if savings <= 0.01:
        return

    yield Recommendation(
        id="rds.rightsize",
        service="RDS",
        category=Category.RIGHTSIZING,
        title=f"Downsize {usage.instance_type} to {smaller}",
        rationale=f"CPU averages {usage.cpu_utilization_pct:.0f}% and connections are at "
        f"{usage.connection_utilization_pct:.0f}% of the pool. The instance is provisioned for a "
        "load it is not seeing.",
        monthly_savings=savings,
        effort=Effort.MEDIUM,
        risk=Risk.MEDIUM,
        confidence=0.75,
        steps=(
            "Check Performance Insights for memory pressure and buffer-cache hit ratio, not just CPU.",
            "Test the smaller class against a replica under production-like load.",
            "Resize during a maintenance window; Multi-AZ makes this a failover, not an outage.",
        ),
        exclusive_group="rds:instance-shape",
        evidence={
            "current_type": usage.instance_type,
            "target_type": smaller,
            "cpu_utilization_pct": usage.cpu_utilization_pct,
        },
    )


@rule
def rds_graviton(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc:
        return
    lever = next((lv for lv in svc.levers if lv.key == "rds:graviton"), None)
    if not lever or lever.monthly_savings <= 0.01:
        return
    target = ctx.catalog.rds_graviton_equivalent(usage.instance_type)
    yield Recommendation(
        id="rds.graviton",
        service="RDS",
        category=Category.ARCHITECTURE,
        title=f"Move RDS to Graviton ({target})",
        rationale="RDS Graviton classes are cheaper per hour and generally faster for the same "
        "shape. The engine handles the architecture change - your application sees nothing.",
        monthly_savings=lever.monthly_savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.85,
        steps=(
            "Confirm your engine version supports the Graviton class.",
            "Modify the instance class during a maintenance window.",
            "For Multi-AZ this is a failover of a few seconds.",
        ),
        exclusive_group="rds:instance-shape",
        evidence={"current_type": usage.instance_type, "target_type": target},
    )


@rule
def rds_multi_az_nonprod(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc or not usage.multi_az or usage.environment not in NON_PROD:
        return
    instance_cost = ctx.line_amount("RDS", "instance")
    storage_cost = ctx.line_amount("RDS", "storage")
    savings = (instance_cost + storage_cost) / 2
    if savings <= 0.01:
        return
    yield Recommendation(
        id="rds.single_az",
        service="RDS",
        category=Category.WASTE,
        title="Drop Multi-AZ on non-production databases",
        rationale=f"This database is tagged '{usage.environment}' but pays the Multi-AZ premium, "
        "which doubles both instance and storage cost. Automated backups still protect the data.",
        monthly_savings=savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.9,
        steps=(
            "Confirm no disaster-recovery requirement applies to this environment.",
            "Modify the instance to Single-AZ (this is an online change).",
            "Keep automated backups and point-in-time recovery enabled.",
        ),
        evidence={"environment": usage.environment, "multi_az": True},
    )


@rule
def rds_production_needs_multi_az(ctx: RuleContext) -> Iterable[Recommendation]:
    """A reliability finding, not a saving - reported at $0 so it never inflates the total."""
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc or usage.multi_az or usage.environment != "production":
        return
    if svc.monthly_cost < 30:
        return
    instance_cost = ctx.line_amount("RDS", "instance")
    yield Recommendation(
        id="rds.reliability",
        service="RDS",
        category=Category.RELIABILITY,
        title="Production database has no Multi-AZ failover",
        rationale=f"This is a production database running Single-AZ. An AZ failure means a restore "
        f"from backup, not a failover. Enabling Multi-AZ would add roughly "
        f"${instance_cost + ctx.line_amount('RDS', 'storage'):,.2f}/month.",
        monthly_savings=0.0,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.9,
        steps=(
            "Decide whether the RTO for this database tolerates a restore-from-backup.",
            "If not, enable Multi-AZ and budget for the premium.",
            "If the environment tag is wrong, correct it so cost reports stay accurate.",
        ),
        evidence={"cost_to_fix": round(instance_cost + ctx.line_amount("RDS", "storage"), 2)},
    )


@rule
def rds_schedule_nonprod(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    svc = ctx.cost("RDS")
    if not usage or not svc or usage.environment not in NON_PROD:
        return
    if usage.hours_per_month <= BUSINESS_HOURS_PER_MONTH:
        return
    instance_cost = ctx.line_amount("RDS", "instance")
    reclaimable = usage.hours_per_month - BUSINESS_HOURS_PER_MONTH
    savings = instance_cost * (reclaimable / usage.hours_per_month)
    if savings <= 0.01:
        return
    yield Recommendation(
        id="rds.schedule",
        service="RDS",
        category=Category.SCHEDULING,
        title="Stop non-production RDS outside business hours",
        rationale=f"A '{usage.environment}' database running {usage.hours_per_month:g} h/month. "
        "RDS instances can be stopped for up to 7 days at a time; storage still bills, compute does not.",
        monthly_savings=savings,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.85,
        steps=(
            "Automate stop/start with EventBridge Scheduler (RDS auto-restarts after 7 days).",
            "Alternatively migrate to Aurora Serverless v2, which scales to a low floor.",
            "Warn the team - the first query after a start is slow while the cache warms.",
        ),
        evidence={"current_hours": usage.hours_per_month, "target_hours": BUSINESS_HOURS_PER_MONTH},
    )


@rule
def rds_backup_retention(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: RDSUsage | None = ctx.usage("RDS")
    backup_cost = ctx.line_amount("RDS", "backups")
    if not usage or backup_cost <= 0.01 or usage.backup_retention_days <= 14:
        return
    target_days = 14
    savings = backup_cost * (1 - target_days / usage.backup_retention_days)
    if savings <= 0.01:
        return
    yield Recommendation(
        id="rds.backups",
        service="RDS",
        category=Category.STORAGE,
        title=f"Reduce backup retention from {usage.backup_retention_days} to {target_days} days",
        rationale="Backup storage beyond the size of the database is billed. Most teams set a long "
        "retention window once and never revisit whether compliance actually requires it.",
        monthly_savings=savings,
        effort=Effort.LOW,
        risk=Risk.MEDIUM,
        confidence=0.7,
        steps=(
            "Confirm the retention requirement with whoever owns the compliance policy.",
            "Take periodic manual snapshots for long-term holds instead of extending retention.",
            "Reduce the automated backup window to the confirmed figure.",
        ),
        evidence={
            "current_days": usage.backup_retention_days,
            "target_days": target_days,
            "backup_cost": round(backup_cost, 2),
        },
    )


# ---------------------------------------------------------------------------
# ELB
# ---------------------------------------------------------------------------


@rule
def elb_idle(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: ELBUsage | None = ctx.usage("ELB")
    svc = ctx.cost("ELB")
    if not usage or not svc or svc.monthly_cost <= 0:
        return
    if usage.target_count > 0 and usage.lcu_per_hour >= 0.1:
        return
    yield Recommendation(
        id="elb.idle",
        service="ELB",
        category=Category.WASTE,
        title="Delete idle load balancers",
        rationale=f"{usage.target_count} healthy target(s) and {usage.lcu_per_hour:g} capacity "
        "units/hour. The hourly charge applies at zero traffic, so an idle load balancer is a "
        "fixed monthly fee for nothing.",
        monthly_savings=svc.monthly_cost,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.9,
        steps=(
            "Confirm no DNS record or service discovery entry still points at it.",
            "Check access logs for any traffic in the last 30 days.",
            "Delete the load balancer and its unused target groups.",
        ),
        exclusive_group="elb:footprint",
        evidence={"target_count": usage.target_count, "lcu_per_hour": usage.lcu_per_hour},
    )


@rule
def elb_modernize_and_consolidate(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: ELBUsage | None = ctx.usage("ELB")
    svc = ctx.cost("ELB")
    if not usage or not svc:
        return
    for lever in svc.levers:
        if lever.monthly_savings <= 0.01:
            continue
        if lever.key == "elb:clb_to_alb":
            yield Recommendation(
                id="elb.clb_to_alb",
                service="ELB",
                category=Category.ARCHITECTURE,
                title="Replace Classic Load Balancers with ALBs",
                rationale="CLB is the previous generation: a higher hourly rate, per-GB data "
                "processing charges, and none of the host/path routing that lets one ALB serve "
                "many services.",
                monthly_savings=lever.monthly_savings,
                effort=Effort.MEDIUM,
                risk=Risk.MEDIUM,
                confidence=0.8,
                steps=(
                    "Use the AWS-provided CLB-to-ALB copy utility to clone listeners and targets.",
                    "Shift traffic with a weighted Route 53 record.",
                    "Delete the CLB once the weighted record has been at 100% for a week.",
                ),
                exclusive_group="elb:footprint",
                evidence={"current_type": usage.lb_type},
            )
        elif lever.key == "elb:consolidate":
            yield Recommendation(
                id="elb.consolidate",
                service="ELB",
                category=Category.ARCHITECTURE,
                title=f"Consolidate {usage.lb_count} lightly-loaded load balancers",
                rationale=f"{usage.lb_count} load balancers each averaging "
                f"{usage.lcu_per_hour:g} capacity units/hour. Most of that bill is the per-LB "
                "hourly charge, not traffic.",
                monthly_savings=lever.monthly_savings,
                effort=Effort.MEDIUM,
                risk=Risk.MEDIUM,
                confidence=0.75,
                steps=(
                    "Map each service to a hostname or path prefix.",
                    "Create one ALB with host-based routing rules and a shared certificate (SNI).",
                    "Migrate one service at a time behind weighted DNS.",
                ),
                exclusive_group="elb:footprint",
                evidence={"lb_count": usage.lb_count, "lcu_per_hour": usage.lcu_per_hour},
            )


# ---------------------------------------------------------------------------
# CloudFront
# ---------------------------------------------------------------------------


@rule
def cloudfront_levers(ctx: RuleContext) -> Iterable[Recommendation]:
    usage: CloudFrontUsage | None = ctx.usage("CLOUDFRONT")
    svc = ctx.cost("CLOUDFRONT")
    if not usage or not svc:
        return

    specs = {
        "cloudfront:cache_hit_ratio": (
            "cloudfront.cache",
            Category.ARCHITECTURE,
            f"Raise cache hit ratio from {usage.cache_hit_ratio_pct:g}% to 95%",
            f"{100 - usage.cache_hit_ratio_pct:g}% of requests miss the cache and become billed "
            "origin fetches. Cache efficiency is a cost lever, not just a latency one.",
            Effort.MEDIUM,
            Risk.LOW,
            0.75,
            (
                "Check the CacheHitRate metric per distribution and per popular path.",
                "Strip cache-busting query strings and unnecessary headers from the cache key.",
                "Raise TTLs on immutable assets and use content-hashed filenames.",
            ),
        ),
        "cloudfront:price_class": (
            "cloudfront.price_class",
            Category.NETWORKING,
            "Restrict the distribution to PriceClass_100",
            "Edge locations in APAC and South America carry the highest per-GB rates. If your "
            "audience is North America and Europe, those edges add cost without reducing latency "
            "for anyone real.",
            Effort.LOW,
            Risk.MEDIUM,
            0.7,
            (
                "Check the viewer geography report before changing anything.",
                "Set the distribution price class to PriceClass_100.",
                "Watch origin latency for any remaining users outside the covered regions.",
            ),
        ),
        "cloudfront:compression": (
            "cloudfront.compression",
            Category.NETWORKING,
            "Enable automatic compression",
            "Compression is off. Text assets typically shrink 60-80% with Brotli, and CloudFront "
            "bills on bytes delivered.",
            Effort.LOW,
            Risk.LOW,
            0.85,
            (
                "Set Compress: true on the cache behaviour.",
                "Confirm the origin does not already send Content-Encoding.",
                "Verify with `curl -H 'Accept-Encoding: br' -I` against an edge.",
            ),
        ),
    }

    for lever in svc.levers:
        spec = specs.get(lever.key)
        if not spec or lever.monthly_savings <= 0.01:
            continue
        rec_id, category, title, rationale, effort, risk, confidence, steps = spec
        yield Recommendation(
            id=rec_id,
            service="CLOUDFRONT",
            category=category,
            title=title,
            rationale=rationale,
            monthly_savings=lever.monthly_savings,
            effort=effort,
            risk=risk,
            confidence=confidence,
            steps=steps,
            evidence={
                "cache_hit_ratio_pct": usage.cache_hit_ratio_pct,
                "price_class": usage.price_class,
                "compression_enabled": usage.compression_enabled,
            },
        )


# ---------------------------------------------------------------------------
# Cross-service
# ---------------------------------------------------------------------------


@rule
def region_placement(ctx: RuleContext) -> Iterable[Recommendation]:
    """A premium region with no stated latency or residency reason is spend for nothing."""
    total = ctx.report.total_monthly_cost
    if total <= 0:
        return
    current = ctx.catalog.region(ctx.profile.region)
    if current.compute <= 1.02:
        return

    cheapest = min(
        (r for r in ctx.catalog.regions().values()),
        key=lambda r: (r.compute + r.storage) / 2,
    )
    ratio = ((current.compute + current.storage) / 2) / ((cheapest.compute + cheapest.storage) / 2)
    savings = total * (1 - 1 / ratio)
    if savings <= 1.0:
        return

    yield Recommendation(
        id="global.region",
        service="GLOBAL",
        category=Category.ARCHITECTURE,
        title=f"Evaluate {cheapest.label} for latency-tolerant workloads",
        rationale=f"{current.label} lists roughly {int((ratio - 1) * 100)}% above {cheapest.label} "
        "for equivalent resources. Batch jobs, CI runners and archival storage rarely need to sit "
        "beside your users.",
        monthly_savings=savings,
        effort=Effort.HIGH,
        risk=Risk.HIGH,
        confidence=0.5,
        steps=(
            "Separate latency-sensitive from latency-tolerant workloads.",
            "Check data-residency obligations before moving anything.",
            "Model cross-region data transfer - it can erase the saving on chatty workloads.",
        ),
        evidence={
            "current_region": current.code,
            "target_region": cheapest.code,
            "premium_pct": round((ratio - 1) * 100, 1),
        },
    )


@rule
def tagging_and_governance(ctx: RuleContext) -> Iterable[Recommendation]:
    """A governance finding reported at $0 - it enables savings rather than being one."""
    total = ctx.report.total_monthly_cost
    if total < 100:
        return
    yield Recommendation(
        id="global.governance",
        service="GLOBAL",
        category=Category.RELIABILITY,
        title="Put cost allocation tags and a budget alarm in place",
        rationale=f"At ${total:,.2f}/month (${total * 12:,.2f}/year) this estate is large enough "
        "that untagged spend becomes unattributable. Tagging is what turns a future version of "
        "this report into per-team accountability.",
        monthly_savings=0.0,
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.9,
        steps=(
            "Define a minimal tag schema: Owner, Environment, CostCenter, Service.",
            "Activate them as cost allocation tags in Billing, then enforce with an SCP or Config rule.",
            "Create AWS Budgets with alerts at 80% and 100% of the monthly forecast.",
        ),
        evidence={"total_monthly_cost": round(total, 2)},
    )
