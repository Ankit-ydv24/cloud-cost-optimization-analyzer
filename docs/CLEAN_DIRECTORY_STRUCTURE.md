# Cloud Cost Optimization Analyzer - Clean Directory Structure

This is the recommended clean structure for this project.

```
CLOUD COST OPTIMIZATION ANALYZER/
  app.py
  config.py
  requirements.txt
  sample_prices.json
  sample_usage.json
  price_cache.json
  test_foundation.py

  ai/
    __init__.py
    ai_advisor.py

  budgets/
    __init__.py
    budget_analyzer.py

  cloud_cost_analyzer/
    __init__.py

    calculators/
      __init__.py
      ec2.py
      ebs.py
      s3.py
      rds.py
      elb.py
      cloudfront.py
      lambda_calc.py

    core/
      __init__.py
      aggregator.py
      aws_pricing_client.py
      cost_model.py
      pricing_catalog.py
      usage_schema.py

    optimizer/
      __init__.py
      idle_detector.py
      optimizer.py

    reporting/
      __init__.py

  forecasting/
    __init__.py
    forecast_engine.py

  regions/
    __init__.py
    region_comparator.py

  scenarios/
    __init__.py
    scenario_manager.py

  docs/
    CLEAN_DIRECTORY_STRUCTURE.md

  .gitignore
```

## Notes
- Ignore or keep out of version control: `.venv/`, `__pycache__/`, temporary files.
- Main app entry: `app.py` (Streamlit UI).
- Core package: `cloud_cost_analyzer/`.
