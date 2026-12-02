
from enum import Enum

class Plan(Enum):
    STARTER = "starter"
    TEAM = "team"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"


# API requests per minute per plan; None = no API access (Starter).
API_LIMITS: dict[Plan, int | None] = {
    Plan.STARTER: 0,
    Plan.TEAM: 100,
    Plan.BUSINESS: 200,
    Plan.ENTERPRISE: 2000  # No limit
}

def get_api_limit(plan: Plan) -> int | None:
    """Return the API limit for the given plan, or None if unlimited."""
    return API_LIMITS[Plan(plan.lower())] 
