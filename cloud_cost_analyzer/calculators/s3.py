"""S3 monthly cost, with graduated storage tiers and per-class request rates."""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import S3Usage

# Classes ranked cheapest-storage-last; used to size tiering opportunities.
_ARCHIVE_TARGETS = ("STANDARD_IA", "GLACIER_IR", "GLACIER_FLEXIBLE", "DEEP_ARCHIVE")


def calculate(usage: S3Usage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    storage_amount, blended_rate = catalog.s3_storage_cost(
        usage.storage_gb, usage.storage_class, usage.region
    )
    rates = catalog.s3_request_rates(usage.storage_class, usage.region)

    line_items = [
        CostLineItem(
            key="storage",
            label="Storage",
            amount=storage_amount,
            quantity=usage.storage_gb,
            unit="GB-month",
            unit_price=blended_rate,
            note=catalog.s3_class(usage.storage_class)["label"],
        ),
        CostLineItem(
            key="put_requests",
            label="PUT / POST / LIST requests",
            amount=usage.put_requests / 1000 * rates["put_per_1k"],
            quantity=usage.put_requests,
            unit="requests",
            unit_price=rates["put_per_1k"] / 1000,
        ),
        CostLineItem(
            key="get_requests",
            label="GET / SELECT requests",
            amount=usage.get_requests / 1000 * rates["get_per_1k"],
            quantity=usage.get_requests,
            unit="requests",
            unit_price=rates["get_per_1k"] / 1000,
        ),
    ]

    if rates["monitoring_per_1k_obj"] > 0 and usage.object_count > 0:
        line_items.append(
            CostLineItem(
                key="monitoring",
                label="Intelligent-Tiering monitoring",
                amount=usage.object_count / 1000 * rates["monitoring_per_1k_obj"],
                quantity=usage.object_count,
                unit="objects",
                unit_price=rates["monitoring_per_1k_obj"] / 1000,
                note="Charged per object regardless of size",
            )
        )

    if rates["retrieval_gb"] > 0 and usage.data_transfer_gb > 0:
        line_items.append(
            CostLineItem(
                key="retrieval",
                label="Data retrieval",
                amount=usage.data_transfer_gb * rates["retrieval_gb"],
                quantity=usage.data_transfer_gb,
                unit="GB",
                unit_price=rates["retrieval_gb"],
                note=f"{usage.storage_class} charges per GB retrieved",
            )
        )

    egress_amount, egress_rate = catalog.internet_egress_cost(usage.data_transfer_gb, usage.region)
    free_gb = min(usage.data_transfer_gb, catalog.transfer_rates(usage.region)["internet_out_free_gb"])
    line_items.append(
        CostLineItem(
            key="data_transfer",
            label="Data transfer out",
            amount=egress_amount,
            quantity=max(0.0, usage.data_transfer_gb - free_gb),
            unit="GB",
            unit_price=egress_rate,
            note=f"First {free_gb:,.0f} GB/month free to internet",
        )
    )

    levers: list[SavingsLever] = []
    cold_gb = usage.cold_gb

    if cold_gb > 0:
        current_cold_cost, _ = catalog.s3_storage_cost(cold_gb, usage.storage_class, usage.region)
        for target in _ARCHIVE_TARGETS:
            if target == usage.storage_class:
                continue
            target_cost, _ = catalog.s3_storage_cost(cold_gb, target, usage.region)
            delta = current_cold_cost - target_cost
            if delta > 0.01:
                spec = catalog.s3_class(target)
                levers.append(
                    SavingsLever(
                        key=f"s3:tier:{target}",
                        label=f"Lifecycle {cold_gb:,.0f} GB of cold data to {spec['label']}",
                        monthly_savings=delta,
                        detail=f"{spec['min_days']}-day minimum storage duration applies",
                    )
                )

    if usage.storage_class == "STANDARD" and usage.object_count > 0:
        it_cost, _ = catalog.s3_storage_cost(usage.storage_gb, "INTELLIGENT_TIERING", usage.region)
        monitoring = usage.object_count / 1000 * catalog.s3_request_rates("INTELLIGENT_TIERING", usage.region)["monitoring_per_1k_obj"]
        # Intelligent-Tiering settles to roughly IA rates for the cold share.
        ia_cost, _ = catalog.s3_storage_cost(cold_gb, "STANDARD_IA", usage.region)
        hot_cost, _ = catalog.s3_storage_cost(usage.storage_gb - cold_gb, "STANDARD", usage.region)
        projected = ia_cost + hot_cost + monitoring
        delta = storage_amount - projected
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="s3:intelligent_tiering",
                    label="Enable Intelligent-Tiering (no lifecycle rules needed)",
                    monthly_savings=delta,
                    detail=f"Monitoring costs ${monitoring:,.2f}/mo for {usage.object_count:,} objects",
                )
            )

    if usage.incomplete_multipart_gb > 0:
        waste, _ = catalog.s3_storage_cost(usage.incomplete_multipart_gb, usage.storage_class, usage.region)
        levers.append(
            SavingsLever(
                key="s3:abort_multipart",
                label=f"Abort {usage.incomplete_multipart_gb:,.0f} GB of incomplete multipart uploads",
                monthly_savings=waste,
                detail="Invisible in the console but fully billed",
            )
        )

    if egress_amount > 0:
        levers.append(
            SavingsLever(
                key="s3:cloudfront_egress",
                label="Serve public objects through CloudFront",
                monthly_savings=egress_amount * 0.4,
                detail="Origin-to-CloudFront transfer is free; edge egress is cheaper than S3 egress",
            )
        )

    return ServiceCost(
        service="S3",
        display_name="Amazon S3",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model="ON_DEMAND",
        levers=tuple(levers),
        metadata={
            "storage_class": usage.storage_class,
            "storage_gb": usage.storage_gb,
            "cold_gb": cold_gb,
            "cold_data_pct": usage.cold_data_pct,
            "object_count": usage.object_count,
            "avg_object_kb": round(usage.storage_gb * 1_048_576 / usage.object_count, 1)
            if usage.object_count
            else 0.0,
            "versioning_enabled": usage.versioning_enabled,
            "data_transfer_gb": usage.data_transfer_gb,
            "egress_cost": round(egress_amount, 2),
        },
    )
