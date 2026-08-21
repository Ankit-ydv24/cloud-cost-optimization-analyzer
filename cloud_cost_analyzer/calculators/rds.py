"""RDS monthly cost: instance hours, storage, provisioned IOPS and backups."""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import RDSUsage


def calculate(usage: RDSUsage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    spec = catalog.rds_spec(usage.instance_type)
    engine = catalog.rds_engine(usage.engine)
    term = catalog.rds_term(usage.pricing_model)

    az_factor = 2.0 if usage.multi_az else 1.0
    on_demand_hourly = client.rds_hourly(usage.instance_type, usage.engine, usage.region)
    effective_hourly = on_demand_hourly * float(term["multiplier"]) * az_factor

    storage_rates = catalog.rds_storage_rates(usage.storage_type, usage.region)
    storage_gb = usage.storage_gb * az_factor

    line_items = [
        CostLineItem(
            key="instance",
            label="Instance hours",
            amount=effective_hourly * usage.hours_per_month,
            quantity=usage.hours_per_month,
            unit="hours",
            unit_price=effective_hourly,
            note=f"{usage.instance_type} / {engine['label']}"
            + (" / Multi-AZ" if usage.multi_az else " / Single-AZ"),
        ),
        CostLineItem(
            key="storage",
            label="Database storage",
            amount=storage_gb * storage_rates["gb_month"],
            quantity=storage_gb,
            unit="GB-month",
            unit_price=storage_rates["gb_month"],
            note=f"{usage.storage_type}" + (" (mirrored for Multi-AZ)" if usage.multi_az else ""),
        ),
    ]

    billable_iops = max(0.0, usage.provisioned_iops - storage_rates["included_iops"])
    if billable_iops > 0 and storage_rates["iops_month"] > 0:
        line_items.append(
            CostLineItem(
                key="iops",
                label="Provisioned IOPS",
                amount=billable_iops * storage_rates["iops_month"] * az_factor,
                quantity=billable_iops * az_factor,
                unit="IOPS-month",
                unit_price=storage_rates["iops_month"],
            )
        )

    # Backup storage equal to the DB size is free; only the excess is billed.
    backup_gb = max(0.0, usage.storage_gb * (usage.backup_retention_days / 30.0) - usage.storage_gb)
    if backup_gb > 0:
        backup_rate = catalog.rds_backup_rate(usage.region)
        line_items.append(
            CostLineItem(
                key="backups",
                label="Backup storage",
                amount=backup_gb * backup_rate,
                quantity=backup_gb,
                unit="GB-month",
                unit_price=backup_rate,
                note=f"{usage.backup_retention_days}-day retention; first {usage.storage_gb:g} GB free",
            )
        )

    instance_amount = line_items[0].amount
    levers: list[SavingsLever] = []

    for candidate in ("RESERVED_1YR_NO_UPFRONT", "RESERVED_3YR_ALL_UPFRONT"):
        candidate_term = catalog.rds_term(candidate)
        candidate_cost = (
            on_demand_hourly * float(candidate_term["multiplier"]) * az_factor * usage.hours_per_month
        )
        delta = instance_amount - candidate_cost
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key=f"rds:term:{candidate}",
                    label=f"Purchase {candidate_term['label']}",
                    monthly_savings=delta,
                    detail=f"{int((1 - float(candidate_term['multiplier'])) * 100)}% off on-demand",
                )
            )

    graviton = catalog.rds_graviton_equivalent(usage.instance_type)
    if graviton:
        graviton_hourly = catalog.rds_hourly(graviton, usage.engine, usage.region)
        delta = instance_amount - (
            graviton_hourly * float(term["multiplier"]) * az_factor * usage.hours_per_month
        )
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="rds:graviton",
                    label=f"Move to Graviton ({graviton})",
                    monthly_savings=delta,
                    detail="Supported in-place via a modify-instance maintenance window",
                )
            )

    if usage.multi_az and usage.environment != "production":
        levers.append(
            SavingsLever(
                key="rds:single_az_nonprod",
                label="Drop Multi-AZ on this non-production database",
                monthly_savings=instance_amount / 2,
                detail=f"Environment is tagged '{usage.environment}'",
            )
        )

    if engine["licensed"]:
        mysql_hourly = catalog.rds_hourly(usage.instance_type, "PostgreSQL", usage.region)
        delta = instance_amount - (
            mysql_hourly * float(term["multiplier"]) * az_factor * usage.hours_per_month
        )
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="rds:engine_migration",
                    label=f"Migrate {engine['label']} to PostgreSQL",
                    monthly_savings=delta,
                    detail="Removes commercial licence uplift; a multi-quarter project",
                )
            )

    return ServiceCost(
        service="RDS",
        display_name="Amazon RDS",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model=usage.pricing_model,
        levers=tuple(levers),
        metadata={
            "instance_type": usage.instance_type,
            "engine": usage.engine,
            "engine_label": engine["label"],
            "licensed_engine": engine["licensed"],
            "vcpu": spec.vcpu,
            "memory_gib": spec.memory_gib,
            "multi_az": usage.multi_az,
            "environment": usage.environment,
            "hours_per_month": usage.hours_per_month,
            "duty_cycle_pct": round(usage.hours_per_month / 730 * 100, 1),
            "storage_gb": usage.storage_gb,
            "storage_type": usage.storage_type,
            "backup_retention_days": usage.backup_retention_days,
            "cpu_utilization_pct": usage.cpu_utilization_pct,
            "connection_utilization_pct": usage.connection_utilization_pct,
            "on_demand_hourly": round(on_demand_hourly, 6),
        },
    )
