"""Lambda monthly cost.

Note the free-tier handling: the value of the free tier is reported as
``free_tier_credit`` on the result, *not* as a line item. A credit is not a cost,
and mixing the two is what made the old breakdown chart fail to sum to its total.
"""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import LambdaUsage

# Round a memory target up to the nearest configurable step.
_MEMORY_STEPS = (128, 256, 512, 1024, 1536, 2048, 3008, 4096, 6144, 8192, 10240)


def _gb_seconds(memory_mb: int, duration_ms: float, requests: float) -> float:
    return (memory_mb / 1024) * (duration_ms / 1000) * requests


def _snap_memory(target_mb: float) -> int:
    for step in _MEMORY_STEPS:
        if step >= target_mb:
            return step
    return _MEMORY_STEPS[-1]


def calculate(usage: LambdaUsage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    rates = catalog.lambda_rates(usage.architecture, usage.region)
    free = catalog.lambda_free_tier()

    gb_seconds = _gb_seconds(usage.memory_mb, usage.avg_duration_ms, usage.requests_per_month)
    billable_requests = max(0.0, usage.requests_per_month - free["requests"])
    billable_gb_seconds = max(0.0, gb_seconds - free["gb_seconds"])

    request_cost = billable_requests / 1_000_000 * rates["request_per_million"]
    duration_cost = billable_gb_seconds * rates["gb_second"]

    line_items = [
        CostLineItem(
            key="requests",
            label="Requests",
            amount=request_cost,
            quantity=billable_requests,
            unit="requests",
            unit_price=rates["request_per_million"] / 1_000_000,
            note=f"First {free['requests']:,.0f} requests free",
        ),
        CostLineItem(
            key="duration",
            label="Duration (GB-seconds)",
            amount=duration_cost,
            quantity=billable_gb_seconds,
            unit="GB-seconds",
            unit_price=rates["gb_second"],
            note=f"First {free['gb_seconds']:,.0f} GB-s free",
        ),
    ]

    if usage.provisioned_concurrency > 0 and usage.provisioned_hours > 0:
        pc_rates = catalog.lambda_provisioned_rates(usage.region)
        pc_gb_seconds = (
            (usage.memory_mb / 1024) * usage.provisioned_concurrency * usage.provisioned_hours * 3600
        )
        line_items.append(
            CostLineItem(
                key="provisioned_concurrency",
                label="Provisioned concurrency",
                amount=pc_gb_seconds * pc_rates["gb_second"],
                quantity=pc_gb_seconds,
                unit="GB-seconds",
                unit_price=pc_rates["gb_second"],
                note=f"{usage.provisioned_concurrency} concurrency x {usage.provisioned_hours:g} h",
            )
        )

    free_tier_credit = (
        min(usage.requests_per_month, free["requests"]) / 1_000_000 * rates["request_per_million"]
        + min(gb_seconds, free["gb_seconds"]) * rates["gb_second"]
    )

    current_total = sum(i.amount for i in line_items)
    levers: list[SavingsLever] = []

    # Memory rightsizing: keep ~25% headroom over observed peak.
    if usage.peak_memory_used_mb > 0:
        target = _snap_memory(usage.peak_memory_used_mb * 1.25)
        if target < usage.memory_mb:
            new_gb_s = _gb_seconds(target, usage.avg_duration_ms, usage.requests_per_month)
            new_cost = max(0.0, new_gb_s - free["gb_seconds"]) * rates["gb_second"]
            delta = duration_cost - new_cost
            if delta > 0.01:
                levers.append(
                    SavingsLever(
                        key="lambda:rightsize_memory",
                        label=f"Reduce memory from {usage.memory_mb} MB to {target} MB",
                        monthly_savings=delta,
                        detail=f"Peak observed usage is {usage.peak_memory_used_mb} MB "
                        f"({usage.memory_headroom_pct:.0f}% headroom)",
                    )
                )

    if usage.architecture == "x86_64":
        arm_rates = catalog.lambda_rates("arm64", usage.region)
        arm_cost = billable_gb_seconds * arm_rates["gb_second"]
        delta = duration_cost - arm_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="lambda:graviton",
                    label="Switch runtime to arm64 (Graviton2)",
                    monthly_savings=delta,
                    detail="20% cheaper per GB-second; a one-line change for interpreted runtimes",
                )
            )

    if usage.provisioned_concurrency > 0 and usage.provisioned_hours >= 700:
        pc_item = next((i for i in line_items if i.key == "provisioned_concurrency"), None)
        if pc_item:
            levers.append(
                SavingsLever(
                    key="lambda:schedule_provisioned",
                    label="Schedule provisioned concurrency to business hours",
                    monthly_savings=pc_item.amount * 0.65,
                    detail="Application Auto Scaling can scale it to zero outside peak windows",
                )
            )

    return ServiceCost(
        service="LAMBDA",
        display_name="AWS Lambda",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model="ON_DEMAND",
        levers=tuple(levers),
        free_tier_credit=free_tier_credit,
        metadata={
            "architecture": usage.architecture,
            "memory_mb": usage.memory_mb,
            "peak_memory_used_mb": usage.peak_memory_used_mb,
            "memory_headroom_pct": usage.memory_headroom_pct,
            "avg_duration_ms": usage.avg_duration_ms,
            "requests_per_month": usage.requests_per_month,
            "gb_seconds": round(gb_seconds, 2),
            "billable_gb_seconds": round(billable_gb_seconds, 2),
            "provisioned_concurrency": usage.provisioned_concurrency,
            "cost_per_million_invocations": round(current_total / (usage.requests_per_month / 1_000_000), 4)
            if usage.requests_per_month
            else 0.0,
        },
    )
