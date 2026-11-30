"""Turn token usage into money.

Prices change frequently, so they live in data (a dict you can load from config), never in
business logic. Copy current numbers from your provider's pricing page.
"""

from pydantic import BaseModel

from .types import Usage


class ModelPrice(BaseModel):
    """Price of one model in US dollars per million tokens."""

    input_per_mtok: float  # Cost of 1,000,000 input (prompt) tokens
    output_per_mtok: float  # Cost of 1,000,000 output (generated) tokens


# ILLUSTRATIVE numbers for three price tiers — NOT real prices. Replace them with the current
# values from your provider's pricing page before relying on any cost report.
EXAMPLE_PRICES: dict[str, ModelPrice] = {
    "small-tier": ModelPrice(input_per_mtok=1.00, output_per_mtok=5.00),
    "mid-tier": ModelPrice(input_per_mtok=3.00, output_per_mtok=15.00),
    "large-tier": ModelPrice(input_per_mtok=5.00, output_per_mtok=25.00),
}


def estimate_cost(usage: Usage, price: ModelPrice) -> float:
    """Return the cost in dollars of the given token usage."""
    input_cost = usage.input_tokens / 1_000_000 * price.input_per_mtok  # Prompt side
    output_cost = usage.output_tokens / 1_000_000 * price.output_per_mtok  # Generation side
    return input_cost + output_cost
