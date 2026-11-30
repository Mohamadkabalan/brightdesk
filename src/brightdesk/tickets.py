from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    id: str = Field(pattern=r"^T-\d{4,}$", description="id description")
    customer_email: str = Field(description="customer_email description")
    subject: str = Field(min_length=1, max_length=200, description="customer_email description")
    body: str = Field(min_length=1, max_length=20_000, description="customer_email description")
    created_at: AwareDatetime = Field(description="customer_email description")

    @property  # A computed attribute: not stored, not part of model_dump()
    def domain(self) -> str:
        """The company part of the email, e.g. 'acme-retail.example'."""
        return self.customer_email.partition("@")[2]  # Everything after the "@"
