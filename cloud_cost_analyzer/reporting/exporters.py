"""Data exports: JSON, CSV bundles and Markdown.

Every export is produced from the same :class:`Analysis`, so a CSV opened in a
spreadsheet reconciles exactly with the dashboard and the PDF.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any

from cloud_cost_analyzer.ai.models import AIReport
from cloud_cost_analyzer.core.engine import Analysis


def to_json(analysis: Analysis, ai_report: AIReport | None = None, indent: int = 2) -> str:
    payload: dict[str, Any] = analysis.to_dict()
    if ai_report is not None:
        payload["ai_report"] = ai_report.to_dict()
    return json.dumps(payload, indent=indent, default=str)


def _csv(rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> str:
    if not rows:
        return ""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def services_rows(analysis: Analysis) -> list[dict[str, Any]]:
    report = analysis.report
    return [
        {
            "Service": svc.service,
            "Name": svc.display_name,
            "Region": svc.region,
            "Pricing model": svc.pricing_model,
            "Monthly cost": svc.monthly_cost,
            "Annual cost": svc.annual_cost,
            "Share of total %": report.share_of_total(svc.service),
            "Free tier credit": round(svc.free_tier_credit, 2),
            "Top cost driver": svc.top_cost_item().label if svc.top_cost_item() else "",
        }
        for svc in report.ranked()
    ]


def line_item_rows(analysis: Analysis) -> list[dict[str, Any]]:
    rows = []
    for svc in analysis.report.ranked():
        for item in svc.line_items:
            rows.append(
                {
                    "Service": svc.service,
                    "Line item": item.label,
                    "Quantity": round(item.quantity, 4),
                    "Unit": item.unit,
                    "Unit price": round(item.unit_price, 8),
                    "Monthly cost": round(item.amount, 2),
                    "Note": item.note,
                }
            )
    return rows


def recommendation_rows(analysis: Analysis) -> list[dict[str, Any]]:
    return [
        {
            "Priority": rec.priority,
            "Service": rec.service,
            "Category": rec.category.value,
            "Recommendation": rec.title,
            "Monthly saving": round(rec.monthly_savings, 2),
            "Annual saving": rec.annual_savings,
            "Effort": rec.effort.value,
            "Risk": rec.risk.value,
            "Confidence": round(rec.confidence, 2),
            "Quick win": "Yes" if rec.is_quick_win else "No",
            "Alternative to": rec.exclusive_group or "",
            "Rationale": rec.rationale,
            "Steps": " | ".join(rec.steps),
        }
        for rec in analysis.plan.recommendations
    ]


def summary_rows(analysis: Analysis) -> list[dict[str, Any]]:
    return [
        {"Metric": "Region", "Value": analysis.report.region},
        {"Metric": "Generated at (UTC)", "Value": analysis.generated_at},
        {"Metric": "Total monthly cost", "Value": analysis.total_monthly_cost},
        {"Metric": "Total annual cost", "Value": analysis.total_annual_cost},
        {"Metric": "Realizable monthly savings", "Value": analysis.realizable_monthly_savings},
        {"Metric": "Realizable annual savings", "Value": analysis.realizable_annual_savings},
        {"Metric": "Optimized monthly cost", "Value": analysis.optimized_monthly_cost},
        {"Metric": "Savings percentage", "Value": analysis.savings_pct},
        {"Metric": "Efficiency score (0-100)", "Value": analysis.efficiency_score},
        {"Metric": "Recommendations", "Value": len(analysis.plan.recommendations)},
        {"Metric": "Quick wins", "Value": len(analysis.plan.quick_wins())},
        {"Metric": "Pricing mode", "Value": analysis.pricing_stats.get("mode", "offline")},
    ]


def to_csv(analysis: Analysis, dataset: str = "services") -> str:
    """One CSV. ``dataset`` is one of summary/services/line_items/recommendations."""
    builders = {
        "summary": summary_rows,
        "services": services_rows,
        "line_items": line_item_rows,
        "recommendations": recommendation_rows,
    }
    builder = builders.get(dataset)
    if builder is None:
        raise ValueError(f"Unknown dataset {dataset!r}; expected one of {sorted(builders)}")
    return _csv(builder(analysis))


def to_csv_bundle(analysis: Analysis, ai_report: AIReport | None = None) -> bytes:
    """Every dataset as a single zip - the "give me everything" export."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("summary.csv", _csv(summary_rows(analysis)))
        archive.writestr("services.csv", _csv(services_rows(analysis)))
        archive.writestr("line_items.csv", _csv(line_item_rows(analysis)))
        archive.writestr("recommendations.csv", _csv(recommendation_rows(analysis)))
        archive.writestr("analysis.json", to_json(analysis, ai_report))
        archive.writestr("usage_profile.json", json.dumps(analysis.profile.to_dict(), indent=2))
        if ai_report is not None:
            archive.writestr("ai_report.md", ai_report.to_markdown())
    return buffer.getvalue()


def to_markdown(analysis: Analysis, ai_report: AIReport | None = None) -> str:
    """A complete report as Markdown - pasteable into a PR, wiki or ticket."""
    report = analysis.report
    lines = [
        f"# AWS Cost Analysis - {report.region}",
        "",
        f"*Generated {analysis.generated_at} - "
        f"{analysis.pricing_stats.get('mode', 'offline')} pricing*",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Monthly cost | ${analysis.total_monthly_cost:,.2f} |",
        f"| Annual cost | ${analysis.total_annual_cost:,.2f} |",
        f"| Realizable monthly savings | ${analysis.realizable_monthly_savings:,.2f} |",
        f"| Realizable annual savings | ${analysis.realizable_annual_savings:,.2f} |",
        f"| Optimized monthly cost | ${analysis.optimized_monthly_cost:,.2f} |",
        f"| Efficiency score | {analysis.efficiency_score}/100 |",
        "",
        "## Cost by service",
        "",
        "| Service | Monthly | Annual | Share | Top driver |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for svc in report.ranked():
        top = svc.top_cost_item()
        lines.append(
            f"| {svc.service} | ${svc.monthly_cost:,.2f} | ${svc.annual_cost:,.2f} | "
            f"{report.share_of_total(svc.service):.1f}% | {top.label if top else '-'} |"
        )

    lines += ["", "## Recommendations", "",
              "| # | Service | Recommendation | Monthly | Effort | Risk |",
              "| ---: | --- | --- | ---: | --- | --- |"]
    for rec in analysis.plan.recommendations:
        lines.append(
            f"| {rec.priority} | {rec.service} | {rec.title} | "
            f"${rec.monthly_savings:,.2f} | {rec.effort.value} | {rec.risk.value} |"
        )

    if ai_report is not None:
        lines += ["", "---", "", ai_report.to_markdown()]

    return "\n".join(lines)
