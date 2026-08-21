"""EC2 monthly cost."""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import EC2Usage


def calculate(usage: EC2Usage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    spec = catalog.ec2_spec(usage.instance_type)
    term = catalog.ec2_term(usage.pricing_model)

    on_demand_hourly = client.ec2_hourly(usage.instance_type, usage.region, usage.os)
    effective_hourly = on_demand_hourly * float(term["multiplier"])
    instance_hours = usage.hours_per_month * usage.instance_count

    compute = CostLineItem(
        key="compute",
        label="Compute",
        amount=effective_hourly * instance_hours,
        quantity=instance_hours,
        unit="instance-hours",
        unit_price=effective_hourly,
        note=f"{usage.instance_count} x {usage.instance_type} @ {term['label']}",
    )

    line_items = [compute]

    # Windows licensing is folded into the hourly rate; surface it separately so
    # the breakdown shows how much of the bill is licence rather than compute.
    if usage.os.lower().startswith("win"):
        linux_hourly = catalog.ec2_spec(usage.instance_type).hourly * catalog.factor(usage.region, "compute")
        licence_hourly = max(0.0, on_demand_hourly - linux_hourly) * float(term["multiplier"])
        licence_amount = licence_hourly * instance_hours
        line_items = [
            CostLineItem(
                key="compute",
                label="Compute",
                amount=compute.amount - licence_amount,
                quantity=instance_hours,
                unit="instance-hours",
                unit_price=effective_hourly - licence_hourly,
                note=f"{usage.instance_count} x {usage.instance_type} @ {term['label']}",
            ),
            CostLineItem(
                key="windows_license",
                label="Windows licence",
                amount=licence_amount,
                quantity=instance_hours,
                unit="instance-hours",
                unit_price=licence_hourly,
                note=f"{spec.vcpu} vCPU licence uplift",
            ),
        ]

    baseline_monthly = on_demand_hourly * instance_hours
    levers: list[SavingsLever] = []

    for candidate in ("SAVINGS_PLAN_1YR", "RESERVED_3YR_ALL_UPFRONT", "SPOT"):
        candidate_term = catalog.ec2_term(candidate)
        candidate_cost = baseline_monthly * float(candidate_term["multiplier"])
        delta = sum(i.amount for i in line_items) - candidate_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key=f"term:{candidate}",
                    label=f"Move to {candidate_term['label']}",
                    monthly_savings=delta,
                    detail=f"{int((1 - float(candidate_term['multiplier'])) * 100)}% off on-demand list price",
                )
            )

    graviton = catalog.ec2_graviton_equivalent(usage.instance_type)
    if graviton:
        graviton_cost = (
            catalog.ec2_hourly(graviton, usage.region, usage.os)
            * float(term["multiplier"])
            * instance_hours
        )
        delta = sum(i.amount for i in line_items) - graviton_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key=f"graviton:{graviton}",
                    label=f"Migrate to Graviton ({graviton})",
                    monthly_savings=delta,
                    detail="Same vCPU/memory on arm64 at a lower hourly rate",
                )
            )

    return ServiceCost(
        service="EC2",
        display_name="Amazon EC2",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model=usage.pricing_model,
        levers=tuple(levers),
        metadata={
            "instance_type": usage.instance_type,
            "instance_count": usage.instance_count,
            "vcpu": spec.vcpu,
            "memory_gib": spec.memory_gib,
            "architecture": spec.arch,
            "family": spec.family,
            "generation": spec.generation,
            "burstable": spec.burstable,
            "os": usage.os,
            "environment": usage.environment,
            "hours_per_month": usage.hours_per_month,
            "duty_cycle_pct": round(usage.hours_per_month / 730 * 100, 1),
            "on_demand_equivalent": round(baseline_monthly, 2),
            "on_demand_hourly": round(on_demand_hourly, 6),
            "cpu_utilization_pct": usage.cpu_utilization_pct,
            "memory_utilization_pct": usage.memory_utilization_pct,
        },
    )
