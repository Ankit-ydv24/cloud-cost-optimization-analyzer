"""Elastic Load Balancing monthly cost.

ALB/NLB bill an hourly rate plus capacity units; CLB bills an hourly rate plus
data processed. The old implementation charged $0.008/hr for an ALB - roughly a
third of the real $0.0225/hr list price.
"""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import ELBUsage


def calculate(usage: ELBUsage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    rates = catalog.elb_rates(usage.lb_type, usage.region)
    count = usage.lb_count
    total_hours = usage.hours_per_month * count

    line_items = [
        CostLineItem(
            key="hourly",
            label="Load balancer hours",
            amount=rates["hourly"] * total_hours,
            quantity=total_hours,
            unit="LB-hours",
            unit_price=rates["hourly"],
            note=f"{count} x {rates['label']}",
        )
    ]

    if rates["lcu_hour"] > 0:
        lcu_hours = usage.lcu_per_hour * total_hours
        line_items.append(
            CostLineItem(
                key="capacity_units",
                label=f"{rates['unit']} hours",
                amount=rates["lcu_hour"] * lcu_hours,
                quantity=lcu_hours,
                unit=f"{rates['unit']}-hours",
                unit_price=rates["lcu_hour"],
                note=f"{usage.lcu_per_hour:g} {rates['unit']}/hour average",
            )
        )

    if rates["gb_processed"] > 0 and usage.processed_gb > 0:
        line_items.append(
            CostLineItem(
                key="data_processed",
                label="Data processed",
                amount=rates["gb_processed"] * usage.processed_gb * count,
                quantity=usage.processed_gb * count,
                unit="GB",
                unit_price=rates["gb_processed"],
            )
        )

    current_total = sum(i.amount for i in line_items)
    levers: list[SavingsLever] = []

    if usage.lb_type == "CLB":
        alb_rates = catalog.elb_rates("ALB", usage.region)
        # A CLB's GB-processed maps to roughly 1 LCU per GB/hour of throughput.
        alb_cost = alb_rates["hourly"] * total_hours + alb_rates["lcu_hour"] * max(
            usage.lcu_per_hour, 1.0
        ) * total_hours
        delta = current_total - alb_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="elb:clb_to_alb",
                    label="Replace Classic Load Balancer with an ALB",
                    monthly_savings=delta,
                    detail="ALB also unlocks host/path routing and native WAF integration",
                )
            )

    if usage.target_count == 0 or usage.lcu_per_hour < 0.1:
        levers.append(
            SavingsLever(
                key="elb:delete_idle",
                label="Delete idle load balancers",
                monthly_savings=current_total,
                detail=f"{usage.target_count} healthy targets, {usage.lcu_per_hour:g} {rates['unit']}/hr "
                "- the hourly charge applies even at zero traffic",
            )
        )
    elif count > 1 and usage.lcu_per_hour < 1.0:
        # Consolidating N under-used ALBs behind host-based rules removes the
        # per-LB hourly charge for all but one.
        levers.append(
            SavingsLever(
                key="elb:consolidate",
                label=f"Consolidate {count} lightly-loaded load balancers behind one ALB",
                monthly_savings=rates["hourly"] * usage.hours_per_month * (count - 1),
                detail="Host-based routing rules replace one load balancer per service",
            )
        )

    return ServiceCost(
        service="ELB",
        display_name="Elastic Load Balancing",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model="ON_DEMAND",
        levers=tuple(levers),
        metadata={
            "lb_type": usage.lb_type,
            "lb_label": rates["label"],
            "lb_count": count,
            "capacity_unit": rates["unit"],
            "lcu_per_hour": usage.lcu_per_hour,
            "target_count": usage.target_count,
            "hours_per_month": usage.hours_per_month,
            "fixed_cost_share_pct": round(line_items[0].amount / current_total * 100, 1)
            if current_total
            else 0.0,
        },
    )
