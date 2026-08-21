"""Analytics, AI and export layers."""

from __future__ import annotations

import json
import zipfile
from io import BytesIO

import pytest

from cloud_cost_analyzer.ai.advisor import generate_report, provider_statuses, resolve_provider
from cloud_cost_analyzer.ai.providers import HeuristicProvider, _extract_json
from cloud_cost_analyzer.analytics.budget import BudgetState, analyze_budget, suggest_budget
from cloud_cost_analyzer.analytics.forecast import build_forecast, payback_month
from cloud_cost_analyzer.analytics.regions import compare_regions
from cloud_cost_analyzer.analytics.scenarios import PRESET_SCENARIOS, run_presets, run_scenario
from cloud_cost_analyzer.core.engine import analyze
from cloud_cost_analyzer.core.usage import UsageProfile, UsageValidationError
from cloud_cost_analyzer.reporting import exporters, pdf


@pytest.fixture(scope="module")
def analysis():
    return analyze(UsageProfile())


class TestForecast:
    def test_optimized_never_exceeds_baseline(self, analysis):
        forecast = build_forecast(analysis, periods=24, growth_rate_pct=6)
        for base, opt in zip(forecast.baseline.monthly_costs, forecast.optimized.monthly_costs):
            assert opt <= base + 0.01

    def test_quick_wins_sit_between_baseline_and_full_plan(self, analysis):
        forecast = build_forecast(analysis, periods=12)
        _, quick, full = forecast.scenarios
        for b, q, f in zip(forecast.baseline.monthly_costs, quick.monthly_costs, full.monthly_costs):
            assert f <= q <= b + 0.01

    def test_savings_ramp_rather_than_landing_at_once(self, analysis):
        forecast = build_forecast(analysis, periods=12, growth_rate_pct=0, ramp_months=6)
        gaps = [
            b - o
            for b, o in zip(forecast.baseline.monthly_costs, forecast.optimized.monthly_costs)
        ]
        assert gaps[0] < gaps[5] <= gaps[-1] + 0.01

    def test_growth_compounds(self, analysis):
        flat = build_forecast(analysis, periods=12, growth_rate_pct=0).baseline.total
        growing = build_forecast(analysis, periods=12, growth_rate_pct=10).baseline.total
        assert growing > flat

    def test_month_labels_match_the_period_count(self, analysis):
        for periods in (1, 6, 18, 36):
            assert len(build_forecast(analysis, periods=periods).months) == periods

    def test_cumulative_savings_are_monotonic(self, analysis):
        forecast = build_forecast(analysis, periods=12)
        assert forecast.cumulative_savings == sorted(forecast.cumulative_savings)

    def test_payback_returns_none_when_unreachable(self, analysis):
        forecast = build_forecast(analysis, periods=6)
        assert payback_month(forecast, 10_000_000) is None

    def test_table_rows_line_up_with_the_chart(self, analysis):
        forecast = build_forecast(analysis, periods=9)
        rows = forecast.as_rows()
        assert len(rows) == 9
        assert rows[0]["Month"] == forecast.months[0]


class TestBudget:
    def test_states_track_utilization(self, analysis):
        total = analysis.total_monthly_cost
        assert analyze_budget(analysis, total * 2).state is BudgetState.HEALTHY
        assert analyze_budget(analysis, total / 0.8).state is BudgetState.WATCH
        assert analyze_budget(analysis, total / 0.95).state is BudgetState.AT_RISK
        assert analyze_budget(analysis, total * 0.5).state is BudgetState.OVER

    def test_headroom_and_variance_are_mutually_exclusive(self, analysis):
        for factor in (0.5, 1.0, 2.0):
            result = analyze_budget(analysis, analysis.total_monthly_cost * factor)
            assert result.headroom == 0 or result.variance == 0

    def test_closure_plan_only_appears_when_over(self, analysis):
        assert analyze_budget(analysis, analysis.total_monthly_cost * 3).closure_plan == []
        assert analyze_budget(analysis, analysis.total_monthly_cost * 0.6).closure_plan

    def test_closure_savings_never_exceed_realizable(self, analysis):
        result = analyze_budget(analysis, 1.0)
        assert result.closure_savings <= analysis.realizable_monthly_savings + 0.01

    def test_closure_plan_prefers_low_effort_first(self, analysis):
        result = analyze_budget(analysis, analysis.total_monthly_cost * 0.7)
        efforts = [r.effort.rank for r in result.closure_plan]
        assert efforts == sorted(efforts)

    def test_service_shares_sum_to_the_budget(self, analysis):
        result = analyze_budget(analysis, 500.0)
        assert sum(line.proportional_budget for line in result.lines) == pytest.approx(500.0, abs=0.5)

    def test_zero_budget_does_not_divide_by_zero(self, analysis):
        result = analyze_budget(analysis, 0.0)
        assert result.utilization_pct == 0.0

    def test_suggested_budget_covers_the_optimized_floor(self, analysis):
        assert suggest_budget(analysis) >= analysis.optimized_monthly_cost


class TestScenarios:
    def test_every_preset_prices_without_error(self, analysis):
        comparison = run_presets(analysis)
        assert len(comparison.results) == len(PRESET_SCENARIOS)
        assert all(r.monthly_cost >= 0 for r in comparison.results)

    def test_commitments_are_cheaper_than_the_on_demand_baseline(self):
        base = analyze(UsageProfile().with_overrides({
            "EC2": {"pricing_model": "ON_DEMAND"},
            "RDS": {"pricing_model": "ON_DEMAND"},
        }))
        result = run_scenario(base, PRESET_SCENARIOS["committed_use"]["overrides"], "Committed")
        assert result.monthly_cost < base.total_monthly_cost
        assert result.savings > 0

    def test_an_empty_override_set_reproduces_the_baseline(self, analysis):
        result = run_scenario(analysis, {}, "Same")
        assert result.monthly_cost == pytest.approx(analysis.total_monthly_cost, abs=0.01)
        assert result.savings == pytest.approx(0.0, abs=0.01)

    def test_unknown_override_fields_are_ignored(self, analysis):
        result = run_scenario(analysis, {"EC2": {"not_a_field": 42}}, "Bad")
        assert result.monthly_cost == pytest.approx(analysis.total_monthly_cost, abs=0.01)

    def test_comparison_table_has_a_total_row(self, analysis):
        rows = run_presets(analysis, ["committed_use"]).as_rows()
        assert rows[-1]["Service"] == "TOTAL"

    def test_scenarios_do_not_mutate_the_baseline(self, analysis):
        before = analysis.total_monthly_cost
        run_presets(analysis)
        assert analysis.total_monthly_cost == before


class TestRegions:
    def test_current_region_matches_the_analysis(self, analysis):
        comparison = compare_regions(analysis, ["us-east-1", "eu-west-1", "ap-northeast-1"])
        assert comparison.current.monthly_cost == pytest.approx(analysis.total_monthly_cost, abs=0.01)

    def test_results_are_sorted_cheapest_first(self, analysis):
        results = compare_regions(analysis).results
        assert [r.monthly_cost for r in results] == sorted(r.monthly_cost for r in results)

    def test_premium_regions_cost_more(self, analysis):
        comparison = compare_regions(analysis, ["us-east-1", "sa-east-1"])
        by_code = {r.code: r for r in comparison.results}
        assert by_code["sa-east-1"].monthly_cost > by_code["us-east-1"].monthly_cost

    def test_current_region_is_always_included(self, analysis):
        comparison = compare_regions(analysis, ["eu-west-1"])
        assert any(r.is_current for r in comparison.results)


class TestAI:
    def test_heuristic_provider_is_always_available(self):
        assert HeuristicProvider().is_available()

    def test_report_generation_never_raises(self, analysis):
        report = generate_report(analysis, preference="heuristic")
        assert report.executive_summary
        assert report.sections
        assert report.risks

    def test_falling_back_marks_the_report_degraded(self, analysis, monkeypatch):
        from cloud_cost_analyzer.ai import advisor

        class Broken:
            name = "Broken provider"

            def is_available(self):
                return True

            def model_label(self):
                return "broken"

            def generate(self, context):
                raise RuntimeError("upstream is down")

        monkeypatch.setattr(advisor, "resolve_provider", lambda *a, **k: Broken())
        report = advisor.generate_report(analysis)
        assert report.degraded
        assert "upstream is down" in report.degraded_reason
        assert report.executive_summary  # still a usable report

    def test_report_cites_real_numbers(self, analysis):
        report = generate_report(analysis, preference="heuristic")
        assert f"{analysis.total_monthly_cost:,.2f}" in report.executive_summary

    def test_caching_returns_the_same_object(self, analysis):
        cache: dict = {}
        first = generate_report(analysis, preference="heuristic", cache=cache)
        second = generate_report(analysis, preference="heuristic", cache=cache)
        assert first is second

    def test_markdown_round_trips(self, analysis):
        markdown = generate_report(analysis, preference="heuristic").to_markdown()
        assert markdown.startswith("# ")
        assert "Executive summary" in markdown

    def test_provider_statuses_cover_every_provider(self):
        statuses = provider_statuses()
        assert {s.key for s in statuses} == {"gemini", "anthropic", "heuristic"}

    def test_resolution_falls_back_to_heuristic(self, monkeypatch):
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        assert isinstance(resolve_provider("auto"), HeuristicProvider)

    @pytest.mark.parametrize(
        "raw",
        [
            '{"title": "x"}',
            '```json\n{"title": "x"}\n```',
            'Here you go:\n{"title": "x"}\nHope that helps!',
        ],
    )
    def test_json_extraction_handles_model_padding(self, raw):
        assert _extract_json(raw)["title"] == "x"


class TestExports:
    def test_json_is_parseable_and_complete(self, analysis):
        payload = json.loads(exporters.to_json(analysis))
        assert payload["summary"]["total_monthly_cost"] == analysis.total_monthly_cost
        assert payload["report"]["services"]

    def test_every_csv_dataset_has_a_header(self, analysis):
        for dataset in ("summary", "services", "line_items", "recommendations"):
            assert exporters.to_csv(analysis, dataset).splitlines()[0]

    def test_unknown_dataset_raises(self, analysis):
        with pytest.raises(ValueError):
            exporters.to_csv(analysis, "nonsense")

    def test_bundle_contains_every_file(self, analysis):
        archive = zipfile.ZipFile(BytesIO(exporters.to_csv_bundle(analysis)))
        assert set(archive.namelist()) >= {
            "summary.csv", "services.csv", "line_items.csv",
            "recommendations.csv", "analysis.json", "usage_profile.json",
        }

    def test_csv_totals_reconcile_with_the_analysis(self, analysis):
        rows = exporters.services_rows(analysis)
        assert sum(r["Monthly cost"] for r in rows) == pytest.approx(
            analysis.total_monthly_cost, abs=0.02
        )

    def test_pdf_renders(self, analysis):
        payload = pdf.build_pdf(analysis)
        assert payload.startswith(b"%PDF")
        assert len(payload) > 5000

    def test_pdf_includes_the_ai_narrative(self, analysis):
        report = generate_report(analysis, preference="heuristic")
        with_ai = pdf.build_pdf(analysis, report)
        without = pdf.build_pdf(analysis)
        assert len(with_ai) > len(without)

    def test_pdf_survives_special_characters(self, analysis):
        assert pdf.build_pdf(analysis, company="A & B <Ltd>").startswith(b"%PDF")


class TestProfileRoundTrip:
    def test_profile_survives_a_json_round_trip(self):
        original = UsageProfile(name="Test", region="eu-west-1")
        restored = UsageProfile.from_dict(json.loads(json.dumps(original.to_dict())))
        assert restored.region == "eu-west-1"
        assert analyze(restored).total_monthly_cost == analyze(original).total_monthly_cost

    def test_unknown_fields_are_dropped_on_import(self):
        profile = UsageProfile.from_dict({
            "region": "us-east-1",
            "services": {"EC2": {"instance_type": "t3.medium", "legacy_field": "gone"}},
        })
        assert profile.usages["EC2"].instance_type == "t3.medium"

    def test_a_bare_service_map_still_loads(self):
        """The old sample_usage.json shape had no wrapper keys."""
        profile = UsageProfile.from_dict({"EC2": {"instance_type": "m5.large"}})
        assert profile.usages["EC2"].instance_type == "m5.large"

    def test_changing_region_propagates_to_every_service(self):
        profile = UsageProfile(region="ap-south-1")
        assert all(u.region == "ap-south-1" for u in profile.usages.values())

    def test_invalid_input_names_the_offending_field(self):
        profile = UsageProfile().with_overrides({"EC2": {"cpu_utilization_pct": 150}})
        with pytest.raises(UsageValidationError) as exc:
            profile.validate()
        assert exc.value.field == "cpu_utilization_pct"


class TestActionPlanIntegrity:
    """The action plan must never present two alternatives as both achievable."""

    def test_actions_contain_no_mutually_exclusive_pair(self, analysis):
        report = generate_report(analysis, preference="heuristic")
        by_title = {r.title: r for r in analysis.plan.recommendations}
        groups = [
            by_title[a.title].exclusive_group
            for a in report.actions
            if a.title in by_title and by_title[a.title].exclusive_group
        ]
        assert len(groups) == len(set(groups)), "two alternatives appeared in one action plan"

    def test_actions_are_all_from_the_selected_set(self, analysis):
        report = generate_report(analysis, preference="heuristic")
        selected = {r.title for r in analysis.plan.selected()}
        for action in report.actions:
            assert action.title in selected

    def test_composed_action_value_never_exceeds_realizable_savings(self, analysis):
        """A naive row sum can exceed it; the composed value never can."""
        report = generate_report(analysis, preference="heuristic")
        by_title = {r.title: r for r in analysis.plan.recommendations}
        matched = [by_title[a.title] for a in report.actions if a.title in by_title]
        composed = analysis.plan.compose(matched)
        assert composed <= analysis.realizable_monthly_savings + 0.01

    def test_composing_a_subset_never_exceeds_the_whole_plan(self, analysis):
        selected = analysis.plan.selected()
        for cut in (1, 2, len(selected) // 2, len(selected)):
            subset = selected[:cut]
            assert analysis.plan.compose(subset) <= analysis.realizable_monthly_savings + 0.01

    def test_quick_win_savings_are_composed_not_summed(self, analysis):
        plan = analysis.plan
        assert plan.quick_win_monthly_savings <= sum(
            r.monthly_savings for r in plan.quick_wins()
        ) + 0.01
        assert plan.quick_win_monthly_savings <= plan.realizable_monthly_savings + 0.01

    def test_context_flags_unselected_alternatives(self, analysis):
        from cloud_cost_analyzer.ai.context import build_context

        context = build_context(analysis)
        selected = {r.id for r in analysis.plan.selected()}
        for rec in context["recommendations"]:
            assert rec["selected"] == (rec["id"] in selected)
