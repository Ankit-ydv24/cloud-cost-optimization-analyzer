"""Calculators: the sum-to-total invariant plus per-service pricing behaviour."""

from __future__ import annotations

import pytest

from cloud_cost_analyzer.calculators import CALCULATORS
from cloud_cost_analyzer.core.pricing import PricingClient
from cloud_cost_analyzer.core.usage import (
    CloudFrontUsage,
    EBSUsage,
    EC2Usage,
    ELBUsage,
    LambdaUsage,
    RDSUsage,
    S3Usage,
    UsageProfile,
)


@pytest.fixture(scope="module")
def client():
    return PricingClient()


class TestSumInvariant:
    """The invariant the whole reporting layer rests on."""

    @pytest.mark.parametrize("service", list(CALCULATORS))
    def test_line_items_sum_to_monthly_cost(self, client, service):
        usage = UsageProfile().usages[service]
        cost = CALCULATORS[service](usage, client)
        assert sum(i.amount for i in cost.line_items) == pytest.approx(cost.monthly_cost, abs=0.02)

    @pytest.mark.parametrize("service", list(CALCULATORS))
    def test_breakdown_sums_to_monthly_cost(self, client, service):
        usage = UsageProfile().usages[service]
        cost = CALCULATORS[service](usage, client)
        assert sum(cost.breakdown.values()) == pytest.approx(cost.monthly_cost, abs=0.02)

    @pytest.mark.parametrize("service", list(CALCULATORS))
    def test_annual_is_twelve_times_monthly(self, client, service):
        usage = UsageProfile().usages[service]
        cost = CALCULATORS[service](usage, client)
        assert cost.annual_cost == pytest.approx(cost.monthly_cost * 12, abs=0.02)

    @pytest.mark.parametrize("service", list(CALCULATORS))
    def test_never_negative(self, client, service):
        usage = UsageProfile().usages[service]
        cost = CALCULATORS[service](usage, client)
        assert cost.monthly_cost >= 0
        assert all(i.amount >= 0 for i in cost.line_items)


class TestEC2:
    def test_cost_scales_with_instance_count(self, client):
        one = CALCULATORS["EC2"](EC2Usage(instance_count=1), client).monthly_cost
        four = CALCULATORS["EC2"](EC2Usage(instance_count=4), client).monthly_cost
        # Totals are rounded to cents, so scaling is linear to within a cent.
        assert four == pytest.approx(one * 4, abs=0.02)

    def test_cost_scales_with_hours(self, client):
        full = CALCULATORS["EC2"](EC2Usage(hours_per_month=730), client).monthly_cost
        half = CALCULATORS["EC2"](EC2Usage(hours_per_month=365), client).monthly_cost
        assert half == pytest.approx(full / 2, abs=0.01)

    def test_zero_hours_costs_nothing(self, client):
        assert CALCULATORS["EC2"](EC2Usage(hours_per_month=0), client).monthly_cost == 0

    def test_commitments_cost_less_than_on_demand(self, client):
        on_demand = CALCULATORS["EC2"](EC2Usage(pricing_model="ON_DEMAND"), client).monthly_cost
        for term in ("SAVINGS_PLAN_1YR", "RESERVED_3YR_ALL_UPFRONT", "SPOT"):
            assert CALCULATORS["EC2"](EC2Usage(pricing_model=term), client).monthly_cost < on_demand

    def test_windows_adds_a_separate_licence_line(self, client):
        cost = CALCULATORS["EC2"](EC2Usage(os="Windows"), client)
        keys = {i.key for i in cost.line_items}
        assert "windows_license" in keys
        assert sum(i.amount for i in cost.line_items) == pytest.approx(cost.monthly_cost, abs=0.02)


class TestEBS:
    def test_volume_types_are_priced_differently(self, client):
        # The old implementation charged $0.08/GB for everything.
        costs = {
            vt: CALCULATORS["EBS"](EBSUsage(volume_type=vt, size_gb=500, iops=0, throughput_mbps=0), client).monthly_cost
            for vt in ("gp2", "gp3", "st1", "sc1")
        }
        assert len(set(costs.values())) == 4
        assert costs["sc1"] < costs["st1"] < costs["gp3"] < costs["gp2"]

    def test_gp3_includes_a_free_iops_baseline(self, client):
        at_baseline = CALCULATORS["EBS"](EBSUsage(volume_type="gp3", iops=3000), client).monthly_cost
        above = CALCULATORS["EBS"](EBSUsage(volume_type="gp3", iops=6000), client).monthly_cost
        assert above > at_baseline
        assert above - at_baseline == pytest.approx(3000 * 0.005, abs=0.01)

    def test_io2_uses_graduated_iops_tiers(self, client):
        low = CALCULATORS["EBS"](EBSUsage(volume_type="io2", iops=32_000), client).monthly_cost
        high = CALCULATORS["EBS"](EBSUsage(volume_type="io2", iops=64_000), client).monthly_cost
        # The second 32k IOPS are cheaper than the first, so cost less than doubles.
        assert high < low * 2

    def test_snapshots_are_billed(self, client):
        without = CALCULATORS["EBS"](EBSUsage(snapshot_gb=0), client).monthly_cost
        with_snaps = CALCULATORS["EBS"](EBSUsage(snapshot_gb=1000), client).monthly_cost
        assert with_snaps - without == pytest.approx(50.0, abs=0.01)


class TestS3:
    def test_archive_classes_cost_less_to_store(self, client):
        standard = CALCULATORS["S3"](S3Usage(storage_class="STANDARD"), client).monthly_cost
        deep = CALCULATORS["S3"](S3Usage(storage_class="DEEP_ARCHIVE"), client).monthly_cost
        assert deep < standard

    def test_intelligent_tiering_charges_per_object_monitoring(self, client):
        few = CALCULATORS["S3"](S3Usage(storage_class="INTELLIGENT_TIERING", object_count=1000), client)
        many = CALCULATORS["S3"](S3Usage(storage_class="INTELLIGENT_TIERING", object_count=50_000_000), client)
        assert many.monthly_cost > few.monthly_cost

    def test_ia_classes_charge_a_retrieval_fee(self, client):
        keys = {i.key for i in CALCULATORS["S3"](S3Usage(storage_class="STANDARD_IA"), client).line_items}
        assert "retrieval" in keys


class TestLambda:
    def test_free_tier_is_a_credit_not_a_line_item(self, client):
        """The old version put free-tier value in the breakdown, so it never summed."""
        cost = CALCULATORS["LAMBDA"](LambdaUsage(), client)
        assert "free_tier_saved" not in {i.key for i in cost.line_items}
        assert cost.free_tier_credit > 0
        assert sum(i.amount for i in cost.line_items) == pytest.approx(cost.monthly_cost, abs=0.02)

    def test_usage_inside_the_free_tier_is_free(self, client):
        tiny = LambdaUsage(requests_per_month=100_000, avg_duration_ms=50, memory_mb=128)
        assert CALCULATORS["LAMBDA"](tiny, client).monthly_cost == 0

    def test_arm64_is_cheaper_than_x86(self, client):
        big = dict(requests_per_month=100_000_000, avg_duration_ms=500, memory_mb=1024)
        x86 = CALCULATORS["LAMBDA"](LambdaUsage(architecture="x86_64", **big), client).monthly_cost
        arm = CALCULATORS["LAMBDA"](LambdaUsage(architecture="arm64", **big), client).monthly_cost
        assert arm < x86

    def test_provisioned_concurrency_adds_cost(self, client):
        without = CALCULATORS["LAMBDA"](LambdaUsage(), client).monthly_cost
        with_pc = CALCULATORS["LAMBDA"](
            LambdaUsage(provisioned_concurrency=10, provisioned_hours=730), client
        ).monthly_cost
        assert with_pc > without


class TestRDS:
    def test_multi_az_roughly_doubles_the_cost(self, client):
        single = CALCULATORS["RDS"](RDSUsage(multi_az=False, backup_retention_days=0), client).monthly_cost
        multi = CALCULATORS["RDS"](RDSUsage(multi_az=True, backup_retention_days=0), client).monthly_cost
        assert multi == pytest.approx(single * 2, rel=0.02)

    def test_licensed_engines_cost_more(self, client):
        mysql = CALCULATORS["RDS"](RDSUsage(engine="MySQL"), client).monthly_cost
        mssql = CALCULATORS["RDS"](RDSUsage(engine="SQL Server"), client).monthly_cost
        assert mssql > mysql

    def test_hours_are_respected(self, client):
        """The old implementation hardcoded 730 hours and ignored the input."""
        full = CALCULATORS["RDS"](RDSUsage(hours_per_month=730), client).monthly_cost
        part = CALCULATORS["RDS"](RDSUsage(hours_per_month=200), client).monthly_cost
        assert part < full

    def test_backups_within_db_size_are_free(self, client):
        short = CALCULATORS["RDS"](RDSUsage(backup_retention_days=7), client)
        assert "backups" not in {i.key for i in short.line_items}
        long = CALCULATORS["RDS"](RDSUsage(backup_retention_days=35), client)
        assert "backups" in {i.key for i in long.line_items}


class TestELB:
    def test_every_type_prices_without_error(self, client):
        for lb_type in ("ALB", "NLB", "CLB", "GWLB"):
            assert CALCULATORS["ELB"](ELBUsage(lb_type=lb_type), client).monthly_cost > 0

    def test_clb_bills_data_processed_instead_of_capacity_units(self, client):
        clb = CALCULATORS["ELB"](ELBUsage(lb_type="CLB", processed_gb=1000), client)
        assert "data_processed" in {i.key for i in clb.line_items}
        assert "capacity_units" not in {i.key for i in clb.line_items}

    def test_zero_traffic_still_costs_the_hourly_rate(self, client):
        idle = CALCULATORS["ELB"](ELBUsage(lcu_per_hour=0, target_count=0), client)
        assert idle.monthly_cost > 0


class TestCloudFront:
    def test_free_tier_covers_a_small_distribution(self, client):
        small = CloudFrontUsage(data_transfer_gb=100, requests=1_000_000, cache_hit_ratio_pct=100)
        assert CALCULATORS["CLOUDFRONT"](small, client).monthly_cost == 0

    def test_cache_misses_add_an_origin_fetch_charge(self, client):
        good = CALCULATORS["CLOUDFRONT"](
            CloudFrontUsage(data_transfer_gb=50_000, cache_hit_ratio_pct=99), client
        ).monthly_cost
        bad = CALCULATORS["CLOUDFRONT"](
            CloudFrontUsage(data_transfer_gb=50_000, cache_hit_ratio_pct=50), client
        ).monthly_cost
        assert bad > good

    def test_restricted_price_class_costs_less(self, client):
        all_edges = CALCULATORS["CLOUDFRONT"](
            CloudFrontUsage(data_transfer_gb=50_000, price_class="PriceClass_All"), client
        ).monthly_cost
        limited = CALCULATORS["CLOUDFRONT"](
            CloudFrontUsage(data_transfer_gb=50_000, price_class="PriceClass_100"), client
        ).monthly_cost
        assert limited < all_edges
