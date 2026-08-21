"""CloudFront monthly cost: tiered egress, request charges and invalidations.

Cache hit ratio matters to the bill, not just to latency: every miss is an
origin fetch billed as regional data transfer. That cost is attributed here so
the cache-efficiency lever can be sized honestly.
"""

from __future__ import annotations

from cloud_cost_analyzer.core.cost_model import CostLineItem, SavingsLever, ServiceCost
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import CloudFrontUsage


def calculate(usage: CloudFrontUsage, client: PricingClient) -> ServiceCost:
    catalog = client.catalog
    free = catalog.cloudfront_free_tier()
    rates = catalog.cloudfront_request_rates(usage.price_class)

    billable_gb = max(0.0, usage.data_transfer_gb - free["data_transfer_gb"])
    transfer_amount, transfer_rate = catalog.cloudfront_transfer_cost(billable_gb, usage.price_class)

    billable_requests = max(0.0, usage.requests - free["requests"])
    https_requests = billable_requests * usage.https_pct / 100
    http_requests = billable_requests - https_requests
    request_amount = (
        https_requests / 10_000 * rates["https_per_10k"] + http_requests / 10_000 * rates["http_per_10k"]
    )

    line_items = [
        CostLineItem(
            key="data_transfer",
            label="Edge data transfer out",
            amount=transfer_amount,
            quantity=billable_gb,
            unit="GB",
            unit_price=transfer_rate,
            note=f"First {free['data_transfer_gb']:,.0f} GB/month free",
        ),
        CostLineItem(
            key="requests",
            label="HTTP/HTTPS requests",
            amount=request_amount,
            quantity=billable_requests,
            unit="requests",
            unit_price=(request_amount / billable_requests) if billable_requests else 0.0,
            note=f"First {free['requests']:,.0f} requests/month free; {usage.https_pct:g}% HTTPS",
        ),
    ]

    origin_gb = usage.origin_fetch_gb
    origin_amount, origin_rate = catalog.internet_egress_cost(origin_gb, usage.region)
    if origin_amount > 0:
        line_items.append(
            CostLineItem(
                key="origin_fetch",
                label="Origin fetches (cache misses)",
                amount=origin_amount,
                quantity=origin_gb,
                unit="GB",
                unit_price=origin_rate,
                note=f"{100 - usage.cache_hit_ratio_pct:g}% miss ratio",
            )
        )

    billable_paths = max(0.0, usage.invalidation_paths - rates["invalidation_free_paths"])
    if billable_paths > 0:
        line_items.append(
            CostLineItem(
                key="invalidations",
                label="Invalidation paths",
                amount=billable_paths * rates["invalidation_per_path"],
                quantity=billable_paths,
                unit="paths",
                unit_price=rates["invalidation_per_path"],
                note=f"First {rates['invalidation_free_paths']:,.0f} paths/month free",
            )
        )

    free_tier_credit = (
        catalog.cloudfront_transfer_cost(min(usage.data_transfer_gb, free["data_transfer_gb"]), usage.price_class)[0]
        + min(usage.requests, free["requests"]) / 10_000 * rates["https_per_10k"]
    )

    levers: list[SavingsLever] = []

    if usage.cache_hit_ratio_pct < 95 and origin_amount > 0:
        target_gb = usage.data_transfer_gb * 0.05
        improved_amount, _ = catalog.internet_egress_cost(target_gb, usage.region)
        delta = origin_amount - improved_amount
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="cloudfront:cache_hit_ratio",
                    label=f"Raise cache hit ratio from {usage.cache_hit_ratio_pct:g}% to 95%",
                    monthly_savings=delta,
                    detail="Longer TTLs, normalised query strings, and a cache policy that ignores "
                    "irrelevant headers",
                )
            )

    if usage.price_class == "PriceClass_All":
        cheaper_amount, _ = catalog.cloudfront_transfer_cost(billable_gb, "PriceClass_100")
        delta = transfer_amount - cheaper_amount
        if delta > 0.01:
            levers.append(
                SavingsLever(
                    key="cloudfront:price_class",
                    label="Restrict to PriceClass_100 (North America + Europe)",
                    monthly_savings=delta,
                    detail="Only if you have no meaningful APAC or South America audience",
                )
            )

    if not usage.compression_enabled:
        levers.append(
            SavingsLever(
                key="cloudfront:compression",
                label="Enable automatic Brotli/Gzip compression",
                monthly_savings=transfer_amount * 0.25,
                detail="Text assets typically shrink 60-80%; a single distribution setting",
            )
        )

    return ServiceCost(
        service="CLOUDFRONT",
        display_name="Amazon CloudFront",
        region=usage.region,
        line_items=tuple(line_items),
        pricing_model="ON_DEMAND",
        levers=tuple(levers),
        free_tier_credit=free_tier_credit,
        metadata={
            "price_class": usage.price_class,
            "price_class_label": catalog.cloudfront_price_class(usage.price_class)["label"],
            "data_transfer_gb": usage.data_transfer_gb,
            "billable_gb": billable_gb,
            "requests": usage.requests,
            "cache_hit_ratio_pct": usage.cache_hit_ratio_pct,
            "origin_fetch_gb": origin_gb,
            "compression_enabled": usage.compression_enabled,
            "cost_per_gb_delivered": round(
                sum(i.amount for i in line_items) / usage.data_transfer_gb, 4
            )
            if usage.data_transfer_gb
            else 0.0,
        },
    )
