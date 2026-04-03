"""AWS Pricing API adapter with offline fallback and local file cache."""

from config import OFFLINE_MODE, PRICING_API_REGION, CACHE_FILE
import json
import os
import logging


class PricingError(Exception):
    pass


class AWSPricingClient:
    def __init__(self, region: str = PRICING_API_REGION):
        self.region = region
        self._cache = self._load_cache()
        self.offline = OFFLINE_MODE
        if not self.offline:
            import boto3

            self._client = boto3.client("pricing", region_name="us-east-1")

    def _load_cache(self) -> dict:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE) as f:
                return json.load(f)
        return {}

    def _save_cache(self):
        with open(CACHE_FILE, "w") as f:
            json.dump(self._cache, f, indent=2)

    def get_price(self, service_code: str, filters: dict) -> float:
        # If offline mode, load from sample_prices.json
        if self.offline:
            return self._get_offline_price(service_code, filters)
        # Build filter list for AWS API
        filter_list = [
            {"Type": "TERM_MATCH", "Field": k, "Value": v}
            for k, v in filters.items()
        ]
        try:
            response = self._client.get_products(
                ServiceCode=service_code, Filters=filter_list, MaxResults=1
            )
            if not response["PriceList"]:
                raise PricingError(
                    f"No price found for {service_code} with filters {filters}"
                )
            price_item = json.loads(response["PriceList"][0])
            terms = price_item.get("terms", {}).get("OnDemand", {})
            for term in terms.values():
                for dimension in term.get("priceDimensions", {}).values():
                    price_str = dimension["pricePerUnit"].get("USD", "0")
                    return float(price_str)
            raise PricingError(f"Could not parse price for {service_code}")
        except Exception as e:
            raise PricingError(str(e))

    def get_price_cached(self, service_code: str, filters: dict) -> float:
        cache_key = f"{service_code}_{json.dumps(filters, sort_keys=True)}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        price = self.get_price(service_code, filters)
        self._cache[cache_key] = price
        self._save_cache()
        return price

    def _get_offline_price(self, service_code: str, filters: dict) -> float:
        # Load from sample_prices.json
        module_dir = os.path.dirname(__file__)
        candidates = [
            os.path.join(module_dir, "..", "sample_prices.json"),
            os.path.join(module_dir, "..", "..", "sample_prices.json"),
        ]

        path = None
        for candidate in candidates:
            normalized = os.path.normpath(candidate)
            if os.path.exists(normalized):
                path = normalized
                break

        if path is None:
            raise PricingError("sample_prices.json not found and OFFLINE_MODE is True")

        with open(path) as f:
            prices = json.load(f)
        key = service_code
        instance = (
            filters.get("instanceType") or filters.get("storageClass") or "default"
        )
        return prices.get(key, {}).get(instance, prices.get(key, {}).get("default", 0.10))
