"""Optimize: the full recommendation set with filters and a roadmap."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui import components as ui

TIMEFRAMES = (
    ("This week", "Low", theme.STATUS["good"]),
    ("This month", "Medium", theme.STATUS["warning"]),
    ("This quarter", "High", theme.STATUS["serious"]),
)


def render(analysis: Analysis) -> None:
    plan = analysis.plan
    recs = list(plan.recommendations)

    if not recs:
        ui.empty_state(
            "No findings",
            "The optimizer found nothing worth changing at this configuration. Try a heavier "
            "workload profile, or lower a utilisation figure to see the rightsizing rules fire.",
            icon="✓",
        )
        return

    quick_total = plan.quick_win_monthly_savings
    gap = plan.headline_monthly_savings - plan.realizable_monthly_savings

    ui.kpi_row([
        ("Recoverable", ui.money(plan.realizable_monthly_savings, 0),
         f"{ui.money(plan.realizable_annual_savings, 0)} per year", theme.STATUS["good"]),
        ("Findings", str(len(recs)),
         f"across {len({r.service for r in recs})} services", theme.SERIES[0]),
        ("Quick wins", ui.money(quick_total, 0),
         f"{len(plan.quick_wins())} low-effort, low-risk", theme.STATUS["warning"]),
        ("Optimised floor", ui.money(analysis.optimized_monthly_cost, 0),
         f"down from {ui.money(analysis.total_monthly_cost, 0)}", theme.SERIES[6]),
    ])

    if gap > 0.5:
        ui.spacer(12)
        ui.note(
            f"The individual findings add up to **{ui.money(plan.headline_monthly_savings)}/month**, "
            f"but **{ui.money(plan.realizable_monthly_savings)}** is the figure to plan against. "
            f"The **{ui.money(gap)}** difference is two things. Some findings are alternatives to "
            "one another — you can buy a commitment *or* run on Spot, not both — so only the "
            "stronger one counts. The rest compound rather than add: moving an instance to Spot "
            "and also stopping it overnight both act on the same bill, so the second change saves "
            "a share of what the first one left behind.",
            "warning",
        )

    ui.spacer(14)

    # --- Filter row: one row above everything it scopes ---------------------
    with ui.card("Filters", "", theme.SERIES[0]):
        services = sorted({r.service for r in recs})
        categories = sorted({r.category.value for r in recs})
        # Multiselects get a full-width row of their own: with eight services and
        # eight categories, sharing a row with the sliders clips the chips.
        f1, f2 = st.columns(2)
        chosen_services = f1.multiselect("Service", services, default=services)
        chosen_categories = f2.multiselect("Category", categories, default=categories)
        f3, f4 = st.columns(2)
        max_effort = f3.select_slider("Max effort", ["Low", "Medium", "High"], value="High")
        max_risk = f4.select_slider("Max risk", ["Low", "Medium", "High"], value="High")
        show_advisory = st.checkbox(
            "Include advisory findings (no direct saving)", value=True,
            help="Reliability and governance findings are reported at $0 so they never inflate "
            "the savings total.",
        )

    effort_cap = {"Low": 0, "Medium": 1, "High": 2}[max_effort]
    risk_cap = {"Low": 0, "Medium": 1, "High": 2}[max_risk]
    filtered = [
        r for r in recs
        if r.service in chosen_services
        and r.category.value in chosen_categories
        and r.effort.rank <= effort_cap
        and r.risk.rank <= risk_cap
        and (show_advisory or r.monthly_savings > 0)
    ]

    ui.spacer(4)

    left, right = st.columns([1, 1])

    with left, ui.card("Savings by service", "", theme.SERIES[0]):
        by_service = plan.savings_by_service()
        positive = {k: v for k, v in by_service.items() if v > 0}
        if positive:
            ui.chart(
                charts.hbar(
                    list(positive),
                    list(positive.values()),
                    [theme.service_color(s) for s in positive],
                    height=max(140, 30 + len(positive) * 34),
                ),
                pd.DataFrame([
                    {"Service": k, "Monthly": v, "Annual": round(v * 12, 2),
                     "Current cost": analysis.report.cost_of(k)}
                    for k, v in positive.items()
                ]),
            )
        else:
            st.caption("No sized savings.")

    with right:
        with ui.card("Effort vs return", "Where the easy money is.", theme.STATUS["warning"]):
            buckets: dict[str, float] = {"Low": 0.0, "Medium": 0.0, "High": 0.0}
            counts: dict[str, int] = {"Low": 0, "Medium": 0, "High": 0}
            for rec in plan.selected():
                if rec.monthly_savings > 0:
                    buckets[rec.effort.value] += rec.monthly_savings
                    counts[rec.effort.value] += 1
            ui.chart(
                charts.hbar(
                    [f"{k} effort" for k in buckets],
                    list(buckets.values()),
                    [theme.EFFORT_COLORS[k] for k in buckets],
                    height=150,
                ),
                pd.DataFrame([
                    {"Effort": k, "Findings": counts[k], "Monthly saving": round(v, 2)}
                    for k, v in buckets.items()
                ]),
            )

    ui.spacer(4)

    # --- Roadmap -----------------------------------------------------------
    with ui.card(
        "Suggested sequence",
        "Grouped by how long each change realistically takes to land.",
        theme.SERIES[2],
    ):
        columns = st.columns(3)
        for column, (window, effort, color) in zip(columns, TIMEFRAMES):
            window_recs = [r for r in plan.selected() if r.effort.value == effort]
            total = sum(r.monthly_savings for r in window_recs)
            with column:
                st.markdown(
                    f'<div class="cl-eyebrow" style="color:{color}">{window}</div>'
                    f'<div style="font-size:20px;font-weight:700;color:{theme.INK};'
                    f'margin-bottom:2px">{ui.money(total, 0)}<span style="font-size:12px;'
                    f'color:{theme.INK_MUTED};font-weight:500">/mo</span></div>'
                    f'<div style="font-size:11.5px;color:{theme.INK_MUTED};margin-bottom:10px">'
                    f"{len(window_recs)} change(s)</div>",
                    unsafe_allow_html=True,
                )
                for rec in window_recs[:5]:
                    st.markdown(
                        f'<div style="font-size:12.5px;color:{theme.INK_SOFT};padding:6px 0;'
                        f'border-top:1px solid {theme.BORDER};line-height:1.5">'
                        f'<span style="color:{color};font-weight:600">'
                        f"{ui.money(rec.monthly_savings, 0)}</span> · {rec.title}</div>",
                        unsafe_allow_html=True,
                    )
                if not window_recs:
                    st.caption("Nothing queued in this window.")

    ui.spacer(4)

    # --- Full list ---------------------------------------------------------
    with ui.card(
        f"All findings ({len(filtered)} of {len(recs)})",
        "Expand any row for the implementation steps and the evidence behind it.",
        theme.SERIES[6],
    ):
        if not filtered:
            ui.note("No findings match the current filters.", "warning")
        else:
            for rec in filtered:
                ui.recommendation_card(rec)

        with st.expander("View all findings as a table"):
            st.dataframe(
                pd.DataFrame([
                    {
                        "#": r.priority,
                        "Service": r.service,
                        "Category": r.category.value,
                        "Recommendation": r.title,
                        "Monthly": r.monthly_savings,
                        "Annual": r.annual_savings,
                        "Effort": r.effort.value,
                        "Risk": r.risk.value,
                        "Confidence": r.confidence,
                        "Quick win": "Yes" if r.is_quick_win else "No",
                    }
                    for r in filtered
                ]),
                width="stretch",
                hide_index=True,
            )
