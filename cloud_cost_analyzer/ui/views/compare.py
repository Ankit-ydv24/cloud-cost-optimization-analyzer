"""Compare: what-if scenarios and multi-region placement.

Both re-price the whole profile through the real engine, so a scenario number is
directly comparable with the baseline instead of being a percentage guess.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from cloud_cost_analyzer.analytics.regions import compare_regions
from cloud_cost_analyzer.analytics.scenarios import PRESET_SCENARIOS, run_presets, run_scenario
from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.core.pricing import load_catalog
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui import components as ui


def render(analysis: Analysis) -> None:
    if analysis.total_monthly_cost <= 0:
        ui.empty_state("Nothing to compare", "Add some usage first.", "○")
        return

    scenarios_tab, regions_tab = st.tabs(["What-if scenarios", "Region placement"])
    with scenarios_tab:
        _scenarios(analysis)
    with regions_tab:
        _regions(analysis)


def _scenarios(analysis: Analysis) -> None:
    with ui.card(
        "Scenario library",
        "Each one re-prices your exact profile with a different set of choices.",
        theme.SERIES[0],
    ):
        keys = list(PRESET_SCENARIOS)
        chosen = st.multiselect(
            "Compare against baseline",
            keys,
            default=keys,
            format_func=lambda k: PRESET_SCENARIOS[k]["label"],
        )

    if not chosen:
        ui.note("Select at least one scenario to compare.", "warning")
    else:
        with st.spinner("Re-pricing scenarios..."):
            comparison = run_presets(analysis, chosen)

        ui.spacer(14)

        with ui.card("Monthly cost by scenario", "Baseline shown first for reference.", theme.SERIES[0]):
            labels = ["Baseline"] + [r.name for r in comparison.results]
            values = [analysis.total_monthly_cost] + [r.monthly_cost for r in comparison.results]
            colors = [theme.INK_FAINT] + [
                theme.STATUS["good"] if r.savings > 0 else theme.STATUS["critical"]
                for r in comparison.results
            ]
            ui.chart(
                charts.hbar(labels, values, colors, money=True, label_suffix="/mo"),
                pd.DataFrame([
                    {
                        "Scenario": r.name,
                        "Monthly": r.monthly_cost,
                        "Annual": r.annual_cost,
                        "vs baseline": r.savings,
                        "Change %": r.savings_pct,
                        "Efficiency": r.analysis.efficiency_score,
                    }
                    for r in comparison.results
                ]),
            )

        ui.spacer(4)

        cols = st.columns(min(len(comparison.results), 4) or 1)
        for column, result in zip(cols * 3, comparison.results):
            with column:
                good = result.savings > 0
                color = theme.STATUS["good"] if good else theme.STATUS["critical"]
                verb = "saves" if good else "costs"
                ui.kpi(
                    result.name,
                    ui.money(result.monthly_cost, 0),
                    f"{verb} {ui.money(abs(result.savings), 0)}/mo "
                    f"({abs(result.savings_pct):.1f}%)",
                    color,
                )
                st.caption(result.description)

        ui.spacer(14)

        with ui.card("Per-service comparison", "", theme.SERIES[6]):
            st.dataframe(
                pd.DataFrame(comparison.as_rows()),
                width="stretch",
                hide_index=True,
            )

        best = comparison.best()
        if best:
            ui.spacer(10)
            ui.note(
                f"**{best.name}** is the strongest option in this set: "
                f"{ui.money(best.monthly_cost, 0)}/month, saving "
                f"**{ui.money(best.savings, 0)}/month** ({best.savings_pct:.1f}%) against the "
                f"baseline — {ui.money(best.savings * 12, 0)} over a year.",
                "good",
            )

    ui.spacer(18)
    _custom_scenario(analysis)


def _custom_scenario(analysis: Analysis) -> None:
    catalog = load_catalog()
    base = analysis.profile.usages

    with ui.card(
        "Build your own scenario",
        "Override the choices you are actually weighing up, then price it.",
        theme.SERIES[2],
    ):
        name = st.text_input("Scenario name", value="My scenario")

        c1, c2, c3 = st.columns(3)
        ec2_terms = list(catalog.ec2_terms())
        ec2_types = catalog.ec2_instance_types()
        with c1:
            st.markdown('<div class="cl-eyebrow">Compute</div>', unsafe_allow_html=True)
            ec2_type = st.selectbox("EC2 instance", ec2_types,
                                    ec2_types.index(base["EC2"].instance_type), key="sc_ec2_type")
            ec2_term = st.selectbox("EC2 purchase option", ec2_terms,
                                    ec2_terms.index(base["EC2"].pricing_model),
                                    format_func=lambda t: catalog.ec2_terms()[t]["label"],
                                    key="sc_ec2_term")
            ec2_hours = st.slider("EC2 hours/month", 0, 730,
                                  int(base["EC2"].hours_per_month), key="sc_ec2_hours")
        with c2:
            st.markdown('<div class="cl-eyebrow">Database</div>', unsafe_allow_html=True)
            db_types = catalog.rds_instance_types()
            rds_terms = list(catalog.rds_terms())
            rds_type = st.selectbox("RDS class", db_types,
                                    db_types.index(base["RDS"].instance_type), key="sc_rds_type")
            rds_term = st.selectbox("RDS purchase option", rds_terms,
                                    rds_terms.index(base["RDS"].pricing_model),
                                    format_func=lambda t: catalog.rds_terms()[t]["label"],
                                    key="sc_rds_term")
            rds_az = st.toggle("RDS Multi-AZ", value=bool(base["RDS"].multi_az), key="sc_rds_az")
        with c3:
            st.markdown('<div class="cl-eyebrow">Storage</div>', unsafe_allow_html=True)
            vol_types = catalog.ebs_volume_types()
            s3_classes = catalog.s3_storage_classes()
            ebs_type = st.selectbox("EBS volume type", vol_types,
                                    vol_types.index(base["EBS"].volume_type), key="sc_ebs")
            s3_class = st.selectbox("S3 storage class", s3_classes,
                                    s3_classes.index(base["S3"].storage_class), key="sc_s3")
            lam_arch = st.radio("Lambda architecture", ["x86_64", "arm64"],
                                ["x86_64", "arm64"].index(base["LAMBDA"].architecture),
                                horizontal=True, key="sc_arch")

    overrides = {
        "EC2": {"instance_type": ec2_type, "pricing_model": ec2_term,
                "hours_per_month": float(ec2_hours)},
        "RDS": {"instance_type": rds_type, "pricing_model": rds_term, "multi_az": bool(rds_az)},
        "EBS": {"volume_type": ebs_type},
        "S3": {"storage_class": s3_class},
        "LAMBDA": {"architecture": lam_arch},
    }

    result = run_scenario(analysis, overrides, name=name or "My scenario")
    good = result.savings > 0
    color = theme.STATUS["good"] if good else theme.STATUS["critical"] if result.savings < 0 else theme.INK_MUTED

    ui.spacer(14)
    ui.kpi_row([
        ("Baseline", ui.money(analysis.total_monthly_cost, 0),
         analysis.profile.name, theme.INK_FAINT),
        (result.name, ui.money(result.monthly_cost, 0),
         f"{'saves' if good else 'costs'} {ui.money(abs(result.savings), 0)}/mo"
         if abs(result.savings) > 0.005 else "identical to baseline", color),
        ("Annual difference", ui.money(abs(result.savings) * 12, 0),
         "less per year" if good else "more per year", color),
        ("Efficiency", f"{result.analysis.efficiency_score}",
         f"baseline {analysis.efficiency_score}", theme.SERIES[6]),
    ])

    ui.spacer(14)
    with ui.card("Where the difference lands", "", theme.SERIES[2]):
        services = [s.service for s in analysis.report.ranked()]
        scenario_costs = result.cost_by_service()
        ui.chart(
            charts.grouped_bars(
                services,
                [
                    ("Baseline", [analysis.report.cost_of(s) for s in services], theme.INK_FAINT),
                    (result.name, [scenario_costs.get(s, 0.0) for s in services], theme.SERIES[0]),
                ],
            ),
            pd.DataFrame([
                {
                    "Service": s,
                    "Baseline": analysis.report.cost_of(s),
                    result.name: scenario_costs.get(s, 0.0),
                    "Difference": round(scenario_costs.get(s, 0.0) - analysis.report.cost_of(s), 2),
                }
                for s in services
            ]),
        )


def _regions(analysis: Analysis) -> None:
    catalog = load_catalog()
    all_regions = list(catalog.regions())

    with ui.card(
        "Regions to compare",
        "Your whole profile is re-priced in each one — storage, compute and transfer premiums "
        "differ, so the answer depends on your mix.",
        theme.SERIES[0],
    ):
        chosen = st.multiselect(
            "Regions",
            all_regions,
            default=all_regions[:8],
            format_func=lambda c: f"{catalog.region(c).label} · {c}",
        )

    if not chosen:
        ui.note("Select at least one region.", "warning")
        return

    with st.spinner("Re-pricing across regions..."):
        comparison = compare_regions(analysis, chosen)

    current = comparison.current
    cheapest = comparison.cheapest
    greenest = comparison.greenest

    ui.spacer(14)
    ui.kpi_row([
        ("Current region", catalog.region(comparison.current_region).label,
         ui.money(current.monthly_cost, 0) + "/mo" if current else "", theme.SERIES[0]),
        ("Cheapest", cheapest.label if cheapest else "-",
         ui.money(cheapest.monthly_cost, 0) + "/mo" if cheapest else "", theme.STATUS["good"]),
        ("Max monthly saving", ui.money(max(0.0, comparison.max_savings), 0),
         ui.money(max(0.0, comparison.max_savings) * 12, 0) + " per year", theme.STATUS["good"]),
        ("Lowest carbon", greenest.label if greenest else "-",
         f"{greenest.carbon_intensity:.2f} gCO2e/kWh" if greenest else "", theme.SERIES[5]),
    ])

    ui.spacer(14)

    with ui.card(
        "Monthly cost by region",
        "Your current region is highlighted.",
        theme.SERIES[0],
    ):
        ui.chart(
            charts.hbar(
                [r.label for r in comparison.results],
                [r.monthly_cost for r in comparison.results],
                [theme.SERIES[0] if r.is_current else theme.INK_FAINT for r in comparison.results],
                height=max(160, 30 + len(comparison.results) * 32),
            ),
            pd.DataFrame(comparison.as_rows()),
        )
        st.caption(
            "The blue bar is your current region. Cost differences reflect published regional "
            "list prices; they do not include cross-region data transfer for a migration."
        )

    if cheapest and current and cheapest.code != current.code and cheapest.delta_vs_current > 0:
        ui.spacer(10)
        ui.note(
            f"**{cheapest.label}** would price this same estate at "
            f"**{ui.money(cheapest.monthly_cost, 0)}/month** — "
            f"{ui.money(cheapest.delta_vs_current, 0)}/month less than "
            f"{current.label} ({ui.money(cheapest.delta_vs_current * 12, 0)}/year). "
            "Weigh that against user latency, data residency obligations and the one-off cost of "
            "moving data between regions.",
            "good",
        )
    elif current and cheapest and cheapest.code == current.code:
        ui.spacer(10)
        ui.note(
            "You are already in the cheapest region in this comparison for your particular "
            "resource mix.",
            "good",
        )
