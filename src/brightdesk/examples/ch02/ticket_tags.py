from typing import Any

from pydantic import BaseModel, Field, field_validator


class TicketTags(BaseModel):
    ticket_id: str
    tags: list[str] = Field(..., description="A list of tags or a single tag string")

    @field_validator("tags", mode="before")
    @classmethod
    def split_and_clean(cls, value: Any) -> Any:
        """Turn 'a, b' into ['a', 'b']; lower-case, strip and de-duplicate, keeping order."""
        if isinstance(value, str):  # A comma-separated string from a form or CSV
            value = value.split(",")
        if isinstance(value, list):  # Anything else is left for Pydantic to reject
            cleaned = [str(tag).strip().lower() for tag in value]  # Normalize every tag
            return list(dict.fromkeys(tag for tag in cleaned if tag))  # Drop blanks and dupes
        return value
