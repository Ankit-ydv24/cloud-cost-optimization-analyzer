"""Runs the rule set and assembles an :class:`OptimizationPlan`."""

from __future__ import annotations

import logging

from cloud_cost_analyzer.core.cost_model import CostReport
from cloud_cost_analyzer.core.pricing import PricingCatalog, load_catalog
from cloud_cost_analyzer.core.usage import UsageProfile
from cloud_cost_analyzer.optimizer.models import OptimizationPlan, Recommendation
from cloud_cost_analyzer.optimizer.rules import RULES, RuleContext

log = logging.getLogger(__name__)


class OptimizerEngine:
    """Evaluates every registered rule against a priced report."""

    def __init__(self, catalog: PricingCatalog | None = None, rules=None):
        self.catalog = catalog or load_catalog()
        self.rules = list(rules) if rules is not None else list(RULES)

    def build_plan(self, profile: UsageProfile, report: CostReport) -> OptimizationPlan:
        ctx = RuleContext(profile=profile, report=report, catalog=self.catalog)
        found: list[Recommendation] = []
        seen: set[str] = set()

        for rule_fn in self.rules:
            try:
                for rec in rule_fn(ctx):
                    if rec.id in seen:
                        log.warning("Duplicate recommendation id %r from %s", rec.id, rule_fn.__name__)
                        continue
                    if rec.monthly_savings < 0:
                        continue
                    seen.add(rec.id)
                    found.append(rec)
            except Exception:  # noqa: BLE001 - a broken rule must not sink the analysis
                log.exception("Optimizer rule %s failed", rule_fn.__name__)

        service_costs = {svc.service: svc.monthly_cost for svc in report.services}
        # GLOBAL findings are not attributable to one service; cap them at the estate total.
        service_costs["GLOBAL"] = report.total_monthly_cost

        return OptimizationPlan(recommendations=tuple(found), service_costs=service_costs)
