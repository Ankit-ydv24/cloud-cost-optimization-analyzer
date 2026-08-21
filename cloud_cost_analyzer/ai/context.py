"""Turns an Analysis into the compact JSON payload a model reasons over.

Two goals: give the model every number it needs to be specific, and keep the
payload small enough to be cheap. Raw dataclass dumps do neither.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from cloud_cost_analyzer.core.engine import Analysis


def build_context(analysis: Analysis, max_recommendations: int = 14) -> dict[str, Any]:
    """A model-facing summary of the estate, its costs and its opportunities."""
    report = analysis.report
    plan = analysis.plan

    services = []
    for svc in report.ranked():
        if svc.monthly_cost <= 0 and not svc.levers:
            continue
        services.append(
            {
                "service": svc.service,
                "monthly_cost": svc.monthly_cost,
                "percent_of_total": report.share_of_total(svc.service),
                "pricing_model": svc.pricing_model,
                "top_line_item": (svc.top_cost_item().label if svc.top_cost_item() else None),
                "breakdown": svc.breakdown,
                "signals": _signals(svc.metadata),
            }
        )

    # Recommendations that lost their exclusive group are alternatives that were
    # not chosen. They stay in the payload for context, but flagged, so neither a
    # language model nor the built-in analyst can put two substitutes in the same
    # action plan and imply both are achievable.
    selected_ids = {r.id for r in plan.selected()}
    recommendations = [
        {
            "id": r.id,
            "service": r.service,
            "category": r.category.value,
            "title": r.title,
            "monthly_savings": round(r.monthly_savings, 2),
            "effort": r.effort.value,
            "risk": r.risk.value,
            "confidence": round(r.confidence, 2),
            "mutually_exclusive_with": r.exclusive_group,
            "selected": r.id in selected_ids,
        }
        for r in plan.top(max_recommendations)
    ]

    return {
        "region": report.region,
        "currency": report.currency,
        "totals": {
            "monthly_cost": analysis.total_monthly_cost,
            "annual_cost": analysis.total_annual_cost,
            "realizable_monthly_savings": analysis.realizable_monthly_savings,
            "realizable_annual_savings": analysis.realizable_annual_savings,
            "optimized_monthly_cost": analysis.optimized_monthly_cost,
            "savings_pct": analysis.savings_pct,
            "efficiency_score": analysis.efficiency_score,
            "free_tier_credit": report.total_free_tier_credit,
        },
        "services": services,
        "recommendations": recommendations,
        "savings_by_category": plan.savings_by_category(),
        "quick_wins": {
            "count": len(plan.quick_wins()),
            "monthly_savings": plan.quick_win_monthly_savings,
        },
        "notes": [
            "Only recommendations with selected=true belong in an action plan. A "
            "selected=false entry is an alternative that was passed over in favour of a "
            "stronger option in the same mutually_exclusive_with group.",
            "realizable_monthly_savings already accounts for mutually exclusive options and "
            "compounds changes to the same service. Never add the individual recommendation "
            "savings together - the sum will overstate what is achievable.",
            "Costs are AWS list prices and exclude enterprise discounts.",
        ],
    }


def _signals(metadata: dict[str, Any]) -> dict[str, Any]:
    """Pull the operational facts worth reasoning over out of service metadata."""
    interesting = (
        "instance_type",
        "instance_count",
        "environment",
        "duty_cycle_pct",
        "cpu_utilization_pct",
        "memory_utilization_pct",
        "utilization_pct",
        "volume_type",
        "storage_class",
        "cold_data_pct",
        "architecture",
        "memory_headroom_pct",
        "multi_az",
        "engine",
        "lb_type",
        "lcu_per_hour",
        "target_count",
        "cache_hit_ratio_pct",
        "avg_object_kb",
    )
    return {k: v for k, v in metadata.items() if k in interesting}


def context_fingerprint(context: dict[str, Any]) -> str:
    """Stable hash of the payload, used to cache AI responses across reruns."""
    blob = json.dumps(context, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
