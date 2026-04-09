from dataclasses import dataclass


@dataclass
class ServiceBudgetStatus:
    service_name: str
    actual_cost: float
    budget_share: float
    over_budget: bool
    overage: float
    reduction_needed: float


@dataclass
class BudgetAnalysis:
    total_budget: float
    total_actual: float
    is_over_budget: bool
    overage: float
    headroom: float
    utilization_pct: float
    services: list[ServiceBudgetStatus]
    services_to_cut: list[str]
    cuts_needed: list[tuple[str, float]]


def analyze_budget(report_dict: dict, monthly_budget: float) -> BudgetAnalysis:
    total = report_dict['total_monthly_cost']
    services = report_dict['services']
    is_over = total > monthly_budget
    overage = round(max(0, total - monthly_budget), 2)
    headroom = round(max(0, monthly_budget - total), 2)
    utilization = round((total / monthly_budget * 100) if monthly_budget > 0 else 0, 1)
    statuses = []
    for name, data in services.items():
        cost = data['monthly_cost']
        share = round((cost / total) * monthly_budget, 2) if total > 0 else 0
        over = cost > share
        ov = round(max(0, cost - share), 2)
        red = round(max(0, cost - share), 2)
        statuses.append(ServiceBudgetStatus(name, cost, share, over, ov, red))
    statuses.sort(key=lambda s: s.overage, reverse=True)
    to_cut = []
    cuts = []
    remaining_overage = overage
    for s in statuses:
        if remaining_overage <= 0:
            break
        cut_amount = min(s.actual_cost, remaining_overage)
        to_cut.append(s.service_name)
        cuts.append((s.service_name, round(cut_amount, 2)))
        remaining_overage -= cut_amount
    return BudgetAnalysis(
        total_budget=monthly_budget, total_actual=round(total, 2),
        is_over_budget=is_over, overage=overage, headroom=headroom,
        utilization_pct=utilization, services=statuses,
        services_to_cut=to_cut, cuts_needed=cuts
    )
