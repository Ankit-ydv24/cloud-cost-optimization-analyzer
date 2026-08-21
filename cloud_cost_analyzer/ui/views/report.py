"""AI report: generate a FinOps narrative and export it."""

from __future__ import annotations

import streamlit as st

from cloud_cost_analyzer.ai.advisor import generate_report, provider_statuses
from cloud_cost_analyzer.core.engine import Analysis
from cloud_cost_analyzer.ui import components as ui
from cloud_cost_analyzer.ui import state, theme


def render(analysis: Analysis) -> None:
    statuses = provider_statuses()
    available = [s for s in statuses if s.available]

    with ui.card(
        "Generate an analyst report",
        "A structured FinOps write-up grounded in the numbers on the other tabs — never "
        "invented figures.",
        theme.SERIES[6],
    ):
        c1, c2 = st.columns([2, 1])
        options = [s.key for s in available]
        labels = {s.key: f"{s.name} · {s.model}" for s in statuses}
        default = next((i for i, k in enumerate(options) if k != "heuristic"), 0)
        provider_key = c1.selectbox(
            "Provider", options, index=default, format_func=lambda k: labels.get(k, k)
        )
        with c2:
            ui.spacer(26)
            generate = st.button("Generate report", width="stretch")

        rows = []
        for s in statuses:
            mark = "●" if s.available else "○"
            color = theme.STATUS["good"] if s.available else theme.INK_FAINT
            rows.append(
                f'<div class="cl-kv"><span class="cl-kv-k">'
                f'<span style="color:{color}">{mark}</span> {s.name}</span>'
                f'<span class="cl-kv-v" style="font-weight:400;color:{theme.INK_MUTED}">'
                f"{s.detail}</span></div>"
            )
        st.markdown("".join(rows), unsafe_allow_html=True)

        if not any(s.available and s.key != "heuristic" for s in statuses):
            st.caption(
                "No LLM key detected. The built-in analyst produces the same report structure "
                "from the same data — set `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` in "
                "`.streamlit/secrets.toml` or your environment to use a language model instead."
            )

    if generate:
        with st.spinner(f"Analysing with {labels.get(provider_key, provider_key)}..."):
            report = generate_report(analysis, preference=provider_key, cache=state.ai_cache())
        state.set_ai_report(report)

    report = state.ai_report()
    if report is None:
        ui.spacer(14)
        ui.empty_state(
            "No report generated yet",
            "Pick a provider and press Generate. The report reads the same analysis the "
            "dashboard does, so its numbers always reconcile with the other tabs.",
            icon="◇",
        )
        return

    ui.spacer(16)

    if report.degraded:
        ui.note(report.degraded_reason, "warning")
        ui.spacer(12)

    with ui.card(report.title, f"{report.provider} · {report.model} · {report.generated_at}",
                 theme.SERIES[6]):
        st.markdown(
            f'<div class="cl-eyebrow">Executive summary</div>'
            f'<div class="cl-report" style="font-size:15px;color:{theme.INK};'
            f'line-height:1.7">{_md(report.executive_summary)}</div>',
            unsafe_allow_html=True,
        )

    ui.spacer(4)

    if report.actions:
        with ui.card("Action plan", "Ordered by when each change should land.",
                     theme.STATUS["good"]):
            for action in report.actions:
                amount = (
                    f'<span style="color:{theme.STATUS["good"]};font-weight:700;white-space:nowrap">'
                    f"${action.monthly_savings:,.2f}/mo</span>"
                    if action.monthly_savings > 0
                    else f'<span style="color:{theme.INK_MUTED}">Advisory</span>'
                )
                chips = "".join([
                    theme.chip(action.timeframe, theme.SERIES[0]),
                    theme.chip(f"{action.effort} effort",
                               theme.EFFORT_COLORS.get(action.effort, theme.INK_MUTED)),
                    theme.chip(action.owner, theme.INK_MUTED),
                ])
                st.markdown(
                    f'<div class="cl-rec" style="--accent:{theme.STATUS["good"]}">'
                    f'<div class="cl-rec-head"><div class="cl-rec-title">{action.title}</div>'
                    f"<div>{amount}</div></div>"
                    + (f'<div class="cl-rec-body">{action.detail}</div>' if action.detail else "")
                    + f'<div class="cl-rec-meta">{chips}</div></div>',
                    unsafe_allow_html=True,
                )
            # Compose the plan's real value rather than adding the rows up: two
            # actions on the same service compound, so a naive sum overstates.
            by_title = {r.title: r for r in analysis.plan.recommendations}
            matched = [by_title[a.title] for a in report.actions if a.title in by_title]
            composed = analysis.plan.compose(matched) if matched else report.action_savings
            if composed > 0:
                st.caption(ui.md(
                    f"Together these actions are worth **${composed:,.2f}/month** "
                    f"(${composed * 12:,.2f}/year) — less than the sum of the rows above, "
                    f"because changes to the same service compound rather than add. "
                    f"The full plan reaches "
                    f"**${analysis.realizable_monthly_savings:,.2f}/month**."
                ))

    for section in report.sections:
        ui.spacer(4)
        with ui.card(section.heading, "", theme.SERIES[0]):
            if section.body:
                st.markdown(f'<div class="cl-report">{_md(section.body)}</div>',
                            unsafe_allow_html=True)
            for bullet in section.bullets:
                st.markdown(f"- {ui.md(bullet)}")

    if report.risks:
        ui.spacer(4)
        with ui.card("Risks and caveats", "Read before acting on anything above.",
                     theme.STATUS["serious"]):
            for risk in report.risks:
                st.markdown(f"- {ui.md(risk)}")

    ui.spacer(14)
    d1, d2, d3 = st.columns(3)
    stamp = analysis.generated_at.replace(":", "").replace("-", "")[:13]
    d1.download_button(
        "Download as Markdown",
        report.to_markdown(),
        file_name=f"cost-report-{analysis.report.region}-{stamp}.md",
        mime="text/markdown",
        width="stretch",
    )
    import json

    d2.download_button(
        "Download as JSON",
        json.dumps(report.to_dict(), indent=2),
        file_name=f"cost-report-{analysis.report.region}-{stamp}.json",
        mime="application/json",
        width="stretch",
    )
    with d3:
        if st.button("Clear report", width="stretch", type="secondary"):
            state.set_ai_report(None)
            st.rerun()

    st.caption("A full PDF including this narrative is available on the **Export** tab.")


def _md(text: str) -> str:
    """Render **bold** and *italic* inline, since this goes into raw HTML."""
    import html
    import re

    escaped = html.escape(text).replace("\n\n", "<br><br>")
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped
