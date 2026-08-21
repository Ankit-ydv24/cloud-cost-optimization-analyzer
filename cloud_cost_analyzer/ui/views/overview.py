"""Overview: the one screen that answers "what does this cost and what can I get back?"."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui import components as ui


def render(analysis: Analysis) -> None:
    report = analysis.report
    plan = analysis.plan
    billable = [s for s in report.ranked() if s.monthly_cost > 0]

    if not billable:
        ui.empty_state(
            "Nothing to cost yet",
            "Every service is at zero usage. Pick a workload profile in the sidebar, or dial up "
            "a service to see where the money would go.",
            icon="○",
        )
        return

    quick_win_total = plan.quick_win_monthly_savings

    ui.kpi_row([
        (
            "Monthly cost",
            ui.money(analysis.total_monthly_cost, 0),
            f"{report.billable_service_count} billable services · {report.region}",
            theme.SERIES[0],
        ),
        (
            "Annual run-rate",
            ui.money(analysis.total_annual_cost, 0),
            "At current usage, no growth assumed",
            theme.SERIES[6],
        ),
        (
            "Recoverable",
            ui.money(analysis.realizable_monthly_savings, 0),
            f"{analysis.savings_pct:.0f}% per month · "
            f"{ui.money(analysis.realizable_annual_savings, 0)} per year",
            theme.STATUS["good"],
        ),
        (
            "Quick wins",
            ui.money(quick_win_total, 0),
            f"{len(plan.quick_wins())} low-effort, low-risk changes",
            theme.STATUS["warning"],
        ),
    ])

    ui.spacer(16)

    left, right = st.columns([1.15, 1])

    with left, ui.card(
        "Cost by service",
        f"{report.share_of_total(billable[0].service):.0f}% of spend sits in "
        f"{billable[0].service}." if billable else "",
        theme.SERIES[0],
    ):
        top7 = billable[:7]
        other = billable[7:]
        labels = [s.service for s in top7]
        values = [s.monthly_cost for s in top7]
        colors = [theme.service_color(s.service) for s in top7]
        if other:
            # A ninth hue is never generated - the tail folds into "Other".
            labels.append("Other")
            values.append(round(sum(s.monthly_cost for s in other), 2))
            colors.append(theme.INK_FAINT)

        fig = charts.donut(labels, values, colors)
        charts.center_label(fig, ui.money(analysis.total_monthly_cost, 0), "per month")
        ui.chart(
            fig,
            pd.DataFrame([
                {
                    "Service": s.service,
                    "Monthly": s.monthly_cost,
                    "Annual": s.annual_cost,
                    "Share %": report.share_of_total(s.service),
                    "Top driver": s.top_cost_item().label if s.top_cost_item() else "-",
                }
                for s in report.ranked()
            ]),
        )

    with right, ui.card(
        "Where the savings are",
        "Alternatives count once; changes to the same service compound rather than add.",
        theme.STATUS["good"],
    ):
        by_category = plan.savings_by_category()
        positive = {k: v for k, v in by_category.items() if v > 0}
        if positive:
            ui.chart(
                charts.hbar(
                    list(positive),
                    list(positive.values()),
                    [theme.category_color(c) for c in positive],
                    height=max(160, 30 + len(positive) * 34),
                ),
                pd.DataFrame(
                    [{"Category": k, "Monthly saving": v, "Annual saving": round(v * 12, 2)}
                     for k, v in positive.items()]
                ),
            )
        else:
            ui.note("No savings opportunities found at this configuration.", "good")

    ui.spacer(4)

    c1, c2 = st.columns([1.6, 1])

    with c1, ui.card(
        "From current spend to optimised floor",
        "Each step is a recommendation group; the floor is what remains after all of them.",
        theme.SERIES[6],
    ):
        savings_by_service = plan.savings_by_service()
        steps = sorted(
            ((k, v) for k, v in savings_by_service.items() if v > 0),
            key=lambda kv: kv[1],
            reverse=True,
        )[:6]
        labels = ["Current"] + [k for k, _ in steps] + ["Optimised"]
        values = [analysis.total_monthly_cost] + [-v for _, v in steps] + [0]
        measures = ["absolute"] + ["relative"] * len(steps) + ["total"]
        ui.chart(
            charts.waterfall(labels, values, measures),
            pd.DataFrame(
                [{"Step": "Current spend", "Effect": analysis.total_monthly_cost}]
                + [{"Step": f"{k} savings", "Effect": -v} for k, v in steps]
                + [{"Step": "Optimised floor", "Effect": analysis.optimized_monthly_cost}]
            ),
        )

    with c2, ui.card(
        "Efficiency score",
        "How close this estate is to its own optimised floor.",
        theme.STATUS[theme.score_status(analysis.efficiency_score)],
    ):
        st.plotly_chart(
            charts.gauge(analysis.efficiency_score),
            width="stretch",
            config=charts.CHART_CONFIG,
        )
        verdict = {
            "good": "Well run. Remaining savings are marginal.",
            "warning": "Reasonably run, with real wins still on the table.",
            "serious": "Significant recoverable spend. Worth a dedicated sprint.",
            "critical": "A large share of this bill is addressable without losing capacity.",
        }[theme.score_status(analysis.efficiency_score)]
        ui.note(
            f"{verdict} Optimised, this estate would cost "
            f"**{ui.money(analysis.optimized_monthly_cost, 0)}/month** instead of "
            f"**{ui.money(analysis.total_monthly_cost, 0)}**.",
            theme.score_status(analysis.efficiency_score),
        )

    ui.spacer(4)

    with ui.card(
        "Top opportunities",
        "Ranked by dollars, discounted for effort, risk and confidence.",
        theme.STATUS["warning"],
    ):
        top = [r for r in plan.top(5) if r.monthly_savings > 0]
        if top:
            for rec in top:
                ui.recommendation_card(rec)
            st.caption("The full list, with filters, is on the **Optimize** tab.")
        else:
            ui.note("No sized savings opportunities were found for this configuration.", "good")

    if analysis.errors:
        ui.spacer(8)
        st.warning("Some services could not be priced:\n\n" + "\n".join(f"- {e}" for e in analysis.errors))

    warnings = analysis.pricing_stats.get("warnings") or []
    if warnings:
        st.info("\n\n".join(warnings))
