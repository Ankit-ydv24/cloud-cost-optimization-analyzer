"""Usage input dataclasses and validation rules for supported AWS services."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class EC2Usage:
    instance_type: str
    region: str
    hours_per_month: float
    os: str = "Linux"
    pricing_model: str = "ON_DEMAND"

    def validate(self) -> None:
        if self.hours_per_month < 0:
            raise ValueError("hours_per_month cannot be negative")

        allowed_os = {"Linux", "Windows"}
        if self.os not in allowed_os:
            raise ValueError("os must be one of: Linux, Windows")

        allowed_pricing_models = {"ON_DEMAND", "RESERVED_1YR", "SPOT"}
        if self.pricing_model not in allowed_pricing_models:
            raise ValueError(
                "pricing_model must be one of: ON_DEMAND, RESERVED_1YR, SPOT"
            )


@dataclass
class EBSUsage:
    volume_type: str
    size_gb: float
    region: str
    iops: int = 3000
    throughput_mbps: int = 125

    def validate(self) -> None:
        if self.size_gb < 0:
            raise ValueError("size_gb cannot be negative")
        if self.iops < 0:
            raise ValueError("iops cannot be negative")
        if self.throughput_mbps < 0:
            raise ValueError("throughput_mbps cannot be negative")

        allowed_volume_types = {"gp2", "gp3", "io1", "io2", "st1", "sc1"}
        if self.volume_type not in allowed_volume_types:
            raise ValueError("volume_type must be one of: gp2, gp3, io1, io2, st1, sc1")


@dataclass
class S3Usage:
    storage_gb: float
    region: str
    put_requests: int = 0
    get_requests: int = 0
    data_transfer_gb: float = 0
    storage_class: str = "STANDARD"

    def validate(self) -> None:
        if self.storage_gb < 0:
            raise ValueError("storage_gb cannot be negative")
        if self.put_requests < 0:
            raise ValueError("put_requests cannot be negative")
        if self.get_requests < 0:
            raise ValueError("get_requests cannot be negative")
        if self.data_transfer_gb < 0:
            raise ValueError("data_transfer_gb cannot be negative")

        allowed_storage_classes = {
            "STANDARD",
            "STANDARD_IA",
            "GLACIER",
            "INTELLIGENT_TIERING",
        }
        if self.storage_class not in allowed_storage_classes:
            raise ValueError(
                "storage_class must be one of: STANDARD, STANDARD_IA, GLACIER, INTELLIGENT_TIERING"
            )


@dataclass
class LambdaUsage:
    requests_per_month: int
    avg_duration_ms: float
    memory_mb: int
    region: str = "us-east-1"

    def validate(self) -> None:
        if self.requests_per_month < 0:
            raise ValueError("requests_per_month cannot be negative")
        if self.avg_duration_ms < 0:
            raise ValueError("avg_duration_ms cannot be negative")
        if self.memory_mb < 0:
            raise ValueError("memory_mb cannot be negative")


@dataclass
class RDSUsage:
    instance_type: str
    engine: str
    storage_gb: float
    region: str
    multi_az: bool = False

    def validate(self) -> None:
        if self.storage_gb < 0:
            raise ValueError("storage_gb cannot be negative")


@dataclass
class ELBUsage:
    lb_type: str
    hours_per_month: float
    region: str
    lcu_per_hour: float = 1.0

    def validate(self) -> None:
        if self.hours_per_month < 0:
            raise ValueError("hours_per_month cannot be negative")
        if self.lcu_per_hour < 0:
            raise ValueError("lcu_per_hour cannot be negative")

        allowed_lb_types = {"ALB", "NLB", "CLB"}
        if self.lb_type not in allowed_lb_types:
            raise ValueError("lb_type must be one of: ALB, NLB, CLB")


@dataclass
class CloudFrontUsage:
    data_transfer_gb: float
    requests: int
    region: str = "us-east-1"

    def validate(self) -> None:
        if self.data_transfer_gb < 0:
            raise ValueError("data_transfer_gb cannot be negative")
        if self.requests < 0:
            raise ValueError("requests cannot be negative")
