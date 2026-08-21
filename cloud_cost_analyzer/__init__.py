"""CloudLens - AWS cost analysis and optimization.

Public entry point::

    from cloud_cost_analyzer import UsageProfile, analyze

    analysis = analyze(UsageProfile())
    print(analysis.total_monthly_cost, analysis.realizable_monthly_savings)
"""

from cloud_cost_analyzer.core.engine import Analysis, AnalysisEngine, analyze
from cloud_cost_analyzer.core.settings import Settings, get_settings
from cloud_cost_analyzer.core.usage import UsageProfile

__version__ = "2.0.0"
__all__ = [
    "analyze",
    "Analysis",
    "AnalysisEngine",
    "UsageProfile",
    "Settings",
    "get_settings",
    "__version__",
]
