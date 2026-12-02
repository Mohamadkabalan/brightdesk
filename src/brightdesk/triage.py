# --- Exercise 2.3 (new idea: model_json_schema as an LLM contract) -------------------------------


class TriageDraft(BaseModel):
    """What we will later ask an LLM to fill in (Chapter 8 builds the real TicketTriage)."""

    model_config = ConfigDict(extra="forbid")  # -> "additionalProperties": false in the schema

    category: Literal["billing", "login", "api", "data", "other"] = Field(
        description="The main topic of the ticket."
    )
    urgency: Literal["low", "normal", "high", "critical"] = Field(
        description="critical = many users blocked or data at risk."
    )
    needs_human: bool = Field(description="True if an agent must handle this personally.")
    summary: str = Field(description="One sentence, at most 20 words, in English.")


def schema_for_llm(model: type[BaseModel]) -> dict[str, Any]:
    """Return the model's JSON Schema, refusing models an LLM would struggle to fill in."""
    schema = model.model_json_schema()  # A plain dict, ready for json.dumps
    if schema.get("additionalProperties") is not False:  # Providers require closed objects
        raise ValueError(f"{model.__name__} must set extra='forbid'")
    undocumented = [  # The description is the instruction the model reads for each field
        name for name, prop in schema["properties"].items() if not prop.get("description")
    ]
    if undocumented:
        raise ValueError(f"{model.__name__} fields without a description: {undocumented}")
    return schema
