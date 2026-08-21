"""Export: PDF, CSV, JSON, Markdown and the reusable usage profile."""

from __future__ import annotations

import streamlit as st

from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.reporting import exporters, pdf
from cloud_cost_analyzer.ui import components as ui
from cloud_cost_analyzer.ui import state, theme


def render(analysis: Analysis) -> None:
    report = state.ai_report()
    stamp = analysis.generated_at.replace(":", "").replace("-", "")[:13]
    slug = f"{analysis.report.region}-{stamp}"

    with ui.card(
        "Executive PDF",
        "A formatted report with the KPI summary, charts, the full recommendation list with "
        "implementation steps, and a methodology section.",
        theme.STATUS["critical"],
    ):
        c1, c2 = st.columns(2)
        company = c1.text_input("Organisation name", value="", placeholder="Acme Corporation")
        prepared_for = c2.text_input("Prepared for", value="", placeholder="Platform Engineering")

        include_ai = st.checkbox(
            "Include the analyst narrative",
            value=report is not None,
            disabled=report is None,
            help="Generate a report on the AI Report tab first to enable this.",
        )
        if report is None:
            st.caption(
                "No analyst narrative generated yet — the PDF will contain the quantitative "
                "analysis only. Visit the **AI Report** tab to add commentary."
            )

        if st.button("Build PDF", width="stretch"):
            with st.spinner("Rendering PDF..."):
                try:
                    payload = pdf.build_pdf(
                        analysis,
                        report if include_ai else None,
                        company=company.strip(),
                        prepared_for=prepared_for.strip(),
                    )
                    st.session_state["pdf_bytes"] = payload
                    st.session_state["pdf_name"] = f"aws-cost-report-{slug}.pdf"
                except Exception as exc:  # noqa: BLE001 - surface, do not crash the app
                    st.error(f"Could not render the PDF: {exc}")

        if st.session_state.get("pdf_bytes"):
            size_kb = len(st.session_state["pdf_bytes"]) / 1024
            st.download_button(
                f"Download PDF ({size_kb:,.0f} KB)",
                st.session_state["pdf_bytes"],
                file_name=st.session_state.get("pdf_name", f"aws-cost-report-{slug}.pdf"),
                mime="application/pdf",
                width="stretch",
            )

    ui.spacer(4)

    with ui.card(
        "Data exports",
        "Every export is generated from the same analysis, so a spreadsheet reconciles exactly "
        "with the dashboard.",
        theme.SERIES[2],
    ):
        c1, c2 = st.columns(2)

        with c1:
            st.markdown('<div class="cl-eyebrow">Spreadsheet</div>', unsafe_allow_html=True)
            dataset = st.selectbox(
                "Dataset",
                ["services", "line_items", "recommendations", "summary"],
                format_func=lambda d: {
                    "services": "Cost by service",
                    "line_items": "Every billable line item",
                    "recommendations": "Recommendations with steps",
                    "summary": "Headline metrics",
                }[d],
            )
            st.download_button(
                "Download CSV",
                exporters.to_csv(analysis, dataset),
                file_name=f"{dataset}-{slug}.csv",
                mime="text/csv",
                width="stretch",
            )
            st.download_button(
                "Download everything (ZIP)",
                exporters.to_csv_bundle(analysis, report),
                file_name=f"aws-cost-analysis-{slug}.zip",
                mime="application/zip",
                width="stretch",
                help="All four CSVs, the raw JSON, the usage profile and the analyst report.",
            )

        with c2:
            st.markdown('<div class="cl-eyebrow">Machine-readable</div>', unsafe_allow_html=True)
            st.download_button(
                "Download JSON",
                exporters.to_json(analysis, report),
                file_name=f"analysis-{slug}.json",
                mime="application/json",
                width="stretch",
                help="The complete analysis: costs, line items, recommendations and evidence.",
            )
            st.download_button(
                "Download Markdown",
                exporters.to_markdown(analysis, report),
                file_name=f"analysis-{slug}.md",
                mime="text/markdown",
                width="stretch",
                help="Paste straight into a pull request, wiki page or ticket.",
            )
            st.download_button(
                "Download usage profile",
                state.export_profile(analysis.profile),
                file_name=f"usage-profile-{analysis.profile.name.lower().replace(' ', '-')}.json",
                mime="application/json",
                width="stretch",
                help="Re-import this from the sidebar to restore these exact inputs.",
            )

    ui.spacer(4)

    with ui.card("What is in the analysis", "", theme.SERIES[0]):
        stats = analysis.pricing_stats
        ui.key_values([
            ("Region", analysis.report.region),
            ("Generated (UTC)", analysis.generated_at),
            ("Pricing mode", stats.get("mode", "offline")),
            ("Services priced", analysis.report.service_count),
            ("Billable line items", sum(len(s.line_items) for s in analysis.report.services)),
            ("Recommendations", len(analysis.plan.recommendations)),
            ("Monthly cost", ui.money(analysis.total_monthly_cost)),
            ("Realizable savings", ui.money(analysis.realizable_monthly_savings)),
            ("Efficiency score", f"{analysis.efficiency_score}/100"),
            ("Analyst narrative", "Included" if report else "Not generated"),
        ])

    ui.spacer(10)
    st.caption(
        "All figures are AWS public list prices for the selected region and are estimates for "
        "planning purposes. They do not reflect Enterprise Discount Programs, private pricing, "
        "existing commitments or account-level free-tier state, and are not a billing document."
    )
