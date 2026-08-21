"""EBS monthly cost.

Unlike the naive version this replaces, every volume type carries its own
$/GB-month rate, gp3 bills IOPS and throughput only above its included baseline,
io2 uses its graduated IOPS tiers, and snapshots are billed.
"""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import EBSUsage


def _volume_cost(
    catalog, volume_type: str, size_gb: float, iops: int, throughput_mbps: int, region: str
) -> float:
    """Monthly cost of a single volume of the given shape."""
    rates = catalog.ebs_rates(volume_type, region)
    total = size_gb * rates["gb_month"]
    if volume_type == "io2":
        total += catalog.ebs_io2_iops_cost(iops, region)
    else:
        billable_iops = max(0.0, iops - rates["included_iops"])
        total += billable_iops * rates["iops_month"]
    billable_tp = max(0.0, throughput_mbps - rates["included_throughput_mbps"])
    total += billable_tp * rates["throughput_month"]
    return total


def calculate(usage: EBSUsage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    rates = catalog.ebs_rates(usage.volume_type, usage.region)
    count = usage.volume_count
    total_gb = usage.size_gb * count

    line_items = [
        CostLineItem(
            key="storage",
            label="Provisioned storage",
            amount=total_gb * rates["gb_month"],
            quantity=total_gb,
            unit="GB-month",
            unit_price=rates["gb_month"],
            note=f"{count} x {usage.size_gb:g} GB {usage.volume_type}",
        )
    ]

    if usage.volume_type == "io2":
        iops_amount = catalog.ebs_io2_iops_cost(usage.iops, usage.region) * count
        billable_iops = float(usage.iops)
    else:
        billable_iops = max(0.0, usage.iops - rates["included_iops"])
        iops_amount = billable_iops * rates["iops_month"] * count

    if iops_amount > 0:
        line_items.append(
            CostLineItem(
                key="iops",
                label="Provisioned IOPS",
                amount=iops_amount,
                quantity=billable_iops * count,
                unit="IOPS-month",
                unit_price=iops_amount / (billable_iops * count) if billable_iops else 0.0,
                note=f"{int(rates['included_iops'])} IOPS included per volume",
            )
        )

    billable_tp = max(0.0, usage.throughput_mbps - rates["included_throughput_mbps"])
    if billable_tp > 0 and rates["throughput_month"] > 0:
        line_items.append(
            CostLineItem(
                key="throughput",
                label="Provisioned throughput",
                amount=billable_tp * rates["throughput_month"] * count,
                quantity=billable_tp * count,
                unit="MB/s-month",
                unit_price=rates["throughput_month"],
                note=f"{int(rates['included_throughput_mbps'])} MB/s included per volume",
            )
        )

    if usage.snapshot_gb > 0:
        snapshot_rate = catalog.ebs_snapshot_rate(usage.region)
        line_items.append(
            CostLineItem(
                key="snapshots",
                label="Snapshots",
                amount=usage.snapshot_gb * snapshot_rate,
                quantity=usage.snapshot_gb,
                unit="GB-month",
                unit_price=snapshot_rate,
                note="Incremental snapshot storage",
            )
        )

    current_total = sum(i.amount for i in line_items)
    levers: list[SavingsLever] = []

    if usage.volume_type in ("gp2", "io1", "io2"):
        gp3_iops = max(3000, min(int(usage.iops), int(catalog.ebs_rates("gp3", usage.region)["max_iops"])))
        gp3_cost = _volume_cost(catalog, "gp3", usage.size_gb, gp3_iops, usage.throughput_mbps, usage.region) * count
        storage_side = current_total - (usage.snapshot_gb * catalog.ebs_snapshot_rate(usage.region))
        delta = storage_side - gp3_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="ebs:migrate_gp3",
                    label=f"Migrate {usage.volume_type} to gp3",
                    monthly_savings=delta,
                    detail="gp3 decouples IOPS from capacity and includes 3,000 IOPS / 125 MB/s",
                )
            )

    unused_gb = max(0.0, usage.size_gb - usage.used_gb) * count
    if unused_gb > 0:
        levers.append(
            SavingsLever(
                key="ebs:rightsize_capacity",
                label=f"Reclaim {unused_gb:,.0f} GB of unused capacity",
                monthly_savings=unused_gb * rates["gb_month"],
                detail=f"Volumes are {usage.utilization_pct:.0f}% full",
            )
        )

    return ServiceCost(
        service="EBS",
        display_name="Amazon EBS",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model="ON_DEMAND",
        levers=tuple(levers),
        metadata={
            "volume_type": usage.volume_type,
            "volume_count": count,
            "size_gb": usage.size_gb,
            "total_gb": total_gb,
            "used_gb": usage.used_gb,
            "utilization_pct": usage.utilization_pct,
            "iops": usage.iops,
            "throughput_mbps": usage.throughput_mbps,
            "attached": usage.attached,
            "snapshot_gb": usage.snapshot_gb,
            "included_iops": rates["included_iops"],
        },
    )
