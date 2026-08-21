"""Optimizer: the savings-total invariants and rule behaviour.

The first class here guards the bug that made the old engine's headline number
meaningless - summing mutually exclusive alternatives until reported savings
exceeded the bill itself.
"""

from __future__ import annotations

import pytest

from cloud_cost_analyzer.core.engine import analyze
from cloud_cost_analyzer.core.usage import UsageProfile
from cloud_cost_analyzer.optimizer.models import (
    Category,
    Effort,
    OptimizationPlan,
    Recommendation,
    Risk,
)


def profile_with(**service_overrides) -> UsageProfile:
    return UsageProfile().with_overrides(service_overrides)


def rec(rec_id: str, service: str, savings: float, group: str | None = None, **kwargs) -> Recommendation:
    return Recommendation(
        id=rec_id,
        service=service,
        category=kwargs.pop("category", Category.PURCHASING),
        title=rec_id,
        rationale="",
        monthly_savings=savings,
        exclusive_group=group,
        **kwargs,
    )


class TestSavingsInvariants:
    def test_savings_never_exceed_total_cost(self):
        for preset in (
            UsageProfile(),
            profile_with(EC2={"instance_count": 20, "cpu_utilization_pct": 5}),
            profile_with(RDS={"multi_az": True, "environment": "development"}),
        ):
            analysis = analyze(preset)
            assert analysis.realizable_monthly_savings <= analysis.total_monthly_cost + 0.01

    def test_savings_never_exceed_cost_per_service(self):
        analysis = analyze(profile_with(EC2={"cpu_utilization_pct": 3, "environment": "development"}))
        for service, saving in analysis.plan.savings_by_service().items():
            assert saving <= analysis.report.cost_of(service) + 0.01 or service == "GLOBAL"

    def test_optimized_cost_is_never_negative(self):
        analysis = analyze(profile_with(EC2={"cpu_utilization_pct": 1, "environment": "test"}))
        assert analysis.optimized_monthly_cost >= 0

    def test_efficiency_score_stays_in_range(self):
        for preset in (UsageProfile(), profile_with(EC2={"hours_per_month": 0})):
            assert 0 <= analyze(preset).efficiency_score <= 100

    def test_headline_is_never_below_realizable(self):
        analysis = analyze(UsageProfile())
        assert analysis.plan.headline_monthly_savings >= analysis.realizable_monthly_savings

    def test_category_breakdown_reconciles_with_the_headline(self):
        """The breakdown chart must add up to the number beside it."""
        for preset in ("Growth-stage SaaS", "Dev / test environment", "Enterprise workload"):
            from cloud_cost_analyzer.core.profiles import preset_profile

            analysis = analyze(preset_profile(preset))
            by_category = sum(analysis.plan.savings_by_category().values())
            assert by_category == pytest.approx(analysis.realizable_monthly_savings, abs=0.5)

    def test_service_breakdown_reconciles_with_the_headline(self):
        from cloud_cost_analyzer.core.profiles import preset_profile

        analysis = analyze(preset_profile("Growth-stage SaaS"))
        assert sum(analysis.plan.savings_by_service().values()) == pytest.approx(
            analysis.realizable_monthly_savings, abs=0.02
        )


class TestExclusiveGroups:
    def test_only_the_best_alternative_counts(self):
        plan = OptimizationPlan(
            recommendations=(
                rec("reserved", "EC2", 40.0, "ec2:term"),
                rec("spot", "EC2", 70.0, "ec2:term"),
                rec("savings_plan", "EC2", 28.0, "ec2:term"),
            ),
            service_costs={"EC2": 100.0},
        )
        assert plan.realizable_monthly_savings == 70.0
        assert plan.headline_monthly_savings == 138.0

    def test_standalone_recommendations_compound(self):
        """Two changes to one service act on what the other leaves behind."""
        plan = OptimizationPlan(
            recommendations=(rec("a", "S3", 10.0), rec("b", "S3", 15.0)),
            service_costs={"S3": 100.0},
        )
        # 1 - (1 - 0.10)(1 - 0.15) = 0.235
        assert plan.realizable_monthly_savings == pytest.approx(23.5, abs=0.01)

    def test_different_groups_are_independent(self):
        plan = OptimizationPlan(
            recommendations=(
                rec("term_a", "EC2", 40.0, "ec2:term"),
                rec("term_b", "EC2", 20.0, "ec2:term"),
                rec("shape_a", "EC2", 30.0, "ec2:shape"),
                rec("shape_b", "EC2", 10.0, "ec2:shape"),
            ),
            service_costs={"EC2": 500.0},
        )
        # Best of each group (40 and 30) compounded over a $500 service.
        assert plan.realizable_monthly_savings == pytest.approx(67.6, abs=0.01)

    def test_compounding_is_bounded_by_the_service_cost(self):
        """No clamping needed - the multiplicative form cannot exceed 100%."""
        plan = OptimizationPlan(
            recommendations=(rec("a", "S3", 80.0), rec("b", "S3", 80.0)),
            service_costs={"S3": 100.0},
        )
        # 1 - 0.2 x 0.2 = 0.96, not the 160% a naive sum would report.
        assert plan.realizable_monthly_savings == pytest.approx(96.0, abs=0.01)
        assert plan.realizable_monthly_savings < 100.0

    def test_a_total_replacement_saves_the_whole_service(self):
        plan = OptimizationPlan(
            recommendations=(rec("delete", "ELB", 50.0),),
            service_costs={"ELB": 50.0},
        )
        assert plan.realizable_monthly_savings == 50.0

    def test_a_service_with_no_cost_saves_nothing(self):
        plan = OptimizationPlan(
            recommendations=(rec("a", "LAMBDA", 25.0),),
            service_costs={"LAMBDA": 0.0},
        )
        assert plan.realizable_monthly_savings == 0.0

    def test_real_analysis_never_double_counts_ec2_terms(self):
        analysis = analyze(UsageProfile())
        selected_groups = [r.exclusive_group for r in analysis.plan.selected() if r.exclusive_group]
        assert len(selected_groups) == len(set(selected_groups))


class TestRanking:
    def test_priorities_are_dense_and_ordered(self):
        analysis = analyze(UsageProfile())
        priorities = [r.priority for r in analysis.plan.recommendations]
        assert priorities == list(range(1, len(priorities) + 1))

    def test_effort_and_risk_discount_the_ranking_score(self):
        easy = rec("easy", "EC2", 100.0, effort=Effort.LOW, risk=Risk.LOW, confidence=1.0)
        hard = rec("hard", "EC2", 100.0, effort=Effort.HIGH, risk=Risk.HIGH, confidence=1.0)
        assert easy.score > hard.score

    def test_quick_wins_are_low_effort_and_low_risk(self):
        analysis = analyze(UsageProfile())
        for r in analysis.plan.quick_wins():
            assert r.effort is Effort.LOW and r.risk is Risk.LOW


class TestRules:
    def test_idle_load_balancer_is_flagged(self):
        analysis = analyze(profile_with(ELB={"target_count": 0, "lcu_per_hour": 0.0}))
        assert any(r.id == "elb.idle" for r in analysis.plan.recommendations)

    def test_unattached_volume_is_flagged_as_waste(self):
        analysis = analyze(profile_with(EBS={"attached": False}))
        found = next((r for r in analysis.plan.recommendations if r.id == "ebs.unattached"), None)
        assert found is not None
        assert found.category is Category.WASTE

    def test_nonprod_running_24x7_gets_a_scheduling_finding(self):
        analysis = analyze(
            profile_with(EC2={"environment": "development", "hours_per_month": 730})
        )
        assert any(r.id == "ec2.schedule" for r in analysis.plan.recommendations)

    def test_production_workload_gets_no_scheduling_finding(self):
        analysis = analyze(profile_with(EC2={"environment": "production", "hours_per_month": 730}))
        assert not any(r.id == "ec2.schedule" for r in analysis.plan.recommendations)

    def test_low_utilization_triggers_rightsizing(self):
        analysis = analyze(
            profile_with(EC2={"instance_type": "m5.2xlarge", "cpu_utilization_pct": 8,
                              "memory_utilization_pct": 15})
        )
        assert any(r.id == "ec2.rightsize" for r in analysis.plan.recommendations)

    def test_healthy_utilization_does_not_trigger_rightsizing(self):
        analysis = analyze(
            profile_with(EC2={"cpu_utilization_pct": 72, "memory_utilization_pct": 68})
        )
        assert not any(r.id == "ec2.rightsize" for r in analysis.plan.recommendations)

    def test_gp2_volumes_are_told_to_move_to_gp3(self):
        analysis = analyze(profile_with(EBS={"volume_type": "gp2"}))
        assert any(r.id == "ebs.gp3" for r in analysis.plan.recommendations)

    def test_gp3_volumes_are_not(self):
        analysis = analyze(profile_with(EBS={"volume_type": "gp3"}))
        assert not any(r.id == "ebs.gp3" for r in analysis.plan.recommendations)

    def test_committed_ec2_gets_no_commitment_finding(self):
        analysis = analyze(profile_with(EC2={"pricing_model": "RESERVED_3YR_ALL_UPFRONT"}))
        assert not any(r.id.startswith("ec2.commitment") for r in analysis.plan.recommendations)

    def test_advisory_findings_carry_no_savings(self):
        analysis = analyze(
            profile_with(RDS={"multi_az": False, "environment": "production",
                              "instance_type": "db.m5.xlarge"})
        )
        advisory = [r for r in analysis.plan.recommendations if r.category is Category.RELIABILITY]
        assert advisory
        assert all(r.monthly_savings == 0 for r in advisory)

    def test_every_recommendation_has_actionable_steps(self):
        analysis = analyze(UsageProfile())
        for r in analysis.plan.recommendations:
            assert r.steps, f"{r.id} has no implementation steps"
            assert r.rationale, f"{r.id} has no rationale"

    def test_recommendation_ids_are_unique(self):
        analysis = analyze(UsageProfile())
        ids = [r.id for r in analysis.plan.recommendations]
        assert len(ids) == len(set(ids))

    def test_a_broken_rule_does_not_sink_the_analysis(self):
        from cloud_cost_analyzer.core.cost_model import CostReport
        from cloud_cost_analyzer.optimizer.engine import OptimizerEngine

        def exploding_rule(ctx):
            raise RuntimeError("boom")

        engine = OptimizerEngine(rules=[exploding_rule])
        plan = engine.build_plan(UsageProfile(), CostReport(region="us-east-1", currency="USD", services=()))
        assert plan.recommendations == ()


IDLE_ESTATE = dict(
    EC2={"hours_per_month": 0, "instance_count": 0},
    EBS={"size_gb": 1, "used_gb": 0, "volume_count": 0, "snapshot_gb": 0},
    S3={"storage_gb": 0, "put_requests": 0, "get_requests": 0, "data_transfer_gb": 0,
        "object_count": 0, "incomplete_multipart_gb": 0},
    LAMBDA={"requests_per_month": 0},
    RDS={"hours_per_month": 0, "storage_gb": 20, "backup_retention_days": 0},
    ELB={"hours_per_month": 0, "lb_count": 0},
    CLOUDFRONT={"data_transfer_gb": 0, "requests": 0},
)


class TestZeroUsage:
    def test_stopped_estate_still_bills_storage(self):
        """A stopped RDS instance keeps billing its volume - that is real AWS behaviour."""
        analysis = analyze(profile_with(**IDLE_ESTATE))
        assert analysis.report.cost_of("EC2") == 0
        assert analysis.report.cost_of("ELB") == 0
        assert analysis.report.cost_of("RDS") == pytest.approx(20 * 0.115, abs=0.01)

    def test_genuinely_empty_estate_costs_nothing(self):
        empty = profile_with(**{**IDLE_ESTATE, "RDS": {"hours_per_month": 0, "storage_gb": 0,
                                                       "backup_retention_days": 0}})
        analysis = analyze(empty)
        assert analysis.total_monthly_cost == 0
        assert analysis.realizable_monthly_savings == 0
        assert analysis.efficiency_score == 100

    def test_idle_estate_produces_no_impossible_savings(self):
        analysis = analyze(profile_with(**IDLE_ESTATE))
        assert analysis.realizable_monthly_savings <= analysis.total_monthly_cost + 0.01
