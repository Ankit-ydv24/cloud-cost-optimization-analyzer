# Architecture

## The pipeline

Everything flows through one path. The dashboard, the PDF, the CSV exports and
the CLI all consume the same `Analysis` object, so the number on screen and the
number in the report cannot drift apart.

```
UsageProfile ──▶ AnalysisEngine ──▶ Analysis ──▶ views / exporters / CLI
                      │                 │
                      ├─ calculators ───┤  CostReport       (what it costs)
                      └─ optimizer ─────┘  OptimizationPlan (what to change)
```

`AnalysisEngine.analyze()` validates the profile, prices every service, then
runs the rule set over the priced result. Rules read the *priced* model, which
is why a recommendation can size itself in dollars instead of guessing.

## Layer responsibilities

| Layer | Owns | Must not |
|---|---|---|
| `core/` | Settings, usage schema, price lookup, cost model, engine | Import UI or reporting |
| `calculators/` | Per-service billable line items | Make recommendations |
| `optimizer/` | Rules, recommendation model, plan composition | Re-price anything itself |
| `analytics/` | Forecast, budget, scenarios, regions | Duplicate pricing logic |
| `ai/` | Provider adapters, prompt context, report structure | Compute costs |
| `reporting/` | PDF and data exports | Recompute anything |
| `ui/` | Theme, charts, components, views | Contain business logic |

The dependency direction is strictly downward. `core` imports nothing from the
layers above it, which is what lets the CLI run without Streamlit installed.

## Key invariants

These are enforced by tests, not convention.

**A service's cost equals the sum of its line items.** `ServiceCost.monthly_cost`
is a derived property, so a breakdown chart can never disagree with its own
total. Values that are *not* costs — Lambda's free-tier benefit, CloudFront's
free allowance — are carried as `free_tier_credit`, separately.

**Reported savings never exceed the bill.** Alternatives share an
`exclusive_group` and only the best survives; survivors then compound per
service as `1 - product(1 - fraction)`. See the README for the reasoning.

**A partial failure stays partial.** A calculator that raises drops one service
into `Analysis.errors`. A rule that raises is logged and skipped. A view that
raises shows an inline error in its own tab. None of these blank the page.

**Degradation is visible.** Live pricing that falls back to the catalog says so
in the UI. An AI report produced by the fallback analyst is flagged `degraded`
with the reason attached.

## Adding a service

1. Add a usage dataclass in `core/usage.py` and register it in `USAGE_TYPES`
   and `SERVICE_ORDER`.
2. Add its rates to `data/pricing_catalog.json` and typed accessors in
   `core/pricing.py`.
3. Write `calculators/<service>.py` exposing `calculate(usage, client)` that
   returns a `ServiceCost` built from `CostLineItem` objects.
4. Register it in `calculators/__init__.py::CALCULATORS`.
5. Add rules in `optimizer/rules.py` with the `@rule` decorator.
6. Give it a palette slot in `ui/theme.py::SERVICE_COLORS` and controls in
   `ui/sidebar.py`.

The parametrised tests in `tests/test_calculators.py` pick up the new service
from the registry automatically and will hold it to the sum-to-total invariant.

## Adding a rule

```python
@rule
def my_rule(ctx: RuleContext) -> Iterable[Recommendation]:
    usage, svc = ctx.usage("EC2"), ctx.cost("EC2")
    if not usage or not svc:
        return
    yield Recommendation(
        id="ec2.my_rule",             # unique; duplicates are dropped with a warning
        service="EC2",
        category=Category.RIGHTSIZING,
        title="...",
        rationale="...",              # cite the numbers that triggered it
        monthly_savings=...,          # computed from the priced model, never guessed
        effort=Effort.LOW,
        risk=Risk.LOW,
        confidence=0.85,
        steps=("...",),               # what someone actually does on Monday
        exclusive_group="ec2:instance-shape",  # set if it substitutes another rule
        evidence={"...": ...},        # shown in the UI under the recommendation
    )
```

A finding with no dollar value (reliability, governance) reports
`monthly_savings=0.0` so it never inflates the total but still surfaces.

Rules that are alternatives **must** share an `exclusive_group`. Getting this
wrong is how a cost tool starts claiming savings larger than the bill.

## Pricing modes

`PricingClient` resolves in order: live API, then TTL cache, then the bundled
catalog. Only `ec2_hourly` and `rds_hourly` can hit the network; everything else
reads the catalog directly. Any failure is recorded in `PricingClient.warnings`,
surfaced in the UI, and the run continues on catalog prices.

The catalog itself is region-aware per *dimension* — compute, storage and
transfer carry separate multipliers — so a storage-heavy estate and a
compute-heavy estate get different answers when compared across regions.

## Visualization rules

Encoded in `ui/charts.py` so no view has to remember them:

- One y-axis per chart. Never two scales on one plot.
- Colour identifies the entity, never its rank.
- Categorical palette validated for colour-vision deficiency against the app's
  own dark surface (`ui/theme.py` documents the thresholds); status colours stay
  reserved and are never reused as series colours.
- Thin marks, hairline grid, 2px surface gap between adjacent fills.
- Direct labels used selectively; a legend whenever there are two or more series.
- Every chart ships a table twin via `components.chart(fig, table)`.
