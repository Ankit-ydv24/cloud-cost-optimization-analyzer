"""Pricing catalog: tiering maths, region awareness and lookup contracts."""

from __future__ import annotations

import pytest

from cloud_cost_analyzer.core.pricing import PricingError, Tier, load_catalog, tiered_cost


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


class TestTieredCost:
    def test_zero_quantity_costs_nothing(self):
        total, _ = tiered_cost(0, [Tier(100, 1.0), Tier(None, 0.5)])
        assert total == 0

    def test_stays_within_first_tier(self):
        total, blended = tiered_cost(50, [Tier(100, 1.0), Tier(None, 0.5)])
        assert total == 50.0
        assert blended == 1.0

    def test_spans_tiers_graduated_not_cliff(self):
        # 150 units: 100 @ $1 + 50 @ $0.50 = $125, not 150 @ $0.50.
        total, blended = tiered_cost(150, [Tier(100, 1.0), Tier(None, 0.5)])
        assert total == pytest.approx(125.0)
        assert blended == pytest.approx(125 / 150)

    def test_extends_past_a_bounded_final_tier(self):
        total, _ = tiered_cost(200, [Tier(100, 1.0), Tier(150, 0.5)])
        assert total == pytest.approx(100 + 25 + 25)

    def test_s3_standard_crosses_the_50tb_boundary(self, catalog):
        cheap, _ = catalog.s3_storage_cost(51_200, "STANDARD", "us-east-1")
        dear, _ = catalog.s3_storage_cost(51_201, "STANDARD", "us-east-1")
        assert dear > cheap
        assert dear - cheap < 0.03  # one extra GB at the next tier, not a step change


class TestRegionAwareness:
    def test_premium_region_costs_more_than_base(self, catalog):
        base = catalog.ec2_hourly("m5.large", "us-east-1")
        tokyo = catalog.ec2_hourly("m5.large", "ap-northeast-1")
        assert tokyo > base

    def test_storage_and_compute_multipliers_are_independent(self, catalog):
        info = catalog.region("ap-south-1")
        assert info.compute != info.transfer

    def test_unknown_region_falls_back_to_base(self, catalog):
        assert catalog.region("mars-central-1").code == catalog.base_region

    def test_every_region_prices_every_service_dimension(self, catalog):
        for code in catalog.regions():
            assert catalog.ec2_hourly("t3.medium", code) > 0
            assert catalog.ebs_rates("gp3", code)["gb_month"] > 0
            assert catalog.s3_storage_cost(100, "STANDARD", code)[0] > 0


class TestLookups:
    def test_windows_costs_more_than_linux(self, catalog):
        linux = catalog.ec2_hourly("m5.xlarge", "us-east-1", "Linux")
        windows = catalog.ec2_hourly("m5.xlarge", "us-east-1", "Windows")
        assert windows > linux

    def test_windows_uplift_scales_with_vcpu(self, catalog):
        small = catalog.ec2_hourly("m5.large", "us-east-1", "Windows") - catalog.ec2_hourly(
            "m5.large", "us-east-1", "Linux"
        )
        large = catalog.ec2_hourly("m5.4xlarge", "us-east-1", "Windows") - catalog.ec2_hourly(
            "m5.4xlarge", "us-east-1", "Linux"
        )
        assert large == pytest.approx(small * 8)

    def test_licensed_engines_cost_more(self, catalog):
        mysql = catalog.rds_hourly("db.m5.large", "MySQL", "us-east-1")
        sqlserver = catalog.rds_hourly("db.m5.large", "SQL Server", "us-east-1")
        assert sqlserver > mysql * 2

    def test_graviton_is_cheaper_than_its_x86_equivalent(self, catalog):
        for x86, arm in (("m5.large", "m6g.large"), ("c5.xlarge", "c6g.xlarge")):
            assert catalog.ec2_hourly(arm, "us-east-1") < catalog.ec2_hourly(x86, "us-east-1")

    def test_every_graviton_mapping_resolves(self, catalog):
        for source in catalog.ec2_instance_types():
            target = catalog.ec2_graviton_equivalent(source)
            if target:
                assert catalog.ec2_spec(target).arch == "arm64"

    def test_smaller_instance_has_fewer_vcpus(self, catalog):
        smaller = catalog.ec2_smaller_instance("m5.2xlarge")
        assert smaller is not None
        assert catalog.ec2_spec(smaller).vcpu < catalog.ec2_spec("m5.2xlarge").vcpu

    def test_unknown_instance_type_raises(self, catalog):
        with pytest.raises(PricingError):
            catalog.ec2_spec("t9.gigantic")

    def test_unknown_pricing_model_raises(self, catalog):
        with pytest.raises(PricingError):
            catalog.ec2_term("FREE_FOREVER")

    def test_alb_hourly_matches_published_list_price(self, catalog):
        # The previous implementation used $0.008/hr, roughly a third of the real rate.
        assert catalog.elb_rates("ALB", "us-east-1")["hourly"] == pytest.approx(0.0225)

    def test_every_term_discount_is_a_discount(self, catalog):
        for name, term in catalog.ec2_terms().items():
            assert 0 < term["multiplier"] <= 1.0, name
        for name, term in catalog.rds_terms().items():
            assert 0 < term["multiplier"] <= 1.0, name

    def test_internet_egress_respects_the_free_allowance(self, catalog):
        free, _ = catalog.internet_egress_cost(50, "us-east-1")
        assert free == 0
        billed, _ = catalog.internet_egress_cost(200, "us-east-1")
        assert billed == pytest.approx(100 * 0.09)
