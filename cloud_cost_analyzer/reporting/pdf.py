"""Executive PDF report.

Built with ReportLab's platypus flowables and its own vector charts, so the PDF
needs no headless browser and no image pipeline - it renders anywhere the app
runs. Colours come from the same validated palette as the on-screen charts.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from cloud_cost_analyzer.ai.models import AIReport
from cloud_cost_analyzer.core.engine import Analysis

# Light-mode instance of the same palette the UI uses.
INK = colors.HexColor("#0b0b0b")
INK_SOFT = colors.HexColor("#52514e")
INK_MUTED = colors.HexColor("#898781")
RULE = colors.HexColor("#e1e0d9")
SURFACE = colors.HexColor("#fcfcfb")
PANEL = colors.HexColor("#f4f4f1")

SERIES = [
    colors.HexColor("#2a78d6"),
    colors.HexColor("#eb6834"),
    colors.HexColor("#1baf7a"),
    colors.HexColor("#eda100"),
    colors.HexColor("#e87ba4"),
    colors.HexColor("#008300"),
    colors.HexColor("#4a3aa7"),
]
GOOD = colors.HexColor("#0ca30c")
CRITICAL = colors.HexColor("#d03b3b")
WARNING = colors.HexColor("#fab219")

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "cca_title", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=26, leading=31, textColor=INK, spaceAfter=4, alignment=TA_LEFT,
        ),
        "subtitle": ParagraphStyle(
            "cca_subtitle", parent=base["Normal"], fontName="Helvetica",
            fontSize=10.5, leading=15, textColor=INK_MUTED, spaceAfter=18,
        ),
        "h2": ParagraphStyle(
            "cca_h2", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=14, leading=18, textColor=INK, spaceBefore=16, spaceAfter=7,
        ),
        "h3": ParagraphStyle(
            "cca_h3", parent=base["Heading3"], fontName="Helvetica-Bold",
            fontSize=11, leading=15, textColor=INK, spaceBefore=11, spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "cca_body", parent=base["BodyText"], fontName="Helvetica",
            fontSize=9.5, leading=14.5, textColor=INK_SOFT, spaceAfter=7,
        ),
        "bullet": ParagraphStyle(
            "cca_bullet", parent=base["BodyText"], fontName="Helvetica",
            fontSize=9.5, leading=14, textColor=INK_SOFT,
            leftIndent=11, bulletIndent=2, spaceAfter=3,
        ),
        "cell": ParagraphStyle(
            "cca_cell", parent=base["BodyText"], fontName="Helvetica",
            fontSize=8.5, leading=11.5, textColor=INK_SOFT, spaceAfter=0,
        ),
        "cell_bold": ParagraphStyle(
            "cca_cell_bold", parent=base["BodyText"], fontName="Helvetica-Bold",
            fontSize=8.5, leading=11.5, textColor=INK, spaceAfter=0,
        ),
        "caption": ParagraphStyle(
            "cca_caption", parent=base["Normal"], fontName="Helvetica",
            fontSize=8, leading=11, textColor=INK_MUTED, spaceAfter=9,
        ),
    }


def _escape(text: Any) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _markdown_bold(text: str) -> str:
    """Convert **bold** to ReportLab's <b> tag after escaping."""
    escaped = _escape(text)
    parts = escaped.split("**")
    out = []
    for i, part in enumerate(parts):
        out.append(f"<b>{part}</b>" if i % 2 else part)
    return "".join(out)


class _Doc(BaseDocTemplate):
    """Adds the running header/footer and page numbering."""

    def __init__(self, buffer, title: str, region: str):
        super().__init__(
            buffer, pagesize=A4,
            leftMargin=MARGIN, rightMargin=MARGIN,
            topMargin=MARGIN + 8 * mm, bottomMargin=MARGIN + 6 * mm,
            title=title, author="CloudLens", subject=f"AWS cost analysis - {region}",
        )
        self.report_title = title
        self.region = region
        frame = Frame(
            self.leftMargin, self.bottomMargin,
            CONTENT_W, PAGE_H - self.topMargin - self.bottomMargin,
            id="body", showBoundary=0,
        )
        self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._chrome)])

    def _chrome(self, canvas, doc) -> None:
        canvas.saveState()
        if doc.page > 1:
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(INK_MUTED)
            canvas.drawString(MARGIN, PAGE_H - MARGIN - 2 * mm, self.report_title)
            canvas.drawRightString(
                PAGE_W - MARGIN, PAGE_H - MARGIN - 2 * mm, f"AWS {self.region}"
            )
            canvas.setStrokeColor(RULE)
            canvas.setLineWidth(0.5)
            canvas.line(
                MARGIN, PAGE_H - MARGIN - 4 * mm, PAGE_W - MARGIN, PAGE_H - MARGIN - 4 * mm
            )
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(INK_MUTED)
        canvas.drawString(MARGIN, MARGIN, "Estimates use AWS public list prices.")
        canvas.drawRightString(PAGE_W - MARGIN, MARGIN, f"Page {doc.page}")
        canvas.restoreState()


def _kpi_row(items: list[tuple[str, str, str, colors.Color]]) -> Table:
    """A row of stat tiles. Each item is (label, value, sublabel, accent)."""
    cells = []
    for label, value, sub, accent in items:
        inner = Table(
            [
                [Paragraph(f'<font color="{accent.hexval()}" size="7"><b>{_escape(label.upper())}</b></font>',
                           ParagraphStyle("k", fontName="Helvetica-Bold", fontSize=7, leading=9))],
                [Paragraph(f'<font color="{INK.hexval()}" size="17"><b>{_escape(value)}</b></font>',
                           ParagraphStyle("v", fontName="Helvetica-Bold", fontSize=17, leading=21))],
                [Paragraph(f'<font color="{INK_MUTED.hexval()}" size="7.5">{_escape(sub)}</font>',
                           ParagraphStyle("s", fontName="Helvetica", fontSize=7.5, leading=10))],
            ],
            colWidths=[CONTENT_W / len(items) - 4 * mm],
        )
        inner.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
                ("TOPPADDING", (0, 1), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 1),
                ("BACKGROUND", (0, 0), (-1, -1), PANEL),
                ("LINEABOVE", (0, 0), (-1, 0), 2, accent),
            ])
        )
        cells.append(inner)

    outer = Table([cells], colWidths=[CONTENT_W / len(items)] * len(items))
    outer.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ])
    )
    return outer


def _donut(analysis: Analysis) -> Drawing:
    """Cost share by service, with a direct-labelled legend beside it."""
    services = [s for s in analysis.report.ranked() if s.monthly_cost > 0][:7]
    drawing = Drawing(CONTENT_W, 118)
    if not services:
        return drawing

    pie = Pie()
    pie.x, pie.y = 6, 8
    pie.width = pie.height = 100
    pie.data = [s.monthly_cost for s in services]
    pie.labels = None
    pie.innerRadiusFraction = 0.58
    pie.slices.strokeColor = SURFACE
    pie.slices.strokeWidth = 2  # the 2px surface gap between adjacent fills
    for i in range(len(services)):
        pie.slices[i].fillColor = SERIES[i % len(SERIES)]
    drawing.add(pie)

    total = analysis.total_monthly_cost
    y = 96
    for i, svc in enumerate(services):
        drawing.add(Rect(126, y, 7, 7, fillColor=SERIES[i % len(SERIES)], strokeColor=None))
        drawing.add(String(139, y, svc.service, fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
        share = svc.monthly_cost / total * 100 if total else 0
        drawing.add(
            String(
                CONTENT_W - 6,
                y,
                f"${svc.monthly_cost:,.2f}   {share:.1f}%",
                fontName="Helvetica",
                fontSize=8,
                fillColor=INK_SOFT,
                textAnchor="end",
            )
        )
        y -= 13
    return drawing


def _savings_bars(analysis: Analysis) -> Drawing:
    """Top savings opportunities. One series, one colour - length carries the value."""
    recs = [r for r in analysis.plan.selected() if r.monthly_savings > 0][:7]
    drawing = Drawing(CONTENT_W, max(70, 26 + len(recs) * 19))
    if not recs:
        return drawing

    chart = HorizontalBarChart()
    chart.x, chart.y = 118, 16
    chart.width = CONTENT_W - 190
    chart.height = len(recs) * 17
    chart.data = [[r.monthly_savings for r in reversed(recs)]]
    chart.categoryAxis.categoryNames = [f"{r.service}" for r in reversed(recs)]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 8
    chart.categoryAxis.labels.fillColor = INK_SOFT
    chart.categoryAxis.labels.boxAnchor = "e"
    chart.categoryAxis.labels.dx = -4
    chart.categoryAxis.strokeColor = RULE
    chart.categoryAxis.visibleTicks = 0
    chart.valueAxis.valueMin = 0
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7.5
    chart.valueAxis.labels.fillColor = INK_MUTED
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.gridStrokeColor = RULE
    chart.valueAxis.gridStrokeWidth = 0.4
    chart.bars[0].fillColor = SERIES[0]
    chart.bars[0].strokeColor = None
    chart.barSpacing = 2  # surface gap between adjacent bars
    chart.groupSpacing = 4
    drawing.add(chart)

    # Direct-label each bar end; the axis carries the scale.
    top_value = max(r.monthly_savings for r in recs)
    for i, rec in enumerate(reversed(recs)):
        ratio = rec.monthly_savings / top_value if top_value else 0
        x = chart.x + chart.width * ratio + 5
        y = chart.y + i * (chart.height / len(recs)) + (chart.height / len(recs)) / 2 - 3
        drawing.add(
            String(x, y, f"${rec.monthly_savings:,.0f}", fontName="Helvetica-Bold",
                   fontSize=8, fillColor=INK)
        )
    return drawing


def _table(rows: list[list[Any]], widths: list[float], align_right: list[int] | None = None) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), PANEL),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK_MUTED),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    for col in align_right or []:
        style.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    table.setStyle(TableStyle(style))
    return table


def build_pdf(
    analysis: Analysis,
    ai_report: AIReport | None = None,
    company: str = "",
    prepared_for: str = "",
) -> bytes:
    """Render the full report and return the PDF bytes."""
    styles = _styles()
    buffer = io.BytesIO()
    region = analysis.report.region
    title = "AWS Cost Optimization Report"
    doc = _Doc(buffer, title=title, region=region)

    story: list[Any] = []
    report = analysis.report
    plan = analysis.plan

    # -- Cover / summary ----------------------------------------------------
    story.append(Paragraph(_escape(company or "Cloud Cost Analysis"), styles["subtitle"]))
    story.append(Paragraph(title, styles["title"]))
    generated = datetime.now(timezone.utc).strftime("%d %B %Y")
    meta = f"AWS {region} &middot; {generated} &middot; {analysis.pricing_stats.get('mode', 'offline')} pricing"
    if prepared_for:
        meta = f"Prepared for {_escape(prepared_for)} &middot; " + meta
    story.append(Paragraph(meta, styles["subtitle"]))

    story.append(_kpi_row([
        ("Monthly cost", f"${analysis.total_monthly_cost:,.0f}",
         f"{report.billable_service_count} billable services", SERIES[0]),
        ("Annual run-rate", f"${analysis.total_annual_cost:,.0f}",
         "At current usage", SERIES[6]),
        ("Recoverable", f"${analysis.realizable_monthly_savings:,.0f}",
         f"{analysis.savings_pct:.0f}% per month", GOOD),
        ("Efficiency", f"{analysis.efficiency_score}", "out of 100",
         GOOD if analysis.efficiency_score >= 80 else WARNING if analysis.efficiency_score >= 60 else CRITICAL),
    ]))
    story.append(Spacer(1, 14))

    if ai_report is not None:
        story.append(Paragraph("Executive summary", styles["h2"]))
        story.append(Paragraph(_markdown_bold(ai_report.executive_summary), styles["body"]))
        if ai_report.degraded:
            story.append(Paragraph(_escape(ai_report.degraded_reason), styles["caption"]))

    # -- Cost breakdown -----------------------------------------------------
    story.append(Paragraph("Cost by service", styles["h2"]))
    story.append(_donut(analysis))
    story.append(Spacer(1, 6))

    rows: list[list[Any]] = [[
        Paragraph("Service", styles["cell_bold"]),
        Paragraph("Top cost driver", styles["cell_bold"]),
        Paragraph("Monthly", styles["cell_bold"]),
        Paragraph("Annual", styles["cell_bold"]),
        Paragraph("Share", styles["cell_bold"]),
    ]]
    for svc in report.ranked():
        top = svc.top_cost_item()
        rows.append([
            Paragraph(f"<b>{_escape(svc.service)}</b>", styles["cell"]),
            Paragraph(_escape(top.label if top else "-"), styles["cell"]),
            Paragraph(f"${svc.monthly_cost:,.2f}", styles["cell"]),
            Paragraph(f"${svc.annual_cost:,.2f}", styles["cell"]),
            Paragraph(f"{report.share_of_total(svc.service):.1f}%", styles["cell"]),
        ])
    rows.append([
        Paragraph("<b>TOTAL</b>", styles["cell_bold"]),
        Paragraph("", styles["cell"]),
        Paragraph(f"<b>${analysis.total_monthly_cost:,.2f}</b>", styles["cell_bold"]),
        Paragraph(f"<b>${analysis.total_annual_cost:,.2f}</b>", styles["cell_bold"]),
        Paragraph("<b>100%</b>", styles["cell_bold"]),
    ])
    w = CONTENT_W
    story.append(_table(rows, [w * 0.17, w * 0.35, w * 0.17, w * 0.17, w * 0.14], [2, 3, 4]))

    story.append(PageBreak())

    # -- Opportunities ------------------------------------------------------
    story.append(Paragraph("Savings opportunities", styles["h2"]))
    story.append(Paragraph(
        f"${analysis.realizable_monthly_savings:,.2f}/month is recoverable across "
        f"{len(plan.recommendations)} recommendations. Where two recommendations are alternatives "
        f"to each other only the stronger one counts, and changes affecting the same service are "
        f"compounded rather than added - so this total is what the estate would actually save.",
        styles["body"],
    ))
    story.append(_savings_bars(analysis))
    story.append(Spacer(1, 8))

    rec_rows: list[list[Any]] = [[
        Paragraph("#", styles["cell_bold"]),
        Paragraph("Service", styles["cell_bold"]),
        Paragraph("Recommendation", styles["cell_bold"]),
        Paragraph("Monthly", styles["cell_bold"]),
        Paragraph("Annual", styles["cell_bold"]),
        Paragraph("Effort", styles["cell_bold"]),
        Paragraph("Risk", styles["cell_bold"]),
    ]]
    for rec in plan.recommendations:
        rec_rows.append([
            Paragraph(str(rec.priority), styles["cell"]),
            Paragraph(_escape(rec.service), styles["cell"]),
            Paragraph(_escape(rec.title), styles["cell"]),
            Paragraph(f"${rec.monthly_savings:,.2f}" if rec.monthly_savings else "-", styles["cell"]),
            Paragraph(f"${rec.annual_savings:,.2f}" if rec.monthly_savings else "-", styles["cell"]),
            Paragraph(rec.effort.value, styles["cell"]),
            Paragraph(rec.risk.value, styles["cell"]),
        ])
    story.append(_table(
        rec_rows,
        [w * 0.05, w * 0.12, w * 0.40, w * 0.13, w * 0.13, w * 0.09, w * 0.08],
        [3, 4],
    ))

    # -- Detailed plan ------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Implementation detail", styles["h2"]))
    story.append(Paragraph(
        "The top recommendations in full, with the reasoning and the concrete steps to execute "
        "each one.", styles["body"],
    ))
    for rec in plan.top(8):
        block: list[Any] = [
            Paragraph(f"{rec.priority}. {_escape(rec.title)}", styles["h3"]),
            Paragraph(
                f'<font color="{INK_MUTED.hexval()}">{_escape(rec.service)} &middot; '
                f"{_escape(rec.category.value)} &middot; {rec.effort.value} effort &middot; "
                f"{rec.risk.value} risk &middot; "
                + (f"<b>${rec.monthly_savings:,.2f}/month</b>" if rec.monthly_savings > 0
                   else "no direct saving")
                + "</font>",
                styles["caption"],
            ),
            Paragraph(_markdown_bold(rec.rationale), styles["body"]),
        ]
        block += [Paragraph(f"{i}. {_escape(step)}", styles["bullet"])
                  for i, step in enumerate(rec.steps, 1)]
        block.append(Spacer(1, 5))
        story.append(KeepTogether(block))

    # -- AI narrative -------------------------------------------------------
    if ai_report is not None and (ai_report.sections or ai_report.actions or ai_report.risks):
        story.append(PageBreak())
        story.append(Paragraph("Analyst commentary", styles["h2"]))
        story.append(Paragraph(
            f"Generated by {_escape(ai_report.provider)} ({_escape(ai_report.model)}).",
            styles["caption"],
        ))
        for section in ai_report.sections:
            story.append(Paragraph(_escape(section.heading), styles["h3"]))
            if section.body:
                story.append(Paragraph(_markdown_bold(section.body), styles["body"]))
            for bullet in section.bullets:
                story.append(Paragraph(_markdown_bold(bullet), styles["bullet"], bulletText="•"))

        if ai_report.actions:
            story.append(Paragraph("Action plan", styles["h3"]))
            action_rows: list[list[Any]] = [[
                Paragraph("Action", styles["cell_bold"]),
                Paragraph("Timeframe", styles["cell_bold"]),
                Paragraph("Owner", styles["cell_bold"]),
                Paragraph("Monthly", styles["cell_bold"]),
            ]]
            for action in ai_report.actions:
                action_rows.append([
                    Paragraph(_escape(action.title), styles["cell"]),
                    Paragraph(_escape(action.timeframe), styles["cell"]),
                    Paragraph(_escape(action.owner), styles["cell"]),
                    Paragraph(f"${action.monthly_savings:,.2f}", styles["cell"]),
                ])
            story.append(_table(action_rows, [w * 0.46, w * 0.18, w * 0.20, w * 0.16], [3]))

        if ai_report.risks:
            story.append(Paragraph("Risks and caveats", styles["h3"]))
            for risk in ai_report.risks:
                story.append(Paragraph(_markdown_bold(risk), styles["bullet"], bulletText="•"))

    # -- Methodology --------------------------------------------------------
    story.append(Spacer(1, 12))
    story.append(Paragraph("Methodology and limitations", styles["h3"]))
    for note in (
        "Costs are computed from AWS public list prices for the selected region. Enterprise "
        "Discount Programs, private pricing agreements and existing commitments are not reflected.",
        "Savings are computed per recommendation from the priced model. Recommendations that are "
        "alternatives to one another are grouped and only the best in each group counts. Savings "
        "affecting the same service are then composed multiplicatively rather than summed, since "
        "each change acts on what the previous one left behind.",
        "Utilisation-driven findings depend on the utilisation figures supplied as input. Validate "
        "them against at least 30 days of CloudWatch data before acting.",
        "This report is an estimate for planning purposes, not a billing document.",
    ):
        story.append(Paragraph(_escape(note), styles["bullet"], bulletText="•"))

    doc.build(story)
    return buffer.getvalue()
