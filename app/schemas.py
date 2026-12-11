from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)


class IssueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        stripped_length = len(value.strip())
        if stripped_length < 3 or stripped_length > 120:
            raise ValueError("Title must be between 3 and 120 characters after strip()")
        return value.strip()

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Description must not be empty after strip()")
        return value.strip()


class IssueResponse(BaseModel):
    id: int
    title: str
    description: str
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]
    priority: Literal["Low", "Normal", "High", "Critical"] | None
    assignee_id: int | None
    author_id: int
    created_at: str


class IssueUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None
    priority: Literal["Low", "Normal", "High", "Critical"] | None = None
    assignee_id: int | None = None

    @model_validator(mode="before")
    @classmethod
    def ignore_system_fields(cls, value):
        if isinstance(value, dict):
            value = value.copy()
            value.pop("id", None)
            value.pop("created_at", None)
        return value

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Title must not be null")
        stripped_length = len(value.strip())
        if stripped_length < 3 or stripped_length > 120:
            raise ValueError("Title must be between 3 and 120 characters after strip()")
        return value.strip()

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("Description must not be empty")
        return value.strip()


class IssueStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        stripped = value.strip()
        if not 1 <= len(stripped) <= 1000:
            raise ValueError("Comment text must be between 1 and 1000 characters after strip()")
        return stripped


class CommentResponse(BaseModel):
    id: int
    text: str
    request_id: int
    author_id: int
    created_at: str


CardId = Literal["C-ACCOUNT", "C-BACKEND", "C-FRONTEND", "C-OTHER"]


class Suggestion(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    category: Literal["frontend", "backend", "account", "other"]
    priority: Literal["low", "medium", "high"]
    summary: str = Field(min_length=1, max_length=160)


class ReadCard(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["lookup_card"]
    card_id: CardId


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["finish"]
    suggestion: Suggestion


first_action = TypeAdapter(
    Annotated[ReadCard | Finish, Field(discriminator="action")]
)


class TriageResponse(BaseModel):
    issue_id: int
    suggestion: Suggestion
    source: Literal["llm", "mock", "rule_based"]
    fallback_used: bool
    error_code: Literal[
        "timeout", "invalid_output", "unavailable", "disabled"
    ] | None
    needs_review: bool
    retrieved_card_ids: list[CardId]
    latency_ms: int = Field(ge=0)