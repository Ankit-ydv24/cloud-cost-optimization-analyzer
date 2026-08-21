"""Built-in workload profiles.

Realistic starting points so the tool says something useful before anyone has
touched a control. Domain data rather than UI data - the CLI reads these too,
and it must not have to import Streamlit to do it.
"""

from __future__ import annotations

from typing import Any

from cloud_cost_analyzer.core.usage import UsageProfile

# --- Workload presets ------------------------------------------------------
# Each preset is a realistic starting point, so the app is useful before the
# user has touched a single control.

PRESETS: dict[str, dict[str, Any]] = {
    "Startup (small SaaS)": {
        "description": "One web tier, a small database, modest traffic.",
        "services": {
            "EC2": {"instance_type": "t3.medium", "hours_per_month": 730, "instance_count": 2,
                    "cpu_utilization_pct": 35, "memory_utilization_pct": 45, "environment": "production"},
            "EBS": {"volume_type": "gp2", "size_gb": 100, "iops": 300, "volume_count": 2,
                    "used_gb": 45, "snapshot_gb": 120},
            "S3": {"storage_gb": 400, "put_requests": 80_000, "get_requests": 600_000,
                   "data_transfer_gb": 120, "storage_class": "STANDARD", "object_count": 900_000,
                   "cold_data_pct": 45, "incomplete_multipart_gb": 4},
            "LAMBDA": {"requests_per_month": 3_000_000, "avg_duration_ms": 180, "memory_mb": 512,
                       "peak_memory_used_mb": 160, "architecture": "x86_64"},
            "RDS": {"instance_type": "db.t3.medium", "engine": "PostgreSQL", "storage_gb": 100,
                    "multi_az": False, "cpu_utilization_pct": 28, "backup_retention_days": 7,
                    "environment": "production"},
            "ELB": {"lb_type": "ALB", "hours_per_month": 730, "lcu_per_hour": 1.8, "lb_count": 1,
                    "target_count": 2},
            "CLOUDFRONT": {"data_transfer_gb": 900, "requests": 8_000_000,
                           "cache_hit_ratio_pct": 82, "compression_enabled": False},
        },
    },
    "Growth-stage SaaS": {
        "description": "Multi-AZ production, heavier traffic, a serverless layer.",
        "services": {
            "EC2": {"instance_type": "m5.xlarge", "hours_per_month": 730, "instance_count": 6,
                    "cpu_utilization_pct": 38, "memory_utilization_pct": 52, "environment": "production"},
            "EBS": {"volume_type": "gp2", "size_gb": 500, "iops": 1500, "volume_count": 6,
                    "used_gb": 260, "snapshot_gb": 2400},
            "S3": {"storage_gb": 12_000, "put_requests": 2_500_000, "get_requests": 18_000_000,
                   "data_transfer_gb": 2_500, "storage_class": "STANDARD", "object_count": 14_000_000,
                   "cold_data_pct": 55, "versioning_enabled": True, "incomplete_multipart_gb": 40},
            "LAMBDA": {"requests_per_month": 90_000_000, "avg_duration_ms": 240, "memory_mb": 1024,
                       "peak_memory_used_mb": 310, "architecture": "x86_64",
                       "provisioned_concurrency": 20, "provisioned_hours": 730},
            "RDS": {"instance_type": "db.m5.xlarge", "engine": "PostgreSQL", "storage_gb": 900,
                    "multi_az": True, "cpu_utilization_pct": 33, "backup_retention_days": 30,
                    "environment": "production"},
            "ELB": {"lb_type": "ALB", "hours_per_month": 730, "lcu_per_hour": 14.0, "lb_count": 4,
                    "target_count": 12},
            "CLOUDFRONT": {"data_transfer_gb": 22_000, "requests": 320_000_000,
                           "cache_hit_ratio_pct": 74, "compression_enabled": True},
        },
    },
    "Enterprise workload": {
        "description": "Licensed database engine, large estate, commercial software.",
        "services": {
            "EC2": {"instance_type": "m5.4xlarge", "hours_per_month": 730, "instance_count": 14,
                    "os": "Windows", "cpu_utilization_pct": 26, "memory_utilization_pct": 41,
                    "environment": "production"},
            "EBS": {"volume_type": "io1", "size_gb": 1000, "iops": 8000, "volume_count": 14,
                    "used_gb": 420, "snapshot_gb": 22_000},
            "S3": {"storage_gb": 90_000, "put_requests": 6_000_000, "get_requests": 40_000_000,
                   "data_transfer_gb": 9_000, "storage_class": "STANDARD", "object_count": 40_000_000,
                   "cold_data_pct": 70, "versioning_enabled": True, "incomplete_multipart_gb": 300},
            "LAMBDA": {"requests_per_month": 20_000_000, "avg_duration_ms": 900, "memory_mb": 2048,
                       "peak_memory_used_mb": 700, "architecture": "x86_64"},
            "RDS": {"instance_type": "db.r5.xlarge", "engine": "SQL Server", "storage_gb": 4000,
                    "multi_az": True, "cpu_utilization_pct": 30, "storage_type": "io1",
                    "provisioned_iops": 12_000, "backup_retention_days": 35, "environment": "production"},
            "ELB": {"lb_type": "CLB", "hours_per_month": 730, "lcu_per_hour": 9.0, "lb_count": 9,
                    "processed_gb": 4_000, "target_count": 30},
            "CLOUDFRONT": {"data_transfer_gb": 8_000, "requests": 90_000_000,
                           "cache_hit_ratio_pct": 68, "compression_enabled": False},
        },
    },
    "Dev / test environment": {
        "description": "Non-production estate running around the clock - the classic waste case.",
        "services": {
            "EC2": {"instance_type": "m5.2xlarge", "hours_per_month": 730, "instance_count": 5,
                    "cpu_utilization_pct": 9, "memory_utilization_pct": 22,
                    "environment": "development"},
            "EBS": {"volume_type": "gp2", "size_gb": 250, "iops": 750, "volume_count": 5,
                    "used_gb": 55, "attached": False, "snapshot_gb": 1800},
            "S3": {"storage_gb": 2_500, "put_requests": 300_000, "get_requests": 800_000,
                   "data_transfer_gb": 60, "storage_class": "STANDARD", "object_count": 2_000_000,
                   "cold_data_pct": 85, "incomplete_multipart_gb": 90},
            "LAMBDA": {"requests_per_month": 400_000, "avg_duration_ms": 60, "memory_mb": 1024,
                       "peak_memory_used_mb": 95, "architecture": "x86_64"},
            "RDS": {"instance_type": "db.m5.large", "engine": "MySQL", "storage_gb": 200,
                    "multi_az": True, "hours_per_month": 730, "cpu_utilization_pct": 6,
                    "connection_utilization_pct": 8, "backup_retention_days": 30,
                    "environment": "development"},
            "ELB": {"lb_type": "ALB", "hours_per_month": 730, "lcu_per_hour": 0.04, "lb_count": 3,
                    "target_count": 0},
            "CLOUDFRONT": {"data_transfer_gb": 40, "requests": 200_000,
                           "cache_hit_ratio_pct": 55, "compression_enabled": False},
        },
    },
    "Data pipeline": {
        "description": "Batch compute, deep archive storage, minimal edge delivery.",
        "services": {
            "EC2": {"instance_type": "c5.2xlarge", "hours_per_month": 300, "instance_count": 8,
                    "cpu_utilization_pct": 78, "memory_utilization_pct": 61, "environment": "production"},
            "EBS": {"volume_type": "st1", "size_gb": 4000, "iops": 500, "volume_count": 8,
                    "used_gb": 3100, "snapshot_gb": 6000},
            "S3": {"storage_gb": 220_000, "put_requests": 20_000_000, "get_requests": 5_000_000,
                   "data_transfer_gb": 400, "storage_class": "STANDARD", "object_count": 8_000_000,
                   "cold_data_pct": 88, "incomplete_multipart_gb": 600},
            "LAMBDA": {"requests_per_month": 40_000_000, "avg_duration_ms": 1500, "memory_mb": 3008,
                       "peak_memory_used_mb": 1100, "architecture": "x86_64"},
            "RDS": {"instance_type": "db.r5.large", "engine": "PostgreSQL", "storage_gb": 500,
                    "multi_az": False, "cpu_utilization_pct": 44, "backup_retention_days": 14,
                    "environment": "production"},
            "ELB": {"lb_type": "NLB", "hours_per_month": 730, "lcu_per_hour": 0.6, "lb_count": 1,
                    "target_count": 4},
            "CLOUDFRONT": {"data_transfer_gb": 20, "requests": 100_000,
                           "cache_hit_ratio_pct": 92, "compression_enabled": True},
        },
    },
}


DEFAULT_PRESET = "Growth-stage SaaS"


def preset_names() -> list[str]:
    return list(PRESETS)


def preset_profile(name: str, region: str = "us-east-1") -> UsageProfile:
    """Build a usage profile from a named preset, falling back to defaults."""
    preset = PRESETS.get(name)
    if not preset:
        return UsageProfile(name=name, region=region)
    return UsageProfile.from_dict(
        {"name": name, "region": region, "services": preset["services"]}
    )
