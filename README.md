<div align="center">

# CloudLens

### AWS Cost & Optimization Analyzer

Model an AWS estate, price it line by line, and get an optimization plan where
every dollar of claimed saving traces back to the number that produced it.

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/streamlit-1.49%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Tests](https://img.shields.io/badge/tests-206%20passing-0ca30c)](#testing)
[![Ruff](https://img.shields.io/badge/lint-ruff-261230?logo=ruff&logoColor=white)](https://docs.astral.sh/ruff/)
[![License](https://img.shields.io/badge/license-MIT-blue)](#license)

![CloudLens dashboard](docs/images/overview.png)

</div>

---

## Table of contents

- [The problem](#the-problem)
- [What CloudLens does](#what-cloudlens-does)
- [The savings model](#the-savings-model)
- [Quick start](#quick-start)
- [Screenshots](#screenshots)
- [Use cases](#use-cases)
- [Project structure](#project-structure)
- [Command line](#command-line)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Testing](#testing)
- [Roadmap](#roadmap)
- [Limitations](#limitations)
- [License](#license)

---

## The problem

Most cloud cost tools fail in one of three ways.

**They add up numbers that cannot both happen.** "Switch to Reserved Instances:
save $470" and "move to Spot: save $980" describe the *same* instance-hours. Add
them and you report savings larger than the bill.

**They ignore the inputs that actually decide the answer.** Cost alone cannot
tell you an instance is oversized. Utilisation can. Without it, "rightsizing"
advice is a guess dressed up as analysis.

**They quote one region's prices for every region.** AWS storage, compute and
data-transfer premiums differ *independently* by region — a storage-heavy estate
and a compute-heavy estate should get different answers when you compare
regions.

CloudLens is built so none of those are possible.

---

## What CloudLens does

### Prices seven services properly

| Service | Modelled dimensions |
|---|---|
| **EC2** | 36 instance types, 7 purchase terms, Windows licensing broken out per vCPU, duty cycle |
| **EBS** | 7 volume types at their own $/GB, gp3's included IOPS/throughput baseline, io2 tiered IOPS, snapshots |
| **S3** | 7 storage classes, graduated storage tiers, per-class request rates, retrieval fees, Intelligent-Tiering monitoring |
| **Lambda** | x86 vs arm64 rates, free tier as a *credit*, provisioned concurrency |
| **RDS** | 16 instance classes, engine licence multipliers, Multi-AZ, storage type + provisioned IOPS, backup overage |
| **ELB** | ALB / NLB / GWLB / CLB at real list rates, capacity units vs data processed |
| **CloudFront** | Tiered edge egress, price classes, HTTP/HTTPS split, invalidations, cache-miss origin fetches |

Every service returns **line items that sum exactly to its total** — so a
breakdown chart can never disagree with the number beside it.

### Finds savings that survive scrutiny

**29 rules** across 8 categories — Purchasing, Rightsizing, Storage tiering,
Waste elimination, Architecture, Scheduling, Networking, Reliability. Each rule
reads utilisation, environment tags and attachment state, then emits a
recommendation carrying:

- a dollar figure **computed from the priced model**, never parsed from text
- a rationale citing the numbers that triggered it
- effort, risk and confidence ratings
- concrete implementation steps
- the evidence behind it, inspectable in the UI

### Generates a real report

A formatted **PDF** with KPI tiles, vector charts, the full recommendation list
with steps, and a methodology section. Add a **Gemini or Claude** narrative if
you have a key — or don't, and the built-in deterministic analyst writes the
same structured report from the same data.

### Never breaks

| Failure | Behaviour |
|---|---|
| No API key | Built-in analyst writes the report; result flagged `degraded` with the reason |
| LLM request fails | Same fallback, same flag |
| No AWS credentials | Falls back to the bundled catalog, tells the user in the UI |
| A calculator raises | That service is dropped into `Analysis.errors`; the report still renders |
| A rule raises | Logged and skipped; every other rule still runs |
| A view raises | Inline error in that tab only; the rest of the app keeps working |

---

## The savings model

This is the part most cost tools get wrong, so it is worth being explicit.

### 1. Alternatives count once

"Buy a 1-year Savings Plan", "buy a 3-year RI" and "move to Spot" all address
the same instance-hours. They share an `exclusive_group`, and only the strongest
survives into the total.

### 2. Compatible changes compound — they do not add

Moving an instance to Spot (−70%) **and** stopping it outside business hours
(−64% of its hours) does not save 134% of that instance's bill. The second
change acts on what the first one left behind:

```
saving = 1 − (1 − 0.70) × (1 − 0.64) = 89%
```

Every surviving recommendation becomes a fraction of its service's cost,
combined as `1 − Π(1 − fraction)`. That form is **bounded by 100% by
construction** — no clamping needed, and a service can never be reported as
saving more than it costs.

A worked example from the bundled dev/test profile:

| Service | Cost | Naive sum | Composed | Why |
|---|---:|---:|---:|---|
| EC2 | $1,401.60 | $2,576.64 | **$1,325.57** | Spot + schedule + downsize compound to 94.6% |
| EBS | $215.00 | $285.00 | **$215.00** | Volume is unattached — deleting it saves all of it |
| RDS | $295.66 | $480.36 | **$264.70** | Schedule + Single-AZ + Graviton compound to 89.5% |

The UI shows **both** figures and explains the gap, rather than quietly
presenting the bigger one.

---

## Quick start

### Requirements

- Python **3.10+**
- No AWS account, credentials or API keys required to run

### Install and run

```bash
git clone https://github.com/Ankit-ydv24/cloud-cost-optimization-analyzer.git
cd cloud-cost-optimization-analyzer

python -m venv .venv
.venv\Scripts\activate           # Windows
# source .venv/bin/activate      # macOS / Linux

pip install -r requirements.txt
streamlit run app.py
```

Opens on <http://localhost:8501>.

The app loads a realistic **growth-stage SaaS** profile immediately, so there is
something meaningful on screen before you touch a single control. Five built-in
workload profiles are available in the sidebar:

| Profile | Demonstrates |
|---|---|
| **Startup (small SaaS)** | One web tier, small database, modest traffic |
| **Growth-stage SaaS** | Multi-AZ production, heavy CDN, a serverless layer |
| **Enterprise workload** | Windows licensing, SQL Server, io1 volumes, Classic LBs |
| **Dev / test environment** | The classic waste case — 24/7 non-prod, unattached disks, idle LBs |
| **Data pipeline** | Batch compute, deep-archive storage, minimal edge delivery |

### Optional extras

```bash
pip install boto3                    # live AWS Price List API lookups
pip install google-generativeai      # Gemini-authored reports
pip install anthropic                # Claude-authored reports
pip install -r requirements-dev.txt  # pytest, ruff, playwright
```

API keys go in `.streamlit/secrets.toml` (copy the provided `.example`) or your
environment. **Neither is required** — the built-in analyst covers report
generation offline.

---

## Screenshots

<table>
<tr>
<td width="50%"><b>Services</b> — line items, unit derivations, operational signals</td>
<td width="50%"><b>Optimize</b> — every finding, filterable, with steps and evidence</td>
</tr>
<tr>
<td><img src="docs/images/services.png" alt="Services tab"></td>
<td><img src="docs/images/optimize.png" alt="Optimize tab"></td>
</tr>
<tr>
<td width="50%"><b>Plan</b> — forecast with phased realisation, budget gap closure</td>
<td width="50%"><b>Compare</b> — what-if scenarios and region placement</td>
</tr>
<tr>
<td><img src="docs/images/plan.png" alt="Plan tab"></td>
<td><img src="docs/images/compare.png" alt="Compare tab"></td>
</tr>
<tr>
<td width="50%"><b>AI Report</b> — structured FinOps narrative with an action plan</td>
<td width="50%"><b>Export</b> — PDF, CSV, JSON, Markdown, re-importable profile</td>
</tr>
<tr>
<td><img src="docs/images/ai-report.png" alt="AI Report tab"></td>
<td><img src="docs/images/export.png" alt="Export tab"></td>
</tr>
</table>

---

## Use cases

### FinOps review

Model your estate, hand stakeholders the PDF. The recommendation list carries
effort, risk and implementation steps, so it is a work plan rather than a wish
list. The **Optimize** tab groups findings into *this week / this month / this
quarter* by effort.

### Pre-migration sizing

Price a workload before it exists. Compare instance families, purchase terms and
storage classes without deploying anything, then export the profile as JSON so
the assumptions live in version control beside the Terraform.

### Budget defence

Set a monthly ceiling on the **Plan** tab. If you are over, CloudLens builds the
cheapest path back under it from your actual recommendations, easiest first, and
says plainly when the gap cannot be closed by tuning alone:

> Over budget by $3,036.90/month. Optimisation recovers $2,986.17; the remaining
> $50.73 needs a scope decision, not a tuning decision.

### CI cost gating

Fail a pipeline when projected spend exceeds budget:

```yaml
- name: Check projected AWS spend
  run: python -m cloud_cost_analyzer check --profile infra/usage.json --budget 5000
```

### Region and architecture decisions

Re-price the **whole profile** in 14 regions — not one blended multiplier, so
the answer reflects your actual compute/storage/transfer mix. Carbon intensity
is shown alongside cost.

### Teaching and interviews

The pricing model is explicit and inspectable: every line item shows its
derivation (`20,976 GB × $0.082441`), which makes it a genuinely useful way to
learn how AWS billing composes.

---

## Project structure

```
cloud-cost-optimization-analyzer/
│
├── app.py                          # Streamlit entry point (thin wrapper)
├── pyproject.toml                  # Packaging, pytest, ruff and coverage config
├── requirements.txt                # Runtime dependencies
├── requirements-dev.txt            # + pytest, ruff, playwright
├── sample_usage.json               # Example importable usage profile
│
├── .streamlit/
│   ├── config.toml                 # Dark theme matching the app palette
│   └── secrets.toml.example        # Template for API keys (gitignored when real)
│
├── cloud_cost_analyzer/
│   │
│   ├── core/                       # ── Domain layer (imports nothing above it)
│   │   ├── settings.py             #    Env-driven configuration
│   │   ├── usage.py                #    Usage dataclasses + validation
│   │   ├── cost_model.py           #    CostLineItem, ServiceCost, CostReport
│   │   ├── pricing.py              #    Region-aware catalog + AWS API adapter
│   │   ├── profiles.py             #    The five built-in workload profiles
│   │   └── engine.py               #    AnalysisEngine — the one pipeline
│   │
│   ├── calculators/                # ── One module per service
│   │   ├── ec2.py  ebs.py  s3.py
│   │   ├── lambda_calc.py  rds.py
│   │   ├── elb.py  cloudfront.py
│   │   └── __init__.py             #    CALCULATORS registry
│   │
│   ├── optimizer/                  # ── Recommendation engine
│   │   ├── models.py               #    Recommendation, OptimizationPlan, composition
│   │   ├── rules.py                #    29 rules registered via @rule
│   │   └── engine.py               #    Runs rules, builds the plan
│   │
│   ├── analytics/                  # ── Downstream analysis
│   │   ├── forecast.py             #    Phased-realisation projections
│   │   ├── budget.py               #    Tracking + gap-closure planning
│   │   ├── scenarios.py            #    What-if modelling
│   │   └── regions.py              #    Multi-region re-pricing
│   │
│   ├── ai/                         # ── Report generation
│   │   ├── models.py               #    AIReport, ReportSection, ActionItem
│   │   ├── context.py              #    Compact model-facing payload
│   │   ├── providers.py            #    Gemini / Anthropic / built-in analyst
│   │   └── advisor.py              #    Selection, caching, graceful degradation
│   │
│   ├── reporting/                  # ── Output
│   │   ├── pdf.py                  #    ReportLab executive PDF
│   │   └── exporters.py            #    JSON / CSV / Markdown / ZIP bundle
│   │
│   ├── ui/                         # ── Presentation (no business logic)
│   │   ├── theme.py                #    Design tokens + validated palette
│   │   ├── charts.py               #    Plotly builders with house rules
│   │   ├── components.py           #    Cards, KPI tiles, recommendation cards
│   │   ├── state.py                #    Session state + cached analysis
│   │   ├── sidebar.py              #    All usage inputs
│   │   ├── app.py                  #    Shell, tabs, error boundaries
│   │   └── views/                  #    One module per tab
│   │       ├── overview.py  services.py  optimize.py
│   │       ├── planning.py  compare.py
│   │       └── report.py  export.py
│   │
│   ├── data/
│   │   └── pricing_catalog.json    # 14 regions, all service rates
│   │
│   └── cli.py                      # CLI (no Streamlit dependency)
│
├── tests/                          # 206 tests
│   ├── test_pricing.py             #    Tier maths, region awareness
│   ├── test_calculators.py         #    Sum-to-total invariant, per-service behaviour
│   ├── test_optimizer.py           #    Savings composition invariants, rule firing
│   ├── test_analytics.py           #    Forecast, budget, scenarios, AI, exports
│   └── test_ui.py                  #    Rendering helpers, palette, full app render
│
└── docs/
    ├── ARCHITECTURE.md             # Layering, invariants, extension guides
    ├── DEPLOYMENT.md               # Docker, Streamlit Cloud, CI, IAM
    └── images/                     # Screenshots used in this README
```

**~9,400 lines** in the package, **~1,200 lines** of tests.

---

## Command line

The CLI has **no Streamlit dependency**, so it runs anywhere Python does.

```bash
# Human-readable summary
python -m cloud_cost_analyzer analyze --preset "Enterprise workload"

# Full analysis as JSON
python -m cloud_cost_analyzer analyze --profile prod.json --json

# Generate reports
python -m cloud_cost_analyzer report --format pdf --ai -o report.pdf
python -m cloud_cost_analyzer report --format markdown --region eu-west-1

# Project spend over time
python -m cloud_cost_analyzer forecast --months 24 --growth 6

# List regions and their price multipliers
python -m cloud_cost_analyzer regions

# Gate a pipeline on a budget
python -m cloud_cost_analyzer check --profile prod.json --budget 5000
```

<details>
<summary><b>Example <code>analyze</code> output</b></summary>

```
==================================================================
  AWS Cost Analysis - us-east-1
==================================================================
  Monthly cost         $      6,036.90
  Annual run-rate      $     72,442.80
  Recoverable / month  $      2,549.66  (42.2%)
  Optimised floor      $      3,487.24
  Efficiency score                  58/100
------------------------------------------------------------------
  SERVICE             MONTHLY    SHARE   TOP DRIVER
  CLOUDFRONT    $    2,545.08    42.2%   Edge data transfer out
  EC2           $      840.96    13.9%   Compute
  RDS           $      736.28    12.2%   Instance hours
  LAMBDA        $      590.14     9.8%   Duration (GB-seconds)
  S3            $      511.70     8.5%   Storage
  EBS           $      420.00     7.0%   Provisioned storage
  ELB           $      392.74     6.5%   LCU hours
------------------------------------------------------------------
  26 recommendations (10 quick wins)
   1. [Medium]      $470.94/mo  Move EC2 to Reserved 3yr (all upfront)
   2. [Medium]      $415.80/mo  Raise cache hit ratio from 74% to 95%
   3. [Low   ]      $235.47/mo  Move EC2 to Compute Savings Plan 1yr
   ...
==================================================================
```

</details>

### Exit codes

| Code | Meaning |
|:---:|---|
| `0` | Success / within budget |
| `2` | Invalid input (bad path, malformed profile, failed validation) |
| `3` | Over budget |

---

## Configuration

Everything is environment-driven. Nothing needs editing to deploy.

| Variable | Default | Purpose |
|---|---|---|
| `CCA_REGION` | `us-east-1` | Default region |
| `CCA_LIVE_PRICING` | `false` | Query the AWS Price List API instead of the catalog |
| `CCA_PRICING_API_REGION` | `us-east-1` | Endpoint region for the pricing API |
| `CCA_CACHE_PATH` | `.cache/price_cache.json` | Where live prices are cached |
| `CCA_CACHE_TTL` | `86400` | Cache lifetime in seconds |
| `CCA_CURRENCY` | `USD` | Reporting currency label |
| `CCA_AI_PROVIDER` | `auto` | `auto` / `gemini` / `anthropic` / `heuristic` |
| `CCA_AI_TIMEOUT` | `60` | LLM request timeout (seconds) |
| `CCA_AI_MAX_TOKENS` | `4000` | Maximum report length |
| `CCA_LOG_LEVEL` | `INFO` | Logging verbosity |
| `GEMINI_API_KEY` | — | Enables Gemini |
| `GEMINI_MODEL` | auto-detected | Pin a specific Gemini model |
| `ANTHROPIC_API_KEY` | — | Enables Claude |
| `ANTHROPIC_MODEL` | `claude-sonnet-5` | Pin a specific Claude model |

> **Live pricing is session-scoped.** The sidebar toggle writes to Streamlit
> session state, not `os.environ` — so on a shared deployment one viewer's
> choice cannot change what another viewer sees. Missing credentials fall back
> to the catalog with a visible notice.

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for Docker, Streamlit Cloud, CI
and the (read-only) IAM policy.

---

## Architecture

One pipeline serves every surface, so the dashboard, the PDF, the CSVs and the
CLI cannot disagree:

```
UsageProfile ──▶ AnalysisEngine ──▶ Analysis ──▶ views / exporters / CLI
                      │                 │
                      ├─ calculators ───┤  CostReport       (what it costs)
                      └─ optimizer ─────┘  OptimizationPlan (what to change)
```

```python
from cloud_cost_analyzer import UsageProfile, analyze

analysis = analyze(UsageProfile(region="eu-west-1"))
print(analysis.total_monthly_cost)             # 6036.9
print(analysis.realizable_monthly_savings)     # 2549.66
print(analysis.efficiency_score)               # 58
```

### Invariants enforced by tests

- **A service's cost equals the sum of its line items.** `monthly_cost` is a
  derived property. Values that are not costs (Lambda's free-tier benefit) are
  carried separately as `free_tier_credit`.
- **Reported savings never exceed the bill**, by construction rather than by
  clamping.
- **A partial failure stays partial** — one broken service, rule or view never
  takes down the report.
- **Degradation is visible** — fallbacks are always labelled.

### Visualization rules

Encoded in `ui/charts.py` so no view has to remember them: one y-axis per chart;
colour identifies the entity and never its rank; a categorical palette validated
for colour-vision deficiency against the app's own dark surface; status colours
reserved and never reused as series colours; thin marks and hairline grids;
selective direct labels; and **every chart ships a table twin**.

Full detail in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), including guides
for adding a service or a rule.

---

## Testing

```bash
pip install -r requirements-dev.txt
pytest                # 206 tests
ruff check .
pytest --cov          # coverage report
```

| Suite | Covers |
|---|---|
| `test_pricing.py` | Graduated tier maths, region multipliers, lookup contracts |
| `test_calculators.py` | The sum-to-total invariant on **every** service, per-service pricing behaviour |
| `test_optimizer.py` | Savings composition, exclusive groups, rule firing conditions |
| `test_analytics.py` | Forecast/budget/scenario/region behaviour, AI fallback, export integrity |
| `test_ui.py` | Markdown escaping, palette contracts, chart specs, full Streamlit render of every preset |

The UI suite runs the **real Streamlit script end to end** via `AppTest` and
asserts zero exceptions and zero view errors across all seven tabs, for all five
workload profiles.

---

## Roadmap

- [ ] Import real usage from AWS Cost and Usage Reports
- [ ] More services: ECS/Fargate, EKS, DynamoDB, ElastiCache, OpenSearch
- [ ] Multi-account / Organizations rollup with per-account attribution
- [ ] Commitment coverage and utilisation analysis for existing RIs/Savings Plans
- [ ] Historical tracking so recommendations can be marked done and verified
- [ ] Slack/Teams digest of budget state

---

## Limitations

These estimates use **AWS public list prices** and are for planning, not
billing.

- Enterprise Discount Programs, private pricing and existing commitments are not
  reflected.
- Account-level free-tier state is not known; free tiers are applied as
  published.
- Utilisation-driven findings are only as good as the utilisation you enter —
  **validate against 30 days of CloudWatch data before acting**.
- Region comparison does not include the one-off cost of moving data between
  regions, which can erase the saving on chatty workloads.
- Catalog prices were captured **2026-02**. Enable live pricing for current
  rates.

---

## License

MIT — see [`LICENSE`](LICENSE).

<div align="center">
<sub>Built by <a href="https://github.com/Ankit-ydv24">Ankit-ydv24</a> · Not a billing document</sub>
</div>
