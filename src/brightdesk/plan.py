from ENUM import StrEnum


class Plan(StrEnum):
    STARTER = "starter"
    TEAM = "team"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"

API_LIMITS = dict[Plan, int | None] = {
    Plan.STARTER: None,
    Plan.TEAM: 100,
    Plan.BUSINESS: 200,
    Plan.ENTERPRISE: 500,
}

def api_limit(plan: str) -> int | None:
    return API_LIMITS[Plan(plan.lower())]
