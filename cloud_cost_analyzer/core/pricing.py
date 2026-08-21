"""Region-aware pricing catalog and the AWS Price List API adapter.

Two layers live here:

``PricingCatalog``
    The offline source of truth. Loads ``data/pricing_catalog.json`` and exposes
    typed lookups that already have the region multiplier applied. Every price a
    calculator uses comes through here, so "does this estimate respect the
    selected region?" has exactly one answer.

``PricingClient``
    Adds an optional live AWS Price List API path in front of the catalog, with a
    TTL'd on-disk cache and a *guaranteed* fallback to the catalog. A network
    failure degrades the estimate's confidence; it never breaks the run.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from cloud_cost_analyzer.core.settings import Settings, get_settings

log = logging.getLogger(__name__)


class PricingError(RuntimeError):
    """Raised when a price cannot be resolved from any source."""


@dataclass(frozen=True)
class Tier:
    up_to: float | None
    price: float


def _tiers(raw: Sequence[dict[str, Any]]) -> tuple[Tier, ...]:
    return tuple(Tier(up_to=t.get("up_to"), price=float(t["price"])) for t in raw)


def tiered_cost(quantity: float, tiers: Sequence[Tier]) -> tuple[float, float]:
    """Price ``quantity`` through a graduated tier table.

    Returns ``(total_cost, blended_unit_price)``. Tier bounds are cumulative
    upper limits; a ``None`` bound means "and everything above".
    """
    if quantity <= 0 or not tiers:
        return 0.0, tiers[0].price if tiers else 0.0

    total = 0.0
    consumed = 0.0
    for tier in tiers:
        if consumed >= quantity:
            break
        ceiling = quantity if tier.up_to is None else min(float(tier.up_to), quantity)
        chunk = max(0.0, ceiling - consumed)
        total += chunk * tier.price
        consumed = ceiling
    if consumed < quantity:  # last tier was bounded; extend at its price
        total += (quantity - consumed) * tiers[-1].price
    return total, (total / quantity if quantity else 0.0)


@dataclass(frozen=True)
class RegionInfo:
    code: str
    label: str
    compute: float
    storage: float
    transfer: float
    carbon_intensity: float

    def multiplier_for(self, dimension: str) -> float:
        return {
            "compute": self.compute,
            "storage": self.storage,
            "transfer": self.transfer,
        }.get(dimension, 1.0)


@dataclass(frozen=True)
class InstanceSpec:
    name: str
    hourly: float
    vcpu: int
    memory_gib: float
    family: str
    arch: str
    generation: int
    burstable: bool = False


class PricingCatalog:
    """Typed, region-aware access to the offline price book."""

    def __init__(self, raw: dict[str, Any]):
        self._raw = raw
        self.meta: dict[str, Any] = raw.get("meta", {})
        self._regions = {
            code: RegionInfo(
                code=code,
                label=info["label"],
                compute=float(info["compute"]),
                storage=float(info["storage"]),
                transfer=float(info["transfer"]),
                carbon_intensity=float(info.get("carbon_intensity", 0.0)),
            )
            for code, info in raw["regions"].items()
        }

    # -- loading -------------------------------------------------------------

    @classmethod
    def load(cls, path: Path | None = None) -> PricingCatalog:
        target = Path(path) if path else get_settings().catalog_path
        if not target.exists():
            raise PricingError(f"Pricing catalog not found at {target}")
        with target.open(encoding="utf-8") as fh:
            return cls(json.load(fh))

    # -- regions -------------------------------------------------------------

    @property
    def base_region(self) -> str:
        return str(self.meta.get("base_region", "us-east-1"))

    @property
    def hours_per_month(self) -> int:
        return int(self.meta.get("hours_per_month", 730))

    def regions(self) -> dict[str, RegionInfo]:
        return dict(self._regions)

    def region(self, code: str) -> RegionInfo:
        if code in self._regions:
            return self._regions[code]
        log.warning("Unknown region %r; falling back to %s", code, self.base_region)
        return self._regions[self.base_region]

    def factor(self, region: str, dimension: str) -> float:
        return self.region(region).multiplier_for(dimension)

    # -- EC2 -----------------------------------------------------------------

    def ec2_instance_types(self) -> list[str]:
        return sorted(self._raw["ec2"]["instances"])

    def ec2_spec(self, instance_type: str) -> InstanceSpec:
        entry = self._raw["ec2"]["instances"].get(instance_type)
        if entry is None:
            raise PricingError(f"Unknown EC2 instance type: {instance_type}")
        return InstanceSpec(name=instance_type, **entry)

    def ec2_hourly(self, instance_type: str, region: str, os_name: str = "Linux") -> float:
        spec = self.ec2_spec(instance_type)
        base = spec.hourly * self.factor(region, "compute")
        if os_name.lower().startswith("win"):
            base += spec.vcpu * float(self._raw["ec2"]["windows_license_per_vcpu_hour"])
        return base

    def ec2_terms(self) -> dict[str, dict[str, Any]]:
        return dict(self._raw["ec2"]["term_discounts"])

    def ec2_term(self, term: str) -> dict[str, Any]:
        terms = self._raw["ec2"]["term_discounts"]
        if term not in terms:
            raise PricingError(f"Unknown EC2 pricing model: {term}")
        return terms[term]

    def ec2_graviton_equivalent(self, instance_type: str) -> str | None:
        return self._raw["ec2"]["graviton_equivalents"].get(instance_type)

    def ec2_smaller_instance(self, instance_type: str) -> str | None:
        """Next size down inside the same family, by vCPU count."""
        spec = self.ec2_spec(instance_type)
        candidates = [
            self.ec2_spec(name)
            for name, entry in self._raw["ec2"]["instances"].items()
            if entry["family"] == spec.family and entry["vcpu"] < spec.vcpu
        ]
        if not candidates:
            # Same family has no smaller size; fall back to same-arch families.
            candidates = [
                self.ec2_spec(name)
                for name, entry in self._raw["ec2"]["instances"].items()
                if entry["arch"] == spec.arch
                and entry["vcpu"] < spec.vcpu
                and entry["memory_gib"] >= spec.memory_gib / 2
            ]
        if not candidates:
            return None
        return max(candidates, key=lambda s: (s.vcpu, s.memory_gib)).name

    # -- EBS -----------------------------------------------------------------

    def ebs_volume_types(self) -> list[str]:
        return list(self._raw["ebs"]["volume_types"])

    def ebs_volume(self, volume_type: str) -> dict[str, Any]:
        entry = self._raw["ebs"]["volume_types"].get(volume_type)
        if entry is None:
            raise PricingError(f"Unknown EBS volume type: {volume_type}")
        return entry

    def ebs_rates(self, volume_type: str, region: str) -> dict[str, float]:
        entry = self.ebs_volume(volume_type)
        f = self.factor(region, "storage")
        return {
            "gb_month": entry["gb_month"] * f,
            "iops_month": entry["iops_month"] * f,
            "throughput_month": entry["throughput_month"] * f,
            "included_iops": float(entry["included_iops"]),
            "included_throughput_mbps": float(entry["included_throughput_mbps"]),
            "max_iops": float(entry["max_iops"]),
        }

    def ebs_io2_iops_cost(self, iops: float, region: str) -> float:
        tiers = _tiers(self._raw["ebs"]["io2_iops_tiers"])
        total, _ = tiered_cost(iops, tiers)
        return total * self.factor(region, "storage")

    def ebs_snapshot_rate(self, region: str) -> float:
        return float(self._raw["ebs"]["snapshot_gb_month"]) * self.factor(region, "storage")

    # -- S3 ------------------------------------------------------------------

    def s3_storage_classes(self) -> list[str]:
        return list(self._raw["s3"]["storage_classes"])

    def s3_class(self, storage_class: str) -> dict[str, Any]:
        entry = self._raw["s3"]["storage_classes"].get(storage_class)
        if entry is None:
            raise PricingError(f"Unknown S3 storage class: {storage_class}")
        return entry

    def s3_storage_cost(self, storage_gb: float, storage_class: str, region: str) -> tuple[float, float]:
        entry = self.s3_class(storage_class)
        total, blended = tiered_cost(storage_gb, _tiers(entry["tiers"]))
        f = self.factor(region, "storage")
        return total * f, blended * f

    def s3_request_rates(self, storage_class: str, region: str) -> dict[str, float]:
        entry = self.s3_class(storage_class)
        f = self.factor(region, "storage")
        return {
            "put_per_1k": entry["put_per_1k"] * f,
            "get_per_1k": entry["get_per_1k"] * f,
            "retrieval_gb": entry["retrieval_gb"] * f,
            "monitoring_per_1k_obj": entry["monitoring_per_1k_obj"] * f,
        }

    # -- Lambda --------------------------------------------------------------

    def lambda_rates(self, architecture: str, region: str) -> dict[str, float]:
        arches = self._raw["lambda"]["architectures"]
        entry = arches.get(architecture) or arches["x86_64"]
        f = self.factor(region, "compute")
        return {
            "gb_second": entry["gb_second"] * f,
            "request_per_million": entry["request_per_million"] * f,
        }

    def lambda_free_tier(self) -> dict[str, float]:
        return {k: float(v) for k, v in self._raw["lambda"]["free_tier"].items()}

    def lambda_provisioned_rates(self, region: str) -> dict[str, float]:
        entry = self._raw["lambda"]["provisioned_concurrency"]
        f = self.factor(region, "compute")
        return {k: float(v) * f for k, v in entry.items()}

    def lambda_memory_options(self) -> list[int]:
        return list(self._raw["lambda"]["memory_options"])

    # -- RDS -----------------------------------------------------------------

    def rds_instance_types(self) -> list[str]:
        return sorted(self._raw["rds"]["instances"])

    def rds_spec(self, instance_type: str) -> InstanceSpec:
        entry = self._raw["rds"]["instances"].get(instance_type)
        if entry is None:
            raise PricingError(f"Unknown RDS instance type: {instance_type}")
        return InstanceSpec(name=instance_type, burstable=entry["family"].startswith("db.t"), **entry)

    def rds_engines(self) -> list[str]:
        return list(self._raw["rds"]["engines"])

    def rds_engine(self, engine: str) -> dict[str, Any]:
        entry = self._raw["rds"]["engines"].get(engine)
        if entry is None:
            raise PricingError(f"Unknown RDS engine: {engine}")
        return entry

    def rds_hourly(self, instance_type: str, engine: str, region: str) -> float:
        spec = self.rds_spec(instance_type)
        return spec.hourly * float(self.rds_engine(engine)["multiplier"]) * self.factor(region, "compute")

    def rds_storage_types(self) -> list[str]:
        return list(self._raw["rds"]["storage"])

    def rds_storage_rates(self, storage_type: str, region: str) -> dict[str, float]:
        entry = self._raw["rds"]["storage"].get(storage_type) or self._raw["rds"]["storage"]["gp2"]
        f = self.factor(region, "storage")
        return {
            "gb_month": entry["gb_month"] * f,
            "iops_month": entry["iops_month"] * f,
            "included_iops": float(entry["included_iops"]),
        }

    def rds_backup_rate(self, region: str) -> float:
        return float(self._raw["rds"]["backup_gb_month"]) * self.factor(region, "storage")

    def rds_terms(self) -> dict[str, dict[str, Any]]:
        return dict(self._raw["rds"]["term_discounts"])

    def rds_term(self, term: str) -> dict[str, Any]:
        terms = self._raw["rds"]["term_discounts"]
        if term not in terms:
            raise PricingError(f"Unknown RDS pricing model: {term}")
        return terms[term]

    def rds_graviton_equivalent(self, instance_type: str) -> str | None:
        return self._raw["rds"]["graviton_equivalents"].get(instance_type)

    def rds_smaller_instance(self, instance_type: str) -> str | None:
        spec = self.rds_spec(instance_type)
        candidates = [
            self.rds_spec(name)
            for name, entry in self._raw["rds"]["instances"].items()
            if entry["family"] == spec.family and entry["vcpu"] < spec.vcpu
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda s: (s.vcpu, s.memory_gib)).name

    # -- ELB -----------------------------------------------------------------

    def elb_types(self) -> list[str]:
        return list(self._raw["elb"]["types"])

    def elb_rates(self, lb_type: str, region: str) -> dict[str, Any]:
        entry = self._raw["elb"]["types"].get(lb_type)
        if entry is None:
            raise PricingError(f"Unknown load balancer type: {lb_type}")
        f = self.factor(region, "compute")
        return {
            "label": entry["label"],
            "unit": entry["unit"],
            "hourly": entry["hourly"] * f,
            "lcu_hour": entry["lcu_hour"] * f,
            "gb_processed": entry["gb_processed"] * f,
        }

    # -- CloudFront ----------------------------------------------------------

    def cloudfront_price_classes(self) -> list[str]:
        return list(self._raw["cloudfront"]["price_classes"])

    def cloudfront_price_class(self, name: str) -> dict[str, Any]:
        classes = self._raw["cloudfront"]["price_classes"]
        return classes.get(name) or classes["PriceClass_All"]

    def cloudfront_free_tier(self) -> dict[str, float]:
        return {k: float(v) for k, v in self._raw["cloudfront"]["free_tier"].items()}

    def cloudfront_transfer_cost(self, gb: float, price_class: str) -> tuple[float, float]:
        tiers = _tiers(self._raw["cloudfront"]["transfer_tiers"])
        total, blended = tiered_cost(gb, tiers)
        m = float(self.cloudfront_price_class(price_class)["multiplier"])
        return total * m, blended * m

    def cloudfront_request_rates(self, price_class: str) -> dict[str, float]:
        cf = self._raw["cloudfront"]
        m = float(self.cloudfront_price_class(price_class)["multiplier"])
        return {
            "http_per_10k": cf["http_per_10k"] * m,
            "https_per_10k": cf["https_per_10k"] * m,
            "invalidation_free_paths": float(cf["invalidation_free_paths"]),
            "invalidation_per_path": float(cf["invalidation_per_path"]),
        }

    # -- Data transfer -------------------------------------------------------

    def internet_egress_cost(self, gb: float, region: str) -> tuple[float, float]:
        dt = self._raw["data_transfer"]
        billable = max(0.0, gb - float(dt["internet_out_free_gb"]))
        total, blended = tiered_cost(billable, _tiers(dt["internet_out_tiers"]))
        f = self.factor(region, "transfer")
        return total * f, blended * f

    def transfer_rates(self, region: str) -> dict[str, float]:
        dt = self._raw["data_transfer"]
        f = self.factor(region, "transfer")
        return {
            "internet_out_free_gb": float(dt["internet_out_free_gb"]),
            "cross_az_gb": dt["cross_az_gb"] * f,
            "cross_region_gb": dt["cross_region_gb"] * f,
        }


@lru_cache(maxsize=4)
def load_catalog(path: str | None = None) -> PricingCatalog:
    """Load and memoise the catalog. Keyed by path so tests can inject fixtures."""
    return PricingCatalog.load(Path(path) if path else None)


class PricingClient:
    """Catalog-backed price resolution with an optional live AWS lookup.

    ``resolve_ec2_hourly`` and friends are the only methods that can hit the
    network. Everything else delegates straight to the catalog, so an offline
    run is a first-class mode rather than a degraded one.
    """

    def __init__(self, settings: Settings | None = None, catalog: PricingCatalog | None = None):
        self.settings = settings or get_settings()
        self.catalog = catalog or load_catalog(str(self.settings.catalog_path))
        self._lock = threading.Lock()
        self._cache: dict[str, dict[str, Any]] = self._load_cache()
        self._client: Any = None
        self.warnings: list[str] = []
        self.live_hits = 0
        self.cache_hits = 0
        self.catalog_hits = 0

    # -- cache ---------------------------------------------------------------

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        path = self.settings.cache_path
        if not path.exists():
            return {}
        try:
            with path.open(encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("Ignoring unreadable price cache %s: %s", path, exc)
            return {}

    def _persist_cache(self) -> None:
        path = self.settings.cache_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(self._cache, fh, indent=2, sort_keys=True)
            tmp.replace(path)
        except OSError as exc:  # a read-only FS must not break an estimate
            log.warning("Could not persist price cache: %s", exc)

    def _cache_get(self, key: str) -> float | None:
        entry = self._cache.get(key)
        if not entry:
            return None
        if time.time() - float(entry.get("ts", 0)) > self.settings.cache_ttl_seconds:
            return None
        self.cache_hits += 1
        return float(entry["price"])

    def _cache_put(self, key: str, price: float) -> None:
        with self._lock:
            self._cache[key] = {"price": price, "ts": time.time()}
            self._persist_cache()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache = {}
            self._persist_cache()

    # -- live lookup ---------------------------------------------------------

    def _boto_client(self) -> Any:
        if self._client is None:
            import boto3  # imported lazily so offline runs need no AWS SDK call

            self._client = boto3.client("pricing", region_name=self.settings.pricing_api_region)
        return self._client

    def _live_price(self, service_code: str, filters: dict[str, str]) -> float:
        response = self._boto_client().get_products(
            ServiceCode=service_code,
            Filters=[{"Type": "TERM_MATCH", "Field": k, "Value": v} for k, v in filters.items()],
            MaxResults=1,
        )
        price_list = response.get("PriceList") or []
        if not price_list:
            raise PricingError(f"No live price for {service_code} {filters}")
        item = json.loads(price_list[0])
        for term in item.get("terms", {}).get("OnDemand", {}).values():
            for dimension in term.get("priceDimensions", {}).values():
                usd = dimension.get("pricePerUnit", {}).get("USD")
                if usd is not None:
                    return float(usd)
        raise PricingError(f"Could not parse live price for {service_code}")

    def _resolve(self, service_code: str, filters: dict[str, str], fallback: float) -> float:
        """Live -> cache -> catalog, in that order, never raising."""
        if self.settings.offline:
            self.catalog_hits += 1
            return fallback

        key = f"{service_code}|{json.dumps(filters, sort_keys=True)}"
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        try:
            price = self._live_price(service_code, filters)
        except Exception as exc:  # noqa: BLE001 - any AWS/network failure degrades gracefully
            message = f"Live pricing unavailable for {service_code} ({exc}); using catalog price."
            if message not in self.warnings:
                self.warnings.append(message)
            log.warning(message)
            self.catalog_hits += 1
            return fallback
        self.live_hits += 1
        self._cache_put(key, price)
        return price

    # -- public price accessors ---------------------------------------------

    def ec2_hourly(self, instance_type: str, region: str, os_name: str = "Linux") -> float:
        fallback = self.catalog.ec2_hourly(instance_type, region, os_name)
        return self._resolve(
            "AmazonEC2",
            {
                "instanceType": instance_type,
                "location": self.catalog.region(region).label,
                "operatingSystem": "Windows" if os_name.lower().startswith("win") else "Linux",
                "tenancy": "Shared",
                "preInstalledSw": "NA",
                "capacitystatus": "Used",
            },
            fallback,
        )

    def rds_hourly(self, instance_type: str, engine: str, region: str) -> float:
        fallback = self.catalog.rds_hourly(instance_type, engine, region)
        return self._resolve(
            "AmazonRDS",
            {
                "instanceType": instance_type,
                "databaseEngine": engine,
                "location": self.catalog.region(region).label,
                "deploymentOption": "Single-AZ",
            },
            fallback,
        )

    @property
    def mode(self) -> str:
        return "live" if self.settings.live_pricing else "offline"

    def stats(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "live_hits": self.live_hits,
            "cache_hits": self.cache_hits,
            "catalog_hits": self.catalog_hits,
            "warnings": list(self.warnings),
        }
