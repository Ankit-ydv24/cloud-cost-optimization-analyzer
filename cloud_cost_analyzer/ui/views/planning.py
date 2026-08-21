"""Planning: forecast and budget on one screen, since they answer the same question."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.analytics.budget import analyze_budget, suggest_budget
from cloud_cost_analyzer.analytics.forecast import build_forecast, payback_month
from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui import components as ui

SCENARIO_COLORS = (theme.STATUS["critical"], theme.STATUS["warning"], theme.STATUS["good"])


def render(analysis: Analysis) -> None:
    if analysis.total_monthly_cost <= 0:
        ui.empty_state("Nothing to forecast", "Add some usage first.", "○")
        return

    _forecast(analysis)
    ui.spacer(18)
    _budget(analysis)


def _forecast(analysis: Analysis) -> None:
    with ui.card(
        "Forecast assumptions",
        "Savings ramp in over the adoption period rather than landing all at once.",
        theme.SERIES[0],
    ):
        c1, c2, c3 = st.columns(3)
        horizon = c1.select_slider("Horizon", [6, 12, 18, 24, 36], value=12,
                                   format_func=lambda m: f"{m} months")
        growth = c2.slider("Organic growth per month", 0.0, 15.0, 4.0, 0.5, format="%.1f%%",
                           help="Usage growth independent of any optimisation work.")
        ramp = c3.slider("Adoption ramp", 1, 12, 3, format="%d months",
                         help="How long until the full plan is in production.")

    forecast = build_forecast(analysis, periods=horizon, growth_rate_pct=growth, ramp_months=ramp)
    baseline, quick, optimized = forecast.scenarios

    ui.spacer(14)

    ui.kpi_row([
        (f"{horizon}-month baseline", ui.money(baseline.total, 0),
         "If nothing changes", theme.STATUS["critical"]),
        (f"{horizon}-month optimised", ui.money(optimized.total, 0),
         "Full plan, ramped in", theme.STATUS["good"]),
        ("Total avoided", ui.money(forecast.total_savings, 0),
         f"{forecast.savings_pct:.0f}% of the baseline", theme.SERIES[2]),
        ("Exit run-rate", ui.money(optimized.final_month, 0),
         f"month {horizon}, vs {ui.money(baseline.final_month, 0)} baseline", theme.SERIES[0]),
    ])

    ui.spacer(14)

    with ui.card(
        "Projected monthly cost",
        f"Three paths over {horizon} months at {growth:g}% organic growth.",
        theme.SERIES[0],
    ):
        ui.chart(
            charts.forecast_lines(
                forecast.months,
                [
                    (baseline.label, baseline.monthly_costs, SCENARIO_COLORS[0], True),
                    (quick.label, quick.monthly_costs, SCENARIO_COLORS[1], False),
                    (optimized.label, optimized.monthly_costs, SCENARIO_COLORS[2], False),
                ],
            ),
            pd.DataFrame(forecast.as_rows()),
        )
        st.caption(ui.md(" · ".join(f"**{s.label}** — {s.description}" for s in forecast.scenarios)))

    ui.spacer(4)

    c1, c2 = st.columns([1.5, 1])
    with c1:
        with ui.card("Cumulative savings", "Money not spent, running total.", theme.STATUS["good"]):
            ui.chart(
                charts.area_cumulative(forecast.months, forecast.cumulative_savings),
                pd.DataFrame({
                    "Month": forecast.months,
                    "Cumulative savings": [round(v, 2) for v in forecast.cumulative_savings],
                }),
            )
    with c2, ui.card("Payback", "When the effort pays for itself.", theme.SERIES[6]):
        effort_cost = st.number_input(
            "One-off implementation cost", 0.0, 10_000_000.0,
            float(round(analysis.realizable_monthly_savings * 2, -1) or 500.0), step=250.0,
            help="Engineering time, migration tooling, upfront commitment payments.",
        )
        month = payback_month(forecast, effort_cost)
        if month:
            ui.note(
                f"Break-even in **month {month}**. Over {horizon} months the plan returns "
                f"**{ui.money(forecast.total_savings - effort_cost, 0)}** net of that cost.",
                "good",
            )
        else:
            ui.note(
                f"Cumulative savings do not reach {ui.money(effort_cost, 0)} within "
                f"{horizon} months. Extend the horizon or start with the quick wins only.",
                "warning",
            )


def _budget(analysis: Analysis) -> None:
    suggested = suggest_budget(analysis)

    with ui.card(
        "Budget",
        "Set a monthly ceiling and see whether optimisation alone can hold it.",
        theme.SERIES[6],
    ):
        c1, c2 = st.columns([2, 1])
        budget = c1.number_input(
            "Monthly budget", min_value=0.0, value=float(suggested), step=max(10.0, suggested / 50),
            help="Defaults to the optimised run-rate plus a 10% buffer.",
        )
        c2.markdown(
            f'<div style="padding-top:28px;font-size:12px;color:{theme.INK_MUTED}">'
            f"Suggested: <b style='color:{theme.INK}'>{ui.money(suggested, 0)}</b><br>"
            f"Stretch target: <b style='color:{theme.INK}'>"
            f"{ui.money(suggest_budget(analysis, stretch=True), 0)}</b></div>",
            unsafe_allow_html=True,
        )

    result = analyze_budget(analysis, budget)
    color = theme.STATUS[result.state.status_token]

    ui.spacer(14)

    ui.kpi_row([
        ("Budget", ui.money(result.monthly_budget, 0), "per month", theme.SERIES[0]),
        ("Actual", ui.money(result.actual, 0),
         f"{result.utilization_pct:.1f}% of budget", color),
        ("Status", result.state.value,
         ui.money(result.variance, 0) + " over" if result.is_over
         else ui.money(result.headroom, 0) + " headroom", color),
        ("Annual impact", ui.money(result.annual_variance, 0),
         "Overspend at this run-rate" if result.is_over else "Within budget",
         color if result.is_over else theme.STATUS["good"]),
    ])

    ui.spacer(14)

    with ui.card("Spend against budget", "", color):
        ui.progress_bar(
            result.utilization_pct,
            color,
            f"{result.utilization_pct:.1f}% used — {ui.money(result.actual)} of "
            f"{ui.money(result.monthly_budget)}",
        )
        ui.spacer(10)
        ui.note(result.message(), result.state.status_token)

        if result.is_over and result.closure_plan:
            ui.spacer(12)
            st.markdown(
                '<div class="cl-eyebrow">Closing the gap — cheapest changes first</div>',
                unsafe_allow_html=True,
            )
            running = 0.0
            for rec in result.closure_plan:
                running += rec.monthly_savings
                closed = min(100.0, running / result.variance * 100) if result.variance else 100.0
                st.markdown(
                    f'<div style="display:flex;justify-content:space-between;gap:12px;'
                    f'padding:8px 0;border-bottom:1px solid {theme.BORDER};font-size:12.5px">'
                    f'<span style="color:{theme.INK_SOFT}">{rec.title} '
                    f'<span style="color:{theme.INK_FAINT}">({rec.effort.value} effort)</span></span>'
                    f'<span style="color:{theme.STATUS["good"]};font-weight:600;white-space:nowrap">'
                    f"{ui.money(rec.monthly_savings)} → {closed:.0f}% closed</span></div>",
                    unsafe_allow_html=True,
                )
            if result.can_close_with_optimization:
                ui.spacer(10)
                ui.note(
                    f"After these changes the estate lands at **{ui.money(result.projected_after_plan)}"
                    f"/month**, inside the {ui.money(result.monthly_budget, 0)} budget.",
                    "good",
                )

    ui.spacer(4)

    with ui.card(
        "Per-service variance",
        "Each service against its proportional share of the budget.",
        theme.SERIES[2],
    ):
        rows = [line for line in result.lines if line.actual > 0]
        if rows:
            ui.chart(
                charts.grouped_bars(
                    [line.service for line in rows],
                    [
                        ("Actual", [line.actual for line in rows], theme.SERIES[0]),
                        ("Proportional budget", [line.proportional_budget for line in rows],
                         theme.INK_FAINT),
                    ],
                ),
                pd.DataFrame([line.to_dict() for line in result.lines]),
            )
        else:
            st.caption("No billable services.")
