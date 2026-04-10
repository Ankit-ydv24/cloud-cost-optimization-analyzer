from dataclasses import dataclass 
 
# Price multipliers relative to us-east-1 baseline 
# Source: AWS public pricing pages (approximate, Dec 2025) 
REGION_MULTIPLIERS = { 
    'us-east-1':      {'label': 'US East (N. Virginia)',  'multiplier': 1.00}, 
    'us-west-2':      {'label': 'US West (Oregon)',        'multiplier': 1.04}, 
    'eu-west-1':      {'label': 'EU (Ireland)',            'multiplier': 1.11}, 
    'ap-southeast-1': {'label': 'Asia Pacific (Singapore)','multiplier': 1.18}, 
    'ap-northeast-1': {'label': 'Asia Pacific (Tokyo)',    'multiplier': 1.22}, 
} 
 
@dataclass 
class RegionCost: 
    region_code: str 
    region_label: str 
    multiplier: float 
    monthly_cost: float 
    annual_cost: float 
    savings_vs_current: float    # positive = cheaper than current region 
 
def compare_regions( 
    current_monthly_cost: float, 
    current_region: str = 'us-east-1' 
) -> list[RegionCost]: 
    ''' 
    Takes the already-calculated current_monthly_cost and scales it 
    by region multipliers to estimate cost in each region. 
    current_region is the region the user configured (from config.py). 
    ''' 
    current_multiplier = REGION_MULTIPLIERS.get(current_region, {}).get('multiplier', 
1.0) 
    # Normalize to us-east-1 base cost first 
    base_cost = current_monthly_cost / current_multiplier 
 
    results = [] 
    for region_code, info in REGION_MULTIPLIERS.items(): 
        regional_cost = round(base_cost * info['multiplier'], 2) 
        savings = round(current_monthly_cost - regional_cost, 2) 
        results.append(RegionCost( 
            region_code=region_code, 
            region_label=info['label'], 
            multiplier=info['multiplier'], 
            monthly_cost=regional_cost, 
            annual_cost=round(regional_cost * 12, 2), 
            savings_vs_current=savings 
        )) 
 
    results.sort(key=lambda r: r.monthly_cost) 
    return results