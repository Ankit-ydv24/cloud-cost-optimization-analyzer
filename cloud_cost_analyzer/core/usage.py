"""Usage input models.

Each dataclass describes one service's billable dimensions *plus* the
operational signals (utilisation, environment, attachment state) the optimizer
needs to make a defensible recommendation. Cost alone cannot tell you whether an
instance is oversized; utilisation can.

Validation raises :class:`UsageValidationError` with a field-qualified message so
the UI can surface it next to the offending control.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields, replace
from typing import Any, ClassVar

HOURS_PER_MONTH = 730

ENVIRONMENTS = ("production", "staging", "development", "test")
OS_CHOICES = ("Linux", "Windows")
ARCHITECTURES = ("x86_64", "arm64")


class UsageValidationError(ValueError):
    """A usage profile violated a schema rule."""

    def __init__(self, field: str, message: str):
        self.field = field
        super().__init__(f"{field}: {message}")


def _require_non_negative(value: float, field: str) -> None:
    if value < 0:
        raise UsageValidationError(field, "cannot be negative")


def _require_choice(value: Any, field: str, allowed: Iterable[Any]) -> None:
    allowed = tuple(allowed)
    if value not in allowed:
        raise UsageValidationError(field, f"must be one of: {', '.join(map(str, allowed))}")


def _require_pct(value: float, field: str) -> None:
    if not 0 <= value <= 100:
        raise UsageValidationError(field, "must be between 0 and 100")


@dataclass
class BaseUsage:
    """Shared behaviour: validation hook, dict round-tripping, immutable edits."""

    service: ClassVar[str] = "BASE"
    display_name: ClassVar[str] = "Base"

    def validate(self) -> None:  # pragma: no cover - overridden by every subclass
        raise NotImplementedError

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BaseUsage:
        """Build from a dict, ignoring unknown keys so old files still load."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})  # type: ignore[arg-type]

    def with_(self, **changes: Any) -> BaseUsage:
        return replace(self, **changes)


@dataclass
class EC2Usage(BaseUsage):
    service: ClassVar[str] = "EC2"
    display_name: ClassVar[str] = "Amazon EC2"

    instance_type: str = "t3.medium"
    region: str = "us-east-1"
    hours_per_month: float = HOURS_PER_MONTH
    instance_count: int = 1
    os: str = "Linux"
    pricing_model: str = "ON_DEMAND"
    cpu_utilization_pct: float = 45.0
    memory_utilization_pct: float = 50.0
    environment: str = "production"

    def validate(self) -> None:
        _require_non_negative(self.hours_per_month, "hours_per_month")
        if self.hours_per_month > HOURS_PER_MONTH:
            raise UsageValidationError("hours_per_month", f"cannot exceed {HOURS_PER_MONTH}")
        if self.instance_count < 0:
            raise UsageValidationError("instance_count", "cannot be negative")
        _require_choice(self.os, "os", OS_CHOICES)
        _require_choice(self.environment, "environment", ENVIRONMENTS)
        _require_pct(self.cpu_utilization_pct, "cpu_utilization_pct")
        _require_pct(self.memory_utilization_pct, "memory_utilization_pct")


@dataclass
class EBSUsage(BaseUsage):
    service: ClassVar[str] = "EBS"
    display_name: ClassVar[str] = "Amazon EBS"

    volume_type: str = "gp3"
    size_gb: float = 100.0
    region: str = "us-east-1"
    iops: int = 3000
    throughput_mbps: int = 125
    volume_count: int = 1
    used_gb: float = 60.0
    attached: bool = True
    snapshot_gb: float = 0.0

    def validate(self) -> None:
        _require_non_negative(self.size_gb, "size_gb")
        _require_non_negative(self.iops, "iops")
        _require_non_negative(self.throughput_mbps, "throughput_mbps")
        _require_non_negative(self.snapshot_gb, "snapshot_gb")
        _require_non_negative(self.used_gb, "used_gb")
        if self.volume_count < 0:
            raise UsageValidationError("volume_count", "cannot be negative")
        if self.used_gb > self.size_gb:
            raise UsageValidationError("used_gb", "cannot exceed provisioned size_gb")

    @property
    def utilization_pct(self) -> float:
        return round(self.used_gb / self.size_gb * 100, 1) if self.size_gb else 0.0


@dataclass
class S3Usage(BaseUsage):
    service: ClassVar[str] = "S3"
    display_name: ClassVar[str] = "Amazon S3"

    storage_gb: float = 500.0
    region: str = "us-east-1"
    put_requests: int = 100_000
    get_requests: int = 500_000
    data_transfer_gb: float = 50.0
    storage_class: str = "STANDARD"
    object_count: int = 1_000_000
    cold_data_pct: float = 40.0
    versioning_enabled: bool = False
    incomplete_multipart_gb: float = 0.0

    def validate(self) -> None:
        _require_non_negative(self.storage_gb, "storage_gb")
        _require_non_negative(self.put_requests, "put_requests")
        _require_non_negative(self.get_requests, "get_requests")
        _require_non_negative(self.data_transfer_gb, "data_transfer_gb")
        _require_non_negative(self.incomplete_multipart_gb, "incomplete_multipart_gb")
        if self.object_count < 0:
            raise UsageValidationError("object_count", "cannot be negative")
        _require_pct(self.cold_data_pct, "cold_data_pct")

    @property
    def cold_gb(self) -> float:
        return round(self.storage_gb * self.cold_data_pct / 100, 2)


@dataclass
class LambdaUsage(BaseUsage):
    service: ClassVar[str] = "LAMBDA"
    display_name: ClassVar[str] = "AWS Lambda"

    requests_per_month: int = 5_000_000
    avg_duration_ms: float = 200.0
    memory_mb: int = 512
    region: str = "us-east-1"
    architecture: str = "x86_64"
    peak_memory_used_mb: int = 180
    provisioned_concurrency: int = 0
    provisioned_hours: float = 0.0

    def validate(self) -> None:
        _require_non_negative(self.requests_per_month, "requests_per_month")
        _require_non_negative(self.avg_duration_ms, "avg_duration_ms")
        _require_non_negative(self.provisioned_hours, "provisioned_hours")
        if self.memory_mb < 128:
            raise UsageValidationError("memory_mb", "must be at least 128")
        if self.provisioned_concurrency < 0:
            raise UsageValidationError("provisioned_concurrency", "cannot be negative")
        if self.peak_memory_used_mb < 0:
            raise UsageValidationError("peak_memory_used_mb", "cannot be negative")
        _require_choice(self.architecture, "architecture", ARCHITECTURES)

    @property
    def memory_headroom_pct(self) -> float:
        return round((1 - self.peak_memory_used_mb / self.memory_mb) * 100, 1) if self.memory_mb else 0.0


@dataclass
class RDSUsage(BaseUsage):
    service: ClassVar[str] = "RDS"
    display_name: ClassVar[str] = "Amazon RDS"

    instance_type: str = "db.t3.medium"
    engine: str = "MySQL"
    storage_gb: float = 100.0
    region: str = "us-east-1"
    multi_az: bool = False
    hours_per_month: float = HOURS_PER_MONTH
    storage_type: str = "gp2"
    provisioned_iops: int = 0
    backup_retention_days: int = 7
    cpu_utilization_pct: float = 35.0
    connection_utilization_pct: float = 40.0
    pricing_model: str = "ON_DEMAND"
    environment: str = "production"

    def validate(self) -> None:
        _require_non_negative(self.storage_gb, "storage_gb")
        _require_non_negative(self.hours_per_month, "hours_per_month")
        if self.hours_per_month > HOURS_PER_MONTH:
            raise UsageValidationError("hours_per_month", f"cannot exceed {HOURS_PER_MONTH}")
        if self.backup_retention_days < 0 or self.backup_retention_days > 35:
            raise UsageValidationError("backup_retention_days", "must be between 0 and 35")
        _require_non_negative(self.provisioned_iops, "provisioned_iops")
        _require_choice(self.environment, "environment", ENVIRONMENTS)
        _require_pct(self.cpu_utilization_pct, "cpu_utilization_pct")
        _require_pct(self.connection_utilization_pct, "connection_utilization_pct")


@dataclass
class ELBUsage(BaseUsage):
    service: ClassVar[str] = "ELB"
    display_name: ClassVar[str] = "Elastic Load Balancing"

    lb_type: str = "ALB"
    hours_per_month: float = HOURS_PER_MONTH
    region: str = "us-east-1"
    lcu_per_hour: float = 2.5
    lb_count: int = 1
    processed_gb: float = 0.0
    target_count: int = 3

    def validate(self) -> None:
        _require_non_negative(self.hours_per_month, "hours_per_month")
        if self.hours_per_month > HOURS_PER_MONTH:
            raise UsageValidationError("hours_per_month", f"cannot exceed {HOURS_PER_MONTH}")
        _require_non_negative(self.lcu_per_hour, "lcu_per_hour")
        _require_non_negative(self.processed_gb, "processed_gb")
        if self.lb_count < 0:
            raise UsageValidationError("lb_count", "cannot be negative")
        if self.target_count < 0:
            raise UsageValidationError("target_count", "cannot be negative")


@dataclass
class CloudFrontUsage(BaseUsage):
    service: ClassVar[str] = "CLOUDFRONT"
    display_name: ClassVar[str] = "Amazon CloudFront"

    data_transfer_gb: float = 200.0
    requests: int = 10_000_000
    region: str = "us-east-1"
    price_class: str = "PriceClass_All"
    cache_hit_ratio_pct: float = 85.0
    https_pct: float = 100.0
    invalidation_paths: int = 0
    compression_enabled: bool = True

    def validate(self) -> None:
        _require_non_negative(self.data_transfer_gb, "data_transfer_gb")
        _require_non_negative(self.requests, "requests")
        _require_non_negative(self.invalidation_paths, "invalidation_paths")
        _require_pct(self.cache_hit_ratio_pct, "cache_hit_ratio_pct")
        _require_pct(self.https_pct, "https_pct")

    @property
    def origin_fetch_gb(self) -> float:
        """Bytes CloudFront must pull from origin, billed as regional egress."""
        return round(self.data_transfer_gb * (1 - self.cache_hit_ratio_pct / 100), 2)


USAGE_TYPES: dict[str, type[BaseUsage]] = {
    cls.service: cls
    for cls in (EC2Usage, EBSUsage, S3Usage, LambdaUsage, RDSUsage, ELBUsage, CloudFrontUsage)
}

SERVICE_ORDER = ("EC2", "EBS", "S3", "LAMBDA", "RDS", "ELB", "CLOUDFRONT")


@dataclass
class UsageProfile:
    """A complete, named set of service usage inputs for one region."""

    name: str = "Current Environment"
    region: str = "us-east-1"
    usages: dict[str, BaseUsage] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.usages is None:
            self.usages = {name: cls() for name, cls in USAGE_TYPES.items()}
        self.apply_region(self.region)

    def apply_region(self, region: str) -> None:
        """Force every child usage onto the profile's region."""
        self.region = region
        for key, usage in self.usages.items():
            if getattr(usage, "region", None) != region:
                self.usages[key] = usage.with_(region=region)

    def validate(self) -> None:
        for usage in self.usages.values():
            usage.validate()

    def ordered(self) -> list[BaseUsage]:
        return [self.usages[name] for name in SERVICE_ORDER if name in self.usages]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "region": self.region,
            "services": {k: v.to_dict() for k, v in self.usages.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UsageProfile:
        region = data.get("region", "us-east-1")
        raw_services = data.get("services", data)  # accept a bare {SERVICE: {...}} map
        usages: dict[str, BaseUsage] = {}
        for name, usage_cls in USAGE_TYPES.items():
            payload = raw_services.get(name, {})
            usages[name] = usage_cls.from_dict(payload) if payload else usage_cls()
        profile = cls(name=data.get("name", "Imported Profile"), region=region, usages=usages)
        return profile

    def with_overrides(self, overrides: dict[str, dict[str, Any]]) -> UsageProfile:
        """Return a copy with per-service field overrides applied."""
        usages = dict(self.usages)
        for service, changes in overrides.items():
            if service in usages and changes:
                valid = {f.name for f in fields(type(usages[service]))}
                applied = {k: v for k, v in changes.items() if k in valid}
                if applied:
                    usages[service] = usages[service].with_(**applied)
        return UsageProfile(name=self.name, region=self.region, usages=usages)
