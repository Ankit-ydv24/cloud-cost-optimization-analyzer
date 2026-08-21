"""Services: per-service line items, drivers and operational signals."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui import components as ui

# Metadata keys worth showing, with a readable label and formatter.
SIGNAL_LABELS = {
    "instance_type": "Instance type",
    "instance_count": "Instance count",
    "vcpu": "vCPU",
    "memory_gib": "Memory (GiB)",
    "architecture": "Architecture",
    "os": "Operating system",
    "environment": "Environment",
    "duty_cycle_pct": "Duty cycle %",
    "cpu_utilization_pct": "Avg CPU %",
    "memory_utilization_pct": "Avg memory %",
    "volume_type": "Volume type",
    "volume_count": "Volume count",
    "total_gb": "Provisioned GB",
    "used_gb": "Used GB",
    "utilization_pct": "Capacity used %",
    "iops": "Provisioned IOPS",
    "attached": "Attached",
    "snapshot_gb": "Snapshot GB",
    "storage_class": "Storage class",
    "storage_gb": "Storage GB",
    "cold_gb": "Cold data GB",
    "object_count": "Objects",
    "avg_object_kb": "Avg object size (KB)",
    "versioning_enabled": "Versioning",
    "memory_mb": "Memory (MB)",
    "peak_memory_used_mb": "Peak memory (MB)",
    "memory_headroom_pct": "Memory headroom %",
    "avg_duration_ms": "Avg duration (ms)",
    "gb_seconds": "GB-seconds",
    "cost_per_million_invocations": "Cost / 1M invocations",
    "engine_label": "Engine",
    "multi_az": "Multi-AZ",
    "backup_retention_days": "Backup retention (days)",
    "lb_label": "Load balancer",
    "lb_count": "Count",
    "lcu_per_hour": "Capacity units / hour",
    "target_count": "Healthy targets",
    "fixed_cost_share_pct": "Fixed cost share %",
    "price_class_label": "Price class",
    "cache_hit_ratio_pct": "Cache hit ratio %",
    "origin_fetch_gb": "Origin fetches (GB)",
    "cost_per_gb_delivered": "Cost / GB delivered",
    "compression_enabled": "Compression",
}


def _fmt(value) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def render(analysis: Analysis) -> None:
    report = analysis.report
    ranked = report.ranked()

    if not any(s.monthly_cost > 0 for s in ranked):
        ui.empty_state("No priced services", "Increase usage on at least one service.", "○")
        return

    with ui.card(
        "Monthly cost by service",
        "Sorted by spend. Colour identifies the service and stays fixed across every chart.",
        theme.SERIES[0],
    ):
        billable = [s for s in ranked if s.monthly_cost > 0]
        ui.chart(
            charts.hbar(
                [s.service for s in billable],
                [s.monthly_cost for s in billable],
                [theme.service_color(s.service) for s in billable],
            ),
            pd.DataFrame([
                {
                    "Service": s.service,
                    "Name": s.display_name,
                    "Monthly": s.monthly_cost,
                    "Annual": s.annual_cost,
                    "Share %": report.share_of_total(s.service),
                    "Pricing model": s.pricing_model,
                }
                for s in ranked
            ]),
        )

    ui.spacer(4)

    names = [s.service for s in ranked]
    selected = st.selectbox(
        "Inspect a service",
        names,
        format_func=lambda n: f"{n} — {ui.money(report.cost_of(n))}/mo",
    )
    svc = report.get(selected)
    if svc is None:
        return

    accent = theme.service_color(svc.service)

    ui.kpi_row([
        ("Monthly", ui.money(svc.monthly_cost), svc.display_name, accent),
        ("Annual", ui.money(svc.annual_cost, 0), "At current usage", theme.SERIES[6]),
        (
            "Share of bill",
            f"{report.share_of_total(svc.service):.1f}%",
            f"of {ui.money(analysis.total_monthly_cost, 0)} total",
            theme.SERIES[2],
        ),
        (
            "Free tier credit",
            ui.money(svc.free_tier_credit),
            "Value absorbed by the free tier" if svc.free_tier_credit else "Not applicable",
            theme.STATUS["good"],
        ),
    ])

    ui.spacer(14)

    left, right = st.columns([1.25, 1])

    with left, ui.card(
        "Cost drivers",
        "Line items sum exactly to the service total.",
        accent,
    ):
        items = [i for i in svc.line_items if i.amount > 0]
        if items:
            ui.chart(
                charts.hbar(
                    [i.label for i in items],
                    [i.amount for i in items],
                    accent,
                    height=max(140, 30 + len(items) * 34),
                ),
                pd.DataFrame([
                    {
                        "Line item": i.label,
                        "Quantity": round(i.quantity, 2),
                        "Unit": i.unit,
                        "Unit price": round(i.unit_price, 6),
                        "Monthly": round(i.amount, 2),
                        "Note": i.note,
                    }
                    for i in svc.line_items
                ]),
                "View line items",
            )
            st.markdown(
                f'<div style="font-size:10px;font-weight:700;color:{theme.INK_FAINT};'
                f'text-transform:uppercase;letter-spacing:.1em;margin:6px 0 4px">'
                f"How each line is derived</div>",
                unsafe_allow_html=True,
            )
            ui.key_values(
                (i.label, i.basis or ui.money(i.amount))
                for i in items
                if i.basis
            )
        else:
            ui.note("This service has no billable usage at the current settings.", "good")

    with right:
        with ui.card("Operational signals", "The inputs the optimizer reasons over.", theme.SERIES[6]):
            signals = [
                (SIGNAL_LABELS[k], _fmt(v))
                for k, v in svc.metadata.items()
                if k in SIGNAL_LABELS
            ]
            if signals:
                ui.key_values(signals)
            else:
                st.caption("No additional signals recorded for this service.")

    ui.spacer(4)

    with ui.card(
        f"{svc.service} recommendations",
        "Every finding attributed to this service.",
        theme.STATUS["warning"],
    ):
        recs = analysis.plan.for_service(svc.service)
        if recs:
            for rec in recs:
                ui.recommendation_card(rec)
        else:
            ui.note(
                f"No findings for {svc.service} — it is already configured efficiently for this "
                "usage pattern.",
                "good",
            )
