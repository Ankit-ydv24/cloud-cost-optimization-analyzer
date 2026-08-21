"""Command-line interface.

Makes the analysis usable from CI and scripts, not just the browser::

    python -m cloud_cost_analyzer analyze --profile usage.json --region eu-west-1
    python -m cloud_cost_analyzer report  --format pdf --output report.pdf
    python -m cloud_cost_analyzer check   --budget 5000

``check`` exits non-zero when spend exceeds the budget, so it can gate a deploy.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

from cloud_cost_analyzer import __version__
from cloud_cost_analyzer.ai.advisor import generate_report
from cloud_cost_analyzer.analytics.budget import analyze_budget
from cloud_cost_analyzer.analytics.forecast import build_forecast
from cloud_cost_analyzer.core.engine import Analysis, AnalysisEngine
from cloud_cost_analyzer.core.pricing import load_catalog
from cloud_cost_analyzer.core.profiles import DEFAULT_PRESET, PRESETS, preset_profile
from cloud_cost_analyzer.core.settings import get_settings
from cloud_cost_analyzer.core.usage import UsageProfile, UsageValidationError
from cloud_cost_analyzer.reporting import exporters, pdf

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_OVER_BUDGET = 3


def _load_profile(path: str | None, region: str | None, preset: str | None = None) -> UsageProfile:
    if path:
        source = Path(path)
        if not source.exists():
            raise FileNotFoundError(f"Usage profile not found: {source}")
        profile = UsageProfile.from_dict(json.loads(source.read_text(encoding="utf-8")))
    else:
        profile = preset_profile(preset or DEFAULT_PRESET)
    if region:
        profile.apply_region(region)
    return profile


def _analyze(args: argparse.Namespace) -> Analysis:
    profile = _load_profile(args.profile, args.region, getattr(args, "preset", None))
    return AnalysisEngine(get_settings()).analyze(profile)


def _print_summary(analysis: Analysis) -> None:
    report = analysis.report
    width = 66
    print("=" * width)
    print(f"  AWS Cost Analysis - {report.region}")
    print("=" * width)
    print(f"  Monthly cost         ${analysis.total_monthly_cost:>14,.2f}")
    print(f"  Annual run-rate      ${analysis.total_annual_cost:>14,.2f}")
    print(f"  Recoverable / month  ${analysis.realizable_monthly_savings:>14,.2f}"
          f"  ({analysis.savings_pct:.1f}%)")
    print(f"  Optimised floor      ${analysis.optimized_monthly_cost:>14,.2f}")
    print(f"  Efficiency score     {analysis.efficiency_score:>15}/100")
    print("-" * width)
    print(f"  {'SERVICE':<14}{'MONTHLY':>13}{'SHARE':>9}   TOP DRIVER")
    for svc in report.ranked():
        top = svc.top_cost_item()
        print(
            f"  {svc.service:<14}${svc.monthly_cost:>12,.2f}"
            f"{report.share_of_total(svc.service):>8.1f}%   {top.label if top else '-'}"
        )
    print("-" * width)
    print(f"  {len(analysis.plan.recommendations)} recommendations "
          f"({len(analysis.plan.quick_wins())} quick wins)")
    for rec in analysis.plan.top(10):
        amount = f"${rec.monthly_savings:,.2f}/mo" if rec.monthly_savings > 0 else "advisory"
        print(f"   {rec.priority:>2}. [{rec.effort.value:<6}] {amount:>15}  {rec.title}")
    print("=" * width)
    if analysis.errors:
        print("  Warnings:")
        for err in analysis.errors:
            print(f"   - {err}")


def cmd_analyze(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    if args.json:
        print(exporters.to_json(analysis))
    else:
        _print_summary(analysis)
    return EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    ai_report = None
    if args.ai:
        ai_report = generate_report(analysis, preference=args.provider)
        if ai_report.degraded:
            print(f"note: {ai_report.degraded_reason}", file=sys.stderr)

    if args.format == "pdf":
        payload = pdf.build_pdf(analysis, ai_report, company=args.company)
        out = Path(args.output or f"cost-report-{analysis.report.region}.pdf")
        out.write_bytes(payload)
    else:
        text = {
            "json": lambda: exporters.to_json(analysis, ai_report),
            "markdown": lambda: exporters.to_markdown(analysis, ai_report),
            "csv": lambda: exporters.to_csv(analysis, "recommendations"),
        }[args.format]()
        if args.output:
            out = Path(args.output)
            out.write_text(text, encoding="utf-8")
        else:
            print(text)
            return EXIT_OK
    print(f"Wrote {out} ({out.stat().st_size:,} bytes)", file=sys.stderr)
    return EXIT_OK


def cmd_check(args: argparse.Namespace) -> int:
    """Gate a pipeline on a monthly budget."""
    analysis = _analyze(args)
    result = analyze_budget(analysis, args.budget)
    print(f"Monthly cost ${result.actual:,.2f} against budget ${result.monthly_budget:,.2f} "
          f"({result.utilization_pct:.1f}%) - {result.state.value}")
    print(result.message())
    if result.is_over:
        print("\nCheapest path back under budget:")
        for rec in result.closure_plan:
            print(f"  - ${rec.monthly_savings:>10,.2f}/mo  [{rec.effort.value}]  {rec.title}")
        return EXIT_OVER_BUDGET
    return EXIT_OK


def cmd_forecast(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    forecast = build_forecast(analysis, periods=args.months, growth_rate_pct=args.growth)
    print(f"{'MONTH':<10}" + "".join(f"{s.label:>18}" for s in forecast.scenarios))
    for i, month in enumerate(forecast.months):
        print(f"{month:<10}" + "".join(f"${s.monthly_costs[i]:>17,.2f}" for s in forecast.scenarios))
    print(f"\nTotal avoided over {args.months} months: ${forecast.total_savings:,.2f} "
          f"({forecast.savings_pct:.1f}%)")
    return EXIT_OK


def cmd_regions(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    print(f"{'CODE':<18}{'REGION':<34}{'COMPUTE':>9}{'STORAGE':>9}{'TRANSFER':>10}")
    for code, info in sorted(catalog.regions().items()):
        print(f"{code:<18}{info.label:<34}{info.compute:>9.2f}{info.storage:>9.2f}"
              f"{info.transfer:>10.2f}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloud_cost_analyzer",
        description="AWS cost analysis and optimization. Estimates use AWS public list prices.",
    )
    parser.add_argument("--version", action="version", version=f"CloudLens {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def shared(p: argparse.ArgumentParser) -> None:
        p.add_argument("--profile", help="Path to a usage profile JSON file")
        p.add_argument("--preset", choices=list(PRESETS),
                       help=f"Built-in workload profile (default: {DEFAULT_PRESET})")
        p.add_argument("--region", help="Override the region for every service")

    p_analyze = sub.add_parser("analyze", help="Print a cost and optimization summary")
    shared(p_analyze)
    p_analyze.add_argument("--json", action="store_true", help="Emit the full analysis as JSON")
    p_analyze.set_defaults(func=cmd_analyze)

    p_report = sub.add_parser("report", help="Generate a report file")
    shared(p_report)
    p_report.add_argument("--format", choices=["pdf", "json", "markdown", "csv"], default="pdf")
    p_report.add_argument("--output", "-o", help="Output path (stdout for text formats)")
    p_report.add_argument("--ai", action="store_true", help="Include an analyst narrative")
    p_report.add_argument("--provider", choices=["auto", "gemini", "anthropic", "heuristic"],
                          default="auto")
    p_report.add_argument("--company", default="", help="Organisation name for the PDF cover")
    p_report.set_defaults(func=cmd_report)

    p_check = sub.add_parser("check", help="Fail (exit 3) if spend exceeds a budget")
    shared(p_check)
    p_check.add_argument("--budget", type=float, required=True, help="Monthly budget in USD")
    p_check.set_defaults(func=cmd_check)

    p_forecast = sub.add_parser("forecast", help="Project cost over time")
    shared(p_forecast)
    p_forecast.add_argument("--months", type=int, default=12)
    p_forecast.add_argument("--growth", type=float, default=4.0, help="Monthly growth rate %%")
    p_forecast.set_defaults(func=cmd_forecast)

    p_regions = sub.add_parser("regions", help="List known regions and their price multipliers")
    p_regions.set_defaults(func=cmd_regions)

    return parser


def _make_stdout_safe() -> None:
    """Windows consoles default to cp1252; never let an encoding error kill a run."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _make_stdout_safe()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageValidationError as exc:
        print(f"Invalid usage profile - {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Could not read input: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT


if __name__ == "__main__":
    raise SystemExit(main())
