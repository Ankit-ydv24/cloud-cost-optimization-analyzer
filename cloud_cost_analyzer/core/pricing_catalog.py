"""Static service pricing catalog metadata for the Cloud Cost Optimization Analyzer foundation layer.

This module defines a stable SERVICES mapping used by other project layers to
understand service codes, expected billable input dimensions, and supported
pricing terms for each AWS service.
"""

from __future__ import annotations

SERVICES = {
    "EC2": {
        "service_code": "AmazonEC2",
        "display_name": "Amazon EC2",
        "dimensions": [
            "instance_type",
            "region",
            "hours_per_month",
            "os",
            "pricing_model",
        ],
        "pricing_terms": ["ON_DEMAND", "RESERVED_1YR", "SPOT"],
    },
    "EBS": {
        "service_code": "AmazonEC2",
        "display_name": "Amazon EBS",
        "dimensions": [
            "volume_type",
            "size_gb",
            "iops",
            "throughput_mbps",
            "region",
        ],
        "pricing_terms": ["ON_DEMAND"],
    },
    "S3": {
        "service_code": "AmazonS3",
        "display_name": "Amazon S3",
        "dimensions": [
            "storage_gb",
            "put_requests",
            "get_requests",
            "data_transfer_gb",
            "storage_class",
        ],
        "pricing_terms": ["ON_DEMAND"],
    },
    "LAMBDA": {
        "service_code": "AWSLambda",
        "display_name": "AWS Lambda",
        "dimensions": [
            "requests_per_month",
            "avg_duration_ms",
            "memory_mb",
            "region",
        ],
        "pricing_terms": ["ON_DEMAND"],
    },
    "RDS": {
        "service_code": "AmazonRDS",
        "display_name": "Amazon RDS",
        "dimensions": [
            "instance_type",
            "engine",
            "storage_gb",
            "multi_az",
            "region",
        ],
        "pricing_terms": ["ON_DEMAND", "RESERVED_1YR"],
    },
    "ELB": {
        "service_code": "AWSELBv2",
        "display_name": "Elastic Load Balancing",
        "dimensions": [
            "lb_type",
            "hours_per_month",
            "lcu_per_hour",
            "region",
        ],
        "pricing_terms": ["ON_DEMAND"],
    },
    "CLOUDFRONT": {
        "service_code": "AmazonCloudFront",
        "display_name": "Amazon CloudFront",
        "dimensions": [
            "data_transfer_gb",
            "requests",
            "region",
        ],
        "pricing_terms": ["ON_DEMAND"],
    },
}
